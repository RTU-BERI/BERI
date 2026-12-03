"""Flat UUID-only private storage. No public media URLs or overwrite on publish."""
import hashlib
import os
from pathlib import Path
import re
import stat
import tempfile

from django.conf import settings
from .errors import DocumentError

_NAME = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\.pdf\Z")
MAX_PDF_BYTES = 16 * 1024 * 1024


def private_root():
    configured = Path(settings.AC_PRIVATE_DOCUMENT_ROOT)
    if not configured.is_absolute() or configured.is_symlink():
        raise DocumentError("storage_unavailable")
    root = configured.resolve()
    for public in (getattr(settings, "MEDIA_ROOT", ""), getattr(settings, "STATIC_ROOT", ""), settings.BASE_DIR.parent):
        if public:
            public = Path(public).resolve()
            if root == public or public in root.parents:
                raise DocumentError("storage_unavailable")
    return root


def path_for(name):
    if not isinstance(name, str) or _NAME.fullmatch(name) is None:
        raise DocumentError("file_unavailable")
    root = private_root()
    path = root / name
    if path.is_symlink() or path.resolve().parent != root:
        raise DocumentError("file_unavailable")
    return path


def validate_pdf(content):
    if (not content.startswith(b"%PDF-") or not content.rstrip().endswith(b"%%EOF")
            or not 100 < len(content) <= MAX_PDF_BYTES):
        raise DocumentError("invalid_pdf")
    return hashlib.sha256(content).hexdigest()


def open_verified(name, checksum):
    """Stream the same verified descriptor; never reopen a verified path."""
    stream = None
    try:
        path = path_for(name)
        descriptor = os.open(path, os.O_RDONLY | getattr(os, "O_BINARY", 0) | getattr(os, "O_NOFOLLOW", 0))
        stream = os.fdopen(descriptor, "rb")
        info = os.fstat(stream.fileno())
        if (not stat.S_ISREG(info.st_mode) or info.st_size > MAX_PDF_BYTES
                or not os.path.samestat(info, path.lstat())):
            raise DocumentError("file_unavailable")
        content = stream.read(MAX_PDF_BYTES + 1)
        if validate_pdf(content) != checksum:
            raise DocumentError("file_unavailable")
        stream.seek(0)
        return stream
    except (OSError, DocumentError):
        if stream is not None:
            stream.close()
        raise DocumentError("file_unavailable") from None


def publish(name, content, *, repair=False):
    """Fsync a private temp, atomically publish on the same filesystem.

    link+unlink prevents overwriting existing files. Explicit repair alone
    replaces a registered damaged file with bytes matching its saved hash.
    Caller owns the event lock. OS crash durability still requires backup.
    """
    validate_pdf(content)
    root = private_root()
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    destination = path_for(name)
    descriptor, temporary = tempfile.mkstemp(prefix=".ac-p3-", suffix=".tmp", dir=root)
    try:
        with os.fdopen(descriptor, "wb") as stream:
            stream.write(content)
            stream.flush()
            os.fsync(stream.fileno())
        if repair:
            os.replace(temporary, destination)
        else:
            os.link(temporary, destination)
        if os.name == "posix":
            directory = os.open(root, os.O_RDONLY | os.O_DIRECTORY)
            try:
                os.fsync(directory)
            finally:
                os.close(directory)
    finally:
        Path(temporary).unlink(missing_ok=True)
