"""Private local demo files, without Django or third-party dependencies.

POSIX validates owner/type/mode. Windows validates a strict SID ACL using the
built-in PowerShell. Only newly created empty paths are restricted automatically;
existing paths are checked, never silently re-permissioned.
"""
import os
from pathlib import Path
import stat
import subprocess


class PrivatePathError(ValueError):
    pass


def _is_windows():
    return os.name == 'nt'


# This script is constant. The path is data in the subprocess environment, never
# interpolated into PowerShell code, arguments or a shell command.
_WINDOWS_ACL_SCRIPT = r'''
$ErrorActionPreference = 'Stop'
Set-StrictMode -Version Latest
$path = $env:BERI_PRIVATE_PATH
$kind = $env:BERI_PRIVATE_KIND
$operation = $env:BERI_PRIVATE_OPERATION
if ($kind -notin @('directory', 'file') -or $operation -notin @('verify', 'protect-new')) { throw 'invalid_private_operation' }
$item = Get-Item -Force -LiteralPath $path
if (($item.Attributes -band [IO.FileAttributes]::ReparsePoint) -ne 0) { throw 'private_reparse_rejected' }
if (($kind -eq 'directory') -ne $item.PSIsContainer) { throw 'private_type_rejected' }
$identity = [System.Security.Principal.WindowsIdentity]::GetCurrent()
$current = $identity.User
$allowed = @($current.Value, 'S-1-5-18', 'S-1-5-32-544')
if ($operation -eq 'protect-new') {
    if ($kind -eq 'directory') {
        if (@(Get-ChildItem -Force -LiteralPath $path).Count -ne 0) { throw 'new_private_directory_not_empty' }
        $acl = New-Object System.Security.AccessControl.DirectorySecurity
    } else {
        if ($item.Length -ne 0) { throw 'new_private_file_not_empty' }
        $acl = New-Object System.Security.AccessControl.FileSecurity
    }
    $acl.SetOwner($current)
    $acl.SetAccessRuleProtection($true, $false)
    foreach ($value in $allowed) {
        $sid = New-Object System.Security.Principal.SecurityIdentifier($value)
        if ($kind -eq 'directory') {
            $inherit = [System.Security.AccessControl.InheritanceFlags]::ContainerInherit -bor [System.Security.AccessControl.InheritanceFlags]::ObjectInherit
            $rule = New-Object System.Security.AccessControl.FileSystemAccessRule($sid, [System.Security.AccessControl.FileSystemRights]::FullControl, $inherit, [System.Security.AccessControl.PropagationFlags]::None, [System.Security.AccessControl.AccessControlType]::Allow)
        } else {
            $rule = New-Object System.Security.AccessControl.FileSystemAccessRule($sid, [System.Security.AccessControl.FileSystemRights]::FullControl, [System.Security.AccessControl.AccessControlType]::Allow)
        }
        $acl.AddAccessRule($rule)
    }
    Set-Acl -LiteralPath $path -AclObject $acl
}
$acl = Get-Acl -LiteralPath $path
if ($acl.GetOwner([System.Security.Principal.SecurityIdentifier]).Value -ne $current.Value) { throw 'private_owner_rejected' }
$rights = [int64]0
$rules = @($acl.GetAccessRules($true, $true, [System.Security.Principal.SecurityIdentifier]))
if ($rules.Count -eq 0) { throw 'private_empty_acl_rejected' }
foreach ($rule in $rules) {
    if ($rule.AccessControlType -ne [System.Security.AccessControl.AccessControlType]::Allow -or $rule.IdentityReference.Value -notin $allowed) { throw 'private_acl_rejected' }
    if ($rule.IdentityReference.Value -eq $current.Value -and ($rule.PropagationFlags -band [System.Security.AccessControl.PropagationFlags]::InheritOnly) -eq 0) { $rights = $rights -bor [int64]$rule.FileSystemRights }
}
$full = [int64][System.Security.AccessControl.FileSystemRights]::FullControl
if (($rights -band $full) -ne $full) { throw 'private_current_user_rights_rejected' }
Write-Output 'PRIVATE_OK'
'''


def _windows_acl(path, *, kind, protect_new=False):
    # Do not inherit credentials from the Django/seed process into PowerShell.
    allowed = {'SYSTEMROOT', 'WINDIR', 'PATH', 'PATHEXT', 'USERPROFILE', 'TEMP', 'TMP',
               'LOCALAPPDATA', 'APPDATA', 'PROGRAMFILES', 'PROGRAMFILES(X86)',
               'PROGRAMDATA', 'PSMODULEPATH', 'COMSPEC'}
    env = {key: value for key, value in os.environ.items() if key.upper() in allowed}
    env.update({'BERI_PRIVATE_PATH': str(path), 'BERI_PRIVATE_KIND': kind,
                'BERI_PRIVATE_OPERATION': 'protect-new' if protect_new else 'verify'})
    executable = Path(os.environ.get('SystemRoot', r'C:\Windows')) / 'System32/WindowsPowerShell/v1.0/powershell.exe'
    try:
        result = subprocess.run([str(executable), '-NoLogo', '-NoProfile', '-NonInteractive',
                                 '-Command', _WINDOWS_ACL_SCRIPT], env=env, capture_output=True,
                                text=True, timeout=20, shell=False)
        if result.returncode != 0 or result.stdout.strip() != 'PRIVATE_OK':
            raise PrivatePathError('Windows private ACL could not be verified.')
    except (OSError, subprocess.TimeoutExpired):
        raise PrivatePathError('Windows private ACL could not be verified.') from None


def _reject_network_path(path):
    if _is_windows() and str(path).startswith(("\\\\", "//")):
        raise PrivatePathError('Private Windows paths must be local, not UNC/device paths.')


def _checked_stat(path, *, kind, descriptor=None, max_bytes=None):
    path = Path(path)
    _reject_network_path(path)
    try:
        metadata = path.lstat()
        if stat.S_ISLNK(metadata.st_mode) or getattr(metadata, 'st_file_attributes', 0) & getattr(stat, 'FILE_ATTRIBUTE_REPARSE_POINT', 0x400):
            raise PrivatePathError('Symlink/reparse private paths are not allowed.')
        if descriptor is not None:
            opened = os.fstat(descriptor)
            if (opened.st_dev, opened.st_ino) != (metadata.st_dev, metadata.st_ino):
                raise PrivatePathError('Private file identity changed.')
            metadata = opened
        valid_type = stat.S_ISDIR(metadata.st_mode) if kind == 'directory' else stat.S_ISREG(metadata.st_mode)
        if not valid_type or (max_bytes is not None and metadata.st_size > max_bytes):
            raise PrivatePathError('Private path type/size is unsafe.')
        if not _is_windows():
            if metadata.st_mode & 0o077 or (hasattr(os, 'getuid') and metadata.st_uid != os.getuid()):
                raise PrivatePathError('Private POSIX owner/permissions are unsafe.')
        return metadata
    except OSError:
        raise PrivatePathError('Private path could not be verified.') from None


def verify_private_directory(path):
    path = Path(path)
    _checked_stat(path, kind='directory')
    if _is_windows():
        _windows_acl(path, kind='directory')
    return path


def verify_private_file(path, *, descriptor=None, max_bytes=None):
    path = Path(path)
    _checked_stat(path, kind='file', descriptor=descriptor, max_bytes=max_bytes)
    if _is_windows():
        _windows_acl(path, kind='file')
        # Bind the ACL path check to the same opened file, when supplied.
        _checked_stat(path, kind='file', descriptor=descriptor, max_bytes=max_bytes)
    return path


def secure_new_directory(path):
    path = Path(path)
    _reject_network_path(path)
    if path.is_symlink() or not path.is_dir() or any(path.iterdir()):
        raise PrivatePathError('Only a new empty private directory may be restricted.')
    if _is_windows():
        _windows_acl(path, kind='directory', protect_new=True)
        _checked_stat(path, kind='directory')
        return path
    if hasattr(os, 'getuid') and path.stat().st_uid != os.getuid():
        raise PrivatePathError('New private directory belongs to another user.')
    path.chmod(0o700)
    return verify_private_directory(path)


def secure_new_file(path, *, descriptor=None):
    path = Path(path)
    _reject_network_path(path)
    try:
        metadata = path.lstat()
        if not stat.S_ISREG(metadata.st_mode) or stat.S_ISLNK(metadata.st_mode) or metadata.st_size != 0:
            raise PrivatePathError('Only a new empty private file may be restricted.')
        if descriptor is not None:
            opened = os.fstat(descriptor)
            if (metadata.st_dev, metadata.st_ino) != (opened.st_dev, opened.st_ino):
                raise PrivatePathError('New private file identity changed.')
        if _is_windows():
            _windows_acl(path, kind='file', protect_new=True)
            _checked_stat(path, kind='file', descriptor=descriptor)
            return path
        if hasattr(os, 'getuid') and metadata.st_uid != os.getuid():
            raise PrivatePathError('New private file belongs to another user.')
        if descriptor is not None:
            os.fchmod(descriptor, 0o600)
        else:
            path.chmod(0o600)
        return verify_private_file(path, descriptor=descriptor)
    except OSError:
        raise PrivatePathError('New private file could not be restricted.') from None


def ensure_private_directory(path):
    path = Path(path)
    _reject_network_path(path)
    try:
        path.mkdir(mode=0o700, parents=True, exist_ok=False)
    except FileExistsError:
        return verify_private_directory(path)
    except OSError:
        raise PrivatePathError('Private directory could not be created.') from None
    return secure_new_directory(path)
