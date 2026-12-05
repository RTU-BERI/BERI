"""Local demo supervisor. Own children are stopped via an authenticated control socket.

Only this process's Popen objects receive signals; persisted PIDs are never kill targets.
The shared implementation deliberately uses the standard library on macOS/Linux/Windows.
"""
from __future__ import annotations

import argparse
import importlib.util
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import signal
import socket
import subprocess
import sys
import threading
import time
import urllib.request
import webbrowser

ROOT = Path(__file__).resolve().parents[2]
SELF = Path(__file__).resolve()
_private_spec = importlib.util.spec_from_file_location("beri_demo_private", ROOT / "backend/apps/demo_private.py")
_private = importlib.util.module_from_spec(_private_spec)
_private_spec.loader.exec_module(_private)


class DemoError(Exception):
    """Only safe diagnostic codes belong in this exception."""


def read_env(path):
    values = {}
    if not path.exists():
        return values
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        key, sep, value = line.partition("=")
        if not sep or re.fullmatch(r"[A-Z][A-Z0-9_]*", key.strip()) is None:
            raise DemoError("Invalid local .env syntax; use one KEY=value per line.")
        value = value.strip()
        if value[:1] in {"'", '"'}:
            if len(value) < 2 or value[-1] != value[0]:
                raise DemoError("Unclosed quote in local .env.")
            value = value[1:-1]
        if "\x00" in value or "\r" in value:
            raise DemoError("Invalid control character in local .env.")
        values[key.strip()] = value
    return values


def enabled(value):
    return str(value).lower() in {"true", "1", "yes", "on"}


def private_json(path, value):
    """Secure an empty temporary file before writing, then atomically publish."""
    path = Path(path)
    temp = path.with_name(path.name + "." + secrets.token_hex(8) + ".tmp")
    descriptor = None
    try:
        _private.ensure_private_directory(path.parent)
        if path.exists() or path.is_symlink():
            _private.verify_private_file(path)
        descriptor = os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        _private.secure_new_file(temp, descriptor=descriptor)
        with os.fdopen(descriptor, "w", encoding="utf-8") as out:
            descriptor = None
            json.dump(value, out, ensure_ascii=False, indent=2)
            out.flush()
            os.fsync(out.fileno())
        os.replace(temp, path)
    except _private.PrivatePathError:
        raise DemoError("Private runtime owner/permissions could not be verified.") from None
    finally:
        if descriptor is not None:
            os.close(descriptor)
        temp.unlink(missing_ok=True)


def load_json(path):
    try:
        _private.verify_private_file(path, max_bytes=1000000)
        descriptor = os.open(path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0))
        with os.fdopen(descriptor, encoding="utf-8") as source:
            _private.verify_private_file(path, descriptor=source.fileno(), max_bytes=1000000)
            return json.load(source)
    except (OSError, ValueError):
        return None


def port_free(port):
    with socket.socket() as sock:
        try:
            if os.name == "nt":
                # Windows REUSEADDR can hijack another listener. Exclusive bind
                # is the safe readiness probe on this platform.
                sock.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
            else:
                # A stopped TCP server can leave TIME_WAIT connections. Matching
                # ordinary POSIX server reuse avoids treating them as a live app.
                # REUSEPORT is deliberately never enabled.
                sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            sock.bind(("127.0.0.1", port))
            sock.listen(1)  # Reuse must still reject a real listener, not just bind.
        except OSError:
            return False
    return True


def pid_alive(pid):
    if not isinstance(pid, int) or pid <= 0:
        return False
    if os.name == "nt":
        import ctypes
        handle = ctypes.windll.kernel32.OpenProcess(0x1000 | 0x100000, False, pid)
        if not handle:
            return False
        try:
            return ctypes.windll.kernel32.WaitForSingleObject(handle, 0) == 0x102
        finally:
            ctypes.windll.kernel32.CloseHandle(handle)
    try:
        os.kill(pid, 0)  # Existence query only; never used to terminate a stored PID.
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True


def request_control(state, action):
    """Prove live supervisor ownership; stale/reused PIDs cannot authorize a stop."""
    if not isinstance(state, dict) or state.get("root") != str(ROOT):
        return None
    port = state.get("control_port")
    token = state.get("control_token")
    if not isinstance(port, int) or not 1 <= port <= 65535 or not isinstance(token, str) or len(token) != 64:
        return None
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=2) as client:
            client.settimeout(2)
            payload = {"token": token, "root": str(ROOT), "action": action}
            client.sendall(json.dumps(payload).encode() + b"\n")
            response = b""
            while b"\n" not in response and len(response) <= 65536:
                chunk = client.recv(4096)
                if not chunk:
                    return None
                response += chunk
        result = json.loads(response)
        if (result.get("root") != str(ROOT) or result.get("pid") != state.get("pid")
                or result.get("run_id") != state.get("run_id")):
            return None
        return result
    except (OSError, ValueError, TypeError):
        return None


class Config:
    def __init__(self):
        self.local = read_env(ROOT / ".env.demo")
        self.backend = read_env(ROOT / "backend/.env")
        self.bot = read_env(ROOT / "bot/.env")
        runtime_path = Path(self.local.get("DEMO_RUNTIME_DIR", str(ROOT / ".demo-runtime"))).expanduser()
        if not runtime_path.is_absolute():
            runtime_path = ROOT / runtime_path
        if runtime_path.is_symlink():
            raise DemoError("Runtime directory must not be a symlink.")
        self.runtime = runtime_path.resolve()
        default_runtime = ROOT / ".demo-runtime"
        if (self.runtime == ROOT or ROOT in self.runtime.parents) and not (
                self.runtime == default_runtime or default_runtime in self.runtime.parents):
            raise DemoError("Runtime inside the checkout must be under ignored .demo-runtime, never public/static content.")
        try:
            _private.ensure_private_directory(self.runtime)
        except _private.PrivatePathError:
            raise DemoError("Private runtime directory owner/permissions could not be verified.") from None
        self.state_path = self.runtime / "state.json"
        self.lock = self.runtime / "launch.lock"
        self.project = self.local.get("DEMO_COMPOSE_PROJECT", "beri-academic-demo")
        if re.fullmatch(r"beri-ac[a-z0-9_-]{1,50}", self.project) is None:
            raise DemoError("DEMO_COMPOSE_PROJECT must be a separate beri-ac* project.")
        self.volume = self.local.get("DEMO_POSTGRES_VOLUME", self.project + "_academic_postgres_data")
        self.python = None
        self.node = shutil.which("node")
        self.docker = shutil.which("docker")
        self.container = None
        self.container_started = False
        self.env = dict(os.environ)
        self.env.update(self.backend)
        self.env.pop("TELEGRAM_BOT_TOKEN", None)
        self.env.update({"DJANGO_SETTINGS_MODULE": "config.settings", "DJANGO_ALLOWED_HOSTS": "localhost,127.0.0.1", "PYTHONUNBUFFERED": "1"})

    def discover_python(self):
        configured = self.local.get("DEMO_PYTHON") or self.backend.get("DEMO_PYTHON")
        candidates = [Path(configured).expanduser()] if configured else []
        candidates = [path if path.is_absolute() else ROOT / path for path in candidates]
        if os.environ.get("VIRTUAL_ENV"):
            candidates.extend([Path(os.environ["VIRTUAL_ENV"]) / "bin/python", Path(os.environ["VIRTUAL_ENV"]) / "Scripts/python.exe"])
        candidates.extend([ROOT / ".venv/bin/python", ROOT / ".venv/Scripts/python.exe", ROOT / "backend/.venv/bin/python", ROOT / "backend/.venv/Scripts/python.exe"])
        self.python = next((str(p.absolute()) for p in candidates if p.is_file()), None)
        if not self.python:
            raise DemoError("Existing virtual environment not found. Set DEMO_PYTHON in local .env.demo; no environment was created.")
        result = self.capture([self.python, "-c", "import sys; print('%d.%d'%sys.version_info[:2])"])
        if result.strip() != "3.13":
            raise DemoError("The project virtual environment must use Python 3.13.")
        self.capture([self.python, "-c", "import django,rest_framework,environ,reportlab; import django.db.backends.postgresql.base"])

    def capture(self, args, *, cwd=ROOT, timeout=30, env=None):
        try:
            result = subprocess.run(args, cwd=cwd, env=self.env if env is None else env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=timeout, text=True)
        except (OSError, subprocess.TimeoutExpired):
            raise DemoError("A dependency/configuration check failed; no raw output is logged.") from None
        if result.returncode:
            raise DemoError("A dependency/configuration check failed; check installed dependencies and local configuration.")
        return result.stdout

    def validate(self):
        values = self.backend
        if not values or not enabled(values.get("DJANGO_DEBUG")):
            raise DemoError("Existing backend/.env with DJANGO_DEBUG=True is required.")
        if values.get("DB_NAME") != "beri_academic" or values.get("DB_HOST") not in {"localhost", "127.0.0.1"}:
            raise DemoError("Only the loopback beri_academic PostgreSQL is permitted.")
        try:
            self.port = int(values["DB_PORT"])
        except (KeyError, ValueError):
            raise DemoError("Explicit DB_PORT is required.") from None
        if not 1024 <= self.port <= 65535 or self.port in {5432, 55432, 8000, 5173}:
            raise DemoError("Use a separate non-default academic PostgreSQL port.")
        if not values.get("DB_USER") or not values.get("DB_PASSWORD") or not values.get("DJANGO_SECRET_KEY"):
            raise DemoError("DB_USER, DB_PASSWORD and DJANGO_SECRET_KEY must already be configured.")
        if values.get("PAYMENT_ADAPTER") != "test" or values.get("PAYMENT_TEST_SCENARIO", "succeeded") != "succeeded":
            raise DemoError("The standard local demo requires PAYMENT_ADAPTER=test and PAYMENT_TEST_SCENARIO=succeeded.")
        if enabled(values.get("DJANGO_COOKIE_SECURE", "True")):
            raise DemoError("Local HTTP demo requires DJANGO_COOKIE_SECURE=False.")
        self.discover_python()
        if not self.node or not self.docker:
            raise DemoError("Node.js and Docker with Compose must already be installed.")
        version = self.capture([self.node, "-p", "JSON.stringify(process.versions.node.split('.').map(Number))"])
        node_version = json.loads(version)
        if node_version[:2] < [22, 12]:
            raise DemoError("Node.js >=22.12 is required.")
        if not (ROOT / "frontend/node_modules/vite/bin/vite.js").is_file():
            raise DemoError("frontend/node_modules is missing. Run npm ci explicitly before starting.")
        self.capture([self.docker, "info", "--format", "{{.ServerVersion}}"])
        self.capture([self.docker, "compose", "version"])
        compose = json.loads(self.capture(self.compose() + ["config", "--format", "json"]))
        service = compose.get("services", {}).get("db", {})
        env = service.get("environment", {})
        ports = service.get("ports", [])
        if (service.get("image") != "postgres:17" or env.get("POSTGRES_DB") != "beri_academic"
                or env.get("POSTGRES_USER") != values["DB_USER"]
                or len(ports) != 1 or int(ports[0].get("target", 0)) != 5432
                or str(ports[0].get("published")) != str(self.port)
                or ports[0].get("host_ip") != "127.0.0.1"):
            raise DemoError("Compose PostgreSQL identity/port does not match the academic .env.")
        actual_volume = compose.get("volumes", {}).get("academic_postgres_data", {}).get("name")
        if actual_volume != self.volume:
            raise DemoError("Compose volume differs from DEMO_POSTGRES_VOLUME; refusing to create or replace data.")
        found = self.capture(self.compose() + ["ps", "--all", "--quiet", "db"]).strip().splitlines()
        if len(found) > 1:
            raise DemoError("More than one database container belongs to this project.")
        if found:
            self.container = self.inspect_container(found[0])
            self.validate_container(self.container)
        if not self.container or not self.container["State"]["Running"]:
            if not port_free(self.port):
                raise DemoError("Academic PostgreSQL port is occupied; no process was stopped.")
        for port in (8000, 5173):
            if not port_free(port):
                raise DemoError(f"Required local port {port} is occupied; no process was stopped.")

    def compose(self):
        return [self.docker, "compose", "-f", str(ROOT / "compose.academic.yaml"), "--env-file", str(ROOT / "backend/.env"), "-p", self.project]

    def inspect_container(self, identifier):
        return json.loads(self.capture([self.docker, "inspect", identifier]))[0]

    def validate_container(self, container):
        labels = container.get("Config", {}).get("Labels", {})
        env = dict(line.split("=", 1) for line in container["Config"].get("Env", []) if "=" in line)
        mounts = container.get("Mounts", [])
        ports = container.get("HostConfig", {}).get("PortBindings", {}).get("5432/tcp", [])
        if (labels.get("com.docker.compose.project") != self.project
                or labels.get("com.docker.compose.service") != "db"
                or env.get("POSTGRES_DB") != "beri_academic" or env.get("POSTGRES_USER") != self.backend["DB_USER"]
                or not any(m.get("Type") == "volume" and m.get("Name") == self.volume and m.get("Destination") == "/var/lib/postgresql/data" for m in mounts)
                or len(ports) != 1 or ports[0].get("HostIp") != "127.0.0.1" or ports[0].get("HostPort") != str(self.port)):
            raise DemoError("Existing container identity/volume/bindings differ; refusing to recreate or touch it.")


# A conservative output allowlist: arbitrary application output can contain party data.
# Raw stderr/tracebacks are never copied into local demo logs.
def safe_output(line):
    if line.strip() == "bot_polling_ready":
        return "bot_polling_ready"
    match = re.search(r'"(GET|POST|PUT|PATCH|DELETE|HEAD|OPTIONS) ([^ ?"]+)(?:\?[^ "]*)? HTTP/[0-9.]+" ([0-9]{3})', line)
    if match:
        method, path, code = match.groups()
        public_paths = {
            "/api/auth/csrf/", "/api/auth/me/", "/api/auth/login/", "/api/auth/logout/", "/api/auth/register/",
            "/api/integrations/addresses/", "/api/integrations/organizations/", "/api/integrations/exchange-rates/",
            "/api/categories/", "/api/products/", "/api/pickup-points/", "/api/contracts/", "/catalog", "/admin/",
        }
        # Unknown and dynamic routes may contain names, addresses or arbitrary
        # user input even without a query string. Never copy them into logs.
        route = path if path in public_paths else "[redacted-route]"
        return f"http {method} {route} {code}"
    if re.fullmatch(r"created=\d+ existing=\d+ busy=\d+ errors=\d+", line.strip()):
        return line.strip()
    if "System check identified no issues" in line:
        return "system-check: no issues"
    return None


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def verify_telegram_identity(token, username):
    """Fixed HTTPS getMe only; no update is consumed and no raw provider error escapes."""
    if (re.fullmatch(r"[0-9]+:[A-Za-z0-9_-]{20,}", token) is None
            or re.fullmatch(r"[A-Za-z0-9_]{5,32}", username) is None):
        return False
    try:
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())
        request = urllib.request.Request("https://api.telegram.org/bot" + token + "/getMe", data=b"", method="POST")
        with opener.open(request, timeout=10) as response:
            body = response.read(65537)
            if response.status != 200 or len(body) > 65536:
                return False
        value = json.loads(body)
        return value.get("ok") is True and value.get("result", {}).get("is_bot") is True and value["result"].get("username", "").lower() == username.lower()
    except Exception:
        return False


def public_process_env(base=None):
    """Frontend/bot processes never inherit database or Django configuration."""
    source = os.environ if base is None else base
    return {key: value for key, value in source.items()
            if not any(marker in key.upper() for marker in ("TOKEN", "PASSWORD", "SECRET", "API_KEY"))
            and not key.upper().startswith(("DB_", "DJANGO_", "PAYMENT_", "DADATA_", "AC_", "BERI_"))}


def bot_process_env(bot, *, base=None):
    env = public_process_env(base)
    env.update({key: bot[key] for key in ("TELEGRAM_BOT_TOKEN", "AC_BOT_SERVICE_TOKEN", "AC_BACKEND_URL") if key in bot})
    env["PYTHONUNBUFFERED"] = "1"
    return env


class Supervisor:
    def __init__(self, config, run_id):
        self.config = config
        self.run_id = run_id
        self.stop_event = threading.Event()
        self.control_closed = threading.Event()
        self.retry_cleanup = threading.Event()
        self.bot_ready = threading.Event()
        self.guard = threading.RLock()
        self.children = {}
        self.threads = []
        self.log_dir = config.runtime / "logs"
        _private.ensure_private_directory(self.log_dir)
        self.private_logs = set()
        self.server = socket.socket()
        self.server.bind(("127.0.0.1", 0))
        self.server.listen(4)
        self.server.settimeout(.5)
        self.state = {"root": str(ROOT), "pid": os.getpid(), "run_id": run_id,
                      "control_token": secrets.token_hex(32), "control_port": self.server.getsockname()[1],
                      "phase": "starting", "components": {}, "compose_project": config.project,
                      "started_at": datetime.now(timezone.utc).isoformat(), "cleanup_confirmed": False}
        self.publish()

    def publish(self):
        with self.guard:
            private_json(self.config.state_path, self.state)

    def event(self, component, code):
        with self.guard:
            path = self.log_dir / (component + ".log")
            created = not path.exists()
            if not created and path not in self.private_logs:
                _private.verify_private_file(path)
            fd = os.open(path, os.O_WRONLY | os.O_APPEND | os.O_CREAT | getattr(os, "O_NOFOLLOW", 0) | (os.O_EXCL if created else 0), 0o600)
            try:
                if created:
                    _private.secure_new_file(path, descriptor=fd)
                elif path not in self.private_logs:
                    _private.verify_private_file(path, descriptor=fd)
                self.private_logs.add(path)
                with os.fdopen(fd, "a", encoding="utf-8") as out:
                    fd = None
                    out.write(datetime.now(timezone.utc).isoformat() + " " + code + "\n")
            finally:
                if fd is not None:
                    os.close(fd)

    def component(self, name, status, **fields):
        with self.guard:
            self.state["components"][name] = {"status": status, **fields}
            self.publish()

    def control(self):
        while not self.control_closed.is_set():
            try:
                client, _ = self.server.accept()
            except socket.timeout:
                continue
            except OSError:
                break
            with client:
                client.settimeout(2)
                try:
                    line = b""
                    while b"\n" not in line and len(line) <= 4096:
                        chunk = client.recv(1024)
                        if not chunk:
                            break
                        line += chunk
                    value = json.loads(line)
                    if (not secrets.compare_digest(str(value.get("token", "")), self.state["control_token"])
                            or value.get("root") != str(ROOT) or value.get("action") not in {"status", "stop"}):
                        continue
                    if value["action"] == "stop":
                        self.stop_event.set()
                        self.retry_cleanup.set()
                    with self.guard:
                        response = {k: self.state[k] for k in ["root", "pid", "run_id", "phase", "components"]}
                    client.sendall(json.dumps(response).encode() + b"\n")
                except (OSError, ValueError, TypeError):
                    pass

    def drain(self, name, stream):
        suppressed = False
        for raw in stream:
            if name == "telegram" and raw.strip() == "bot_polling_ready":
                self.bot_ready.set()
            line = safe_output(raw)
            if line:
                self.event(name, line)
            elif not suppressed:
                self.event(name, "application-output-suppressed-for-privacy")
                suppressed = True
        stream.close()

    def spawn(self, name, command, cwd, *, env=None):
        options = {"start_new_session": True} if os.name != "nt" else {"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP}
        # Registration and shutdown snapshots share the same lock: no child can
        # slip between the stop flag check and the owned-child snapshot.
        with self.guard:
            if self.stop_event.is_set():
                raise DemoError("Stopped during startup.")
            child = subprocess.Popen(command, cwd=cwd, env=env or self.config.env, stdin=subprocess.DEVNULL,
                                     stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                                     encoding="utf-8", errors="replace", **options)
            child._demo_stop_lock = threading.Lock()
            self.children[name] = child
            self.component(name, "running", pid=child.pid)
        thread = threading.Thread(target=self.drain, args=(name, child.stdout), daemon=True)
        thread.start()
        self.event(name, "started")
        return child

    @staticmethod
    def terminate(child):
        with getattr(child, "_demo_stop_lock", threading.Lock()):
            Supervisor._terminate_owned(child)

    @staticmethod
    def _terminate_owned(child):
        # poll() keeps the Popen child ownership/exit state authoritative. Never signal a stored PID.
        if child.poll() is not None:
            return
        if os.name == "nt":
            try:
                child.send_signal(signal.CTRL_BREAK_EVENT)
            except OSError:
                child.terminate()
        else:
            os.killpg(child.pid, signal.SIGTERM)
        try:
            child.wait(timeout=10)
        except subprocess.TimeoutExpired:
            if child.poll() is None:
                if os.name == "nt":
                    child.kill()
                else:
                    os.killpg(child.pid, signal.SIGKILL)
                child.wait(timeout=5)

    def step(self, name, command, *, cwd=None, timeout=120, optional=False):
        child = self.spawn(name, command, cwd or ROOT / "backend")
        deadline = time.monotonic() + timeout
        while child.poll() is None:
            if self.stop_event.wait(.1) or time.monotonic() >= deadline:
                self.terminate(child)
                break
        code = child.wait()
        with self.guard:
            self.children.pop(name, None)
        self.component(name, "ok" if code == 0 else "unavailable", exit_code=code)
        self.event(name, f"exit={code}")
        if code and not optional:
            raise DemoError(f"Component {name} failed; see private status/logs.")
        return code == 0

    def manage(self, *args):
        return [self.config.python, "manage.py", *args]

    def wait_http(self, name, url, child):
        deadline = time.monotonic() + 45
        while time.monotonic() < deadline and not self.stop_event.is_set():
            if child.poll() is not None:
                raise DemoError(f"Component {name} exited before readiness.")
            try:
                with urllib.request.urlopen(url, timeout=1) as response:
                    if response.status == 200:
                        return
            except OSError:
                pass
            self.stop_event.wait(.25)
        raise DemoError(f"Component {name} did not become ready.")

    def start_database(self):
        cfg = self.config
        if cfg.container:
            if not cfg.container["State"]["Running"]:
                cfg.capture([cfg.docker, "start", cfg.container["Id"]])
                cfg.container_started = True
        else:
            try:
                cfg.capture(cfg.compose() + ["up", "-d", "--wait", "db"], timeout=100)
            finally:
                # Even a readiness timeout may have created our own container.
                # Record and validate it so partial startup can stop it safely.
                identifier = cfg.capture(cfg.compose() + ["ps", "--all", "--quiet", "db"]).strip()
                if identifier:
                    cfg.container = cfg.inspect_container(identifier)
                    cfg.validate_container(cfg.container)
                    cfg.container_started = True
        deadline = time.monotonic() + 90
        while time.monotonic() < deadline and not self.stop_event.is_set():
            cfg.container = cfg.inspect_container(cfg.container["Id"])
            if cfg.container["State"].get("Health", {}).get("Status") == "healthy":
                break
            self.stop_event.wait(.5)
        else:
            raise DemoError("Academic PostgreSQL did not become healthy.")
        self.state["container_id"] = cfg.container["Id"]
        self.state["container_started_by_demo"] = cfg.container_started
        self.component("postgresql", "ready", port=cfg.port)
        identity_code = (
            "from django.db import connection; from django.conf import settings; "
            "connection.ensure_connection(); "
            "c=connection.cursor(); c.execute(\"SELECT current_database(),current_user,current_setting('server_version_num')\"); "
            "row=c.fetchone(); "
            "assert row[0]=='beri_academic' and row[1]==settings.DATABASES['default']['USER'] and 170000<=int(row[2])<180000; "
            "assert settings.DEBUG and settings.DATABASES['default']['HOST'] in ('127.0.0.1','localhost'); "
            "print('database-identity-confirmed')"
        )
        self.step("database-check", self.manage("shell", "-c", identity_code))

    def periodic(self, name, command, interval, *, delay=0):
        with self.guard:
            self.state["components"].setdefault(name, {"status": "scheduled", "interval_seconds": interval})
            self.publish()
        def loop():
            if self.stop_event.wait(delay):
                return
            while not self.stop_event.is_set():
                try:
                    self.step(name, command, timeout=120, optional=True)
                except Exception:
                    if not self.stop_event.is_set():
                        self.component(name, "unavailable")
                        self.event(name, "job-failed-no-raw-output")
                if self.stop_event.wait(interval):
                    break
        thread = threading.Thread(target=loop, name=name, daemon=True)
        self.threads.append(thread)
        thread.start()

    def telegram(self):
        backend, bot = self.config.backend, self.config.bot
        if not bot.get("TELEGRAM_BOT_TOKEN") or not backend.get("AC_BOT_USERNAME"):
            self.component("telegram", "not-configured")
            self.component("scheduler", "not-started")
            return
        if (backend.get("AC_BOT_SERVICE_TOKEN") != bot.get("AC_BOT_SERVICE_TOKEN")
                or bot.get("AC_BOT_SERVICE_TOKEN") == bot.get("TELEGRAM_BOT_TOKEN")):
            self.component("telegram", "configuration-mismatch")
            self.component("scheduler", "not-started")
            return
        try:
            self.config.capture([self.config.python, "-c", "import aiogram,httpx; from bot.config import load_settings; load_settings()"], env=bot_process_env(bot))
        except DemoError:
            self.component("telegram", "dependencies-or-configuration-unavailable")
            self.component("scheduler", "not-started")
            return
        if not verify_telegram_identity(bot["TELEGRAM_BOT_TOKEN"], backend["AC_BOT_USERNAME"]):
            self.component("telegram", "identity-or-network-unavailable")
            self.component("scheduler", "not-started")
            return
        bot_env = bot_process_env(bot)
        self.bot_ready.clear()
        poller = self.spawn("telegram", [self.config.python, "-m", "bot"], ROOT, env=bot_env)
        deadline = time.monotonic() + 20
        while not self.bot_ready.is_set() and poller.poll() is None and not self.stop_event.is_set() and time.monotonic() < deadline:
            self.bot_ready.wait(.1)
        if not self.bot_ready.is_set() or poller.poll() is not None:
            self.terminate(poller)
            self.component("telegram", "polling-lock-or-startup-unavailable")
            self.component("scheduler", "not-started")
            return
        self.component("telegram", "ready", pid=poller.pid)
        self.spawn("scheduler", [self.config.python, "-m", "bot", "--scheduler"], ROOT, env=bot_env)

    def run(self, seed=False):
        control_thread = threading.Thread(target=self.control, daemon=True)
        control_thread.start()
        signal.signal(signal.SIGTERM, lambda *_: self.stop_event.set())
        signal.signal(signal.SIGINT, lambda *_: self.stop_event.set())
        try:
            self.config.validate()
            self.start_database()
            self.step("django-check", self.manage("check"))
            self.step("migrations", self.manage("migrate", "--noinput"))
            if seed:
                if not enabled(self.config.backend.get("BERI_DEMO_DATA_ENABLED")):
                    raise DemoError("--seed requires BERI_DEMO_DATA_ENABLED=True in existing backend/.env.")
                self.step("seed", self.manage("seed_demo", "--confirm-demo"), timeout=900)
            self.step("exchange-rates", self.manage("refresh_exchange_rates"), timeout=30, optional=True)
            backend = self.spawn("backend", self.manage("run_local_demo", "127.0.0.1:8000", "--noreload"), ROOT / "backend")
            self.wait_http("backend", "http://127.0.0.1:8000/api/auth/csrf/", backend)
            frontend_env = public_process_env()
            frontend = self.spawn("frontend", [self.config.node, str(ROOT / "frontend/node_modules/vite/bin/vite.js"), "--host", "127.0.0.1"], ROOT / "frontend", env=frontend_env)
            self.wait_http("frontend", "http://127.0.0.1:5173/catalog", frontend)
            self.telegram()
            self.component("dadata", "configured" if self.config.backend.get("DADATA_API_KEY") else "not-configured")
            self.periodic("pdf-generator", self.manage("generate_contract_documents"), 60)
            self.periodic("reservation-expiry", self.manage("expire_reservations"), 60)
            self.periodic("exchange-rates", self.manage("refresh_exchange_rates"), 86400, delay=86400)
            self.state["phase"] = "running"
            self.publish()
            while not self.stop_event.wait(.5):
                with self.guard:
                    for name, child in list(self.children.items()):
                        if child.poll() is not None:
                            self.component(name, "exited", exit_code=child.returncode)
                    if backend.poll() is not None or frontend.poll() is not None:
                        self.state["phase"] = "degraded"
                        self.publish()
        except Exception as error:
            self.state["phase"] = "failed"
            self.state["error"] = str(error) if isinstance(error, DemoError) else "Unexpected launcher failure; application output remains private."
            self.event("supervisor", "startup-failed")
            self.publish()
        finally:
            failed = self.state["phase"] == "failed"
            self.stop_event.set()
            self.state["phase"] = "stopping"
            self.publish()
            # A stop is not complete merely because we attempted it. Keep the
            # authenticated supervisor and ownership lock until every owned
            # child, worker and started container has a confirmed exit.
            while not self.cleanup_once():
                self.state["phase"] = "stop-incomplete"
                self.state["cleanup_confirmed"] = False
                self.publish()
                self.retry_cleanup.wait(5)
                self.retry_cleanup.clear()
            self.control_closed.set()
            self.server.close()
            control_thread.join(timeout=3)
            self.state["phase"] = "failed" if failed else "stopped"
            self.state["cleanup_confirmed"] = True
            self.publish()
            owner = load_json(self.config.lock / "owner.json")
            if owner and owner.get("run_id") == self.run_id:
                (self.config.lock / "owner.json").unlink()
                self.config.lock.rmdir()

    def cleanup_once(self):
        self.stop_event.set()
        complete = True
        with self.guard:
            children = list(self.children.items())
        for name, child in reversed(children):
            try:
                self.terminate(child)
            except (OSError, subprocess.TimeoutExpired):
                pass
            if child.poll() is None:
                complete = False
                self.component(name, "stop-incomplete", pid=child.pid)
            else:
                self.component(name, "stopped", exit_code=child.returncode)
        for thread in self.threads:
            thread.join(timeout=3)
            if thread.is_alive():
                complete = False
        # Do not stop the database while an owned application may still be using it.
        if self.config.container_started and self.config.container:
            if not complete:
                self.component("postgresql", "waiting-for-owned-processes")
            else:
                try:
                    current = self.config.inspect_container(self.config.container["Id"])
                    self.config.validate_container(current)
                    if current["State"]["Running"]:
                        self.config.capture([self.config.docker, "stop", "--time", "15", current["Id"]], timeout=25)
                    confirmed = self.config.inspect_container(current["Id"])
                    self.config.validate_container(confirmed)
                    if confirmed["State"]["Running"]:
                        raise DemoError("Database stop is not yet confirmed.")
                    self.component("postgresql", "stopped")
                except Exception:
                    complete = False
                    self.component("postgresql", "stop-incomplete")
        return complete


def display(config, state):
    print("БЕРИ — локальная учебная среда:", state.get("phase", "unknown"))
    for name, value in state.get("components", {}).items():
        print(f"  {name}: {value.get('status', 'unknown')}")
    if state.get("error"):
        print("  Ошибка:", state["error"])
    print("Сайт: http://localhost:5173/catalog")
    print("Django Admin: http://localhost:8000/admin/")
    if re.fullmatch(r"[A-Za-z0-9_]{5,32}", config.backend.get("AC_BOT_USERNAME", "")):
        print("Telegram: https://t.me/" + config.backend["AC_BOT_USERNAME"])
    print("Приватные логи:", config.runtime / "logs")
    print("Остановка: ./stop_demo.sh (Windows: ./stop_demo.ps1)")


def start(config, args):
    state = load_json(config.state_path)
    live = request_control(state, "status")
    if live:
        display(config, live)
        if getattr(args, "seed", False):
            raise DemoError("Already running: seed was not executed. Stop this demo before start_demo --seed.")
        print("Supervisor уже существует; второй экземпляр не создан.")
        return 0 if live.get("phase") == "running" else 1
    # Do not steal a lock from a live or unknown process, even if its socket is unavailable.
    if config.lock.exists():
        owner = load_json(config.lock / "owner.json")
        if not owner or pid_alive(owner.get("pid")):
            raise DemoError("A live/incomplete launcher lock exists; no process was terminated. Inspect private runtime state.")
        if state and not state.get("cleanup_confirmed"):
            raise DemoError("Previous supervisor exit/cleanup is unconfirmed; ownership is retained and no stored PID was signalled.")
        stale = config.runtime / ("stale-lock-" + secrets.token_hex(6))
        config.lock.rename(stale)  # Preserve evidence instead of deleting arbitrary stale contents.
    config.validate()
    config.lock.mkdir(mode=0o700)
    _private.secure_new_directory(config.lock)
    run_id = secrets.token_hex(16)
    private_json(config.lock / "owner.json", {"pid": os.getpid(), "run_id": run_id})
    env = dict(os.environ)
    env["BERI_DEMO_RUN_ID"] = run_id
    options = {"start_new_session": True} if os.name != "nt" else {"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.DETACHED_PROCESS}
    with open(os.devnull, "w") as null:
        child = subprocess.Popen([sys.executable, str(SELF), "supervise", *( ["--seed"] if args.seed else [])], cwd=ROOT, env=env, stdin=subprocess.DEVNULL, stdout=null, stderr=null, **options)
    deadline = time.monotonic() + (1000 if args.seed else 200)
    while time.monotonic() < deadline:
        state = load_json(config.state_path)
        if state and state.get("run_id") == run_id:
            if state.get("phase") in {"running", "failed", "degraded", "stop-incomplete"}:
                display(config, state)
                if state["phase"] == "running":
                    if not args.no_browser:
                        try:
                            webbrowser.open("http://localhost:5173/catalog")
                        except Exception:
                            print("Откройте ссылку сайта вручную.")
                    return 0
                return 1
        if child.poll() is not None:
            if state and state.get("run_id") == run_id:
                display(config, state)
                return 1
            raise DemoError("Supervisor stopped during startup; inspect private runtime state.")
        time.sleep(.2)
    raise DemoError("Startup timed out; inspect status and run stop_demo before retrying.")


def stop(config):
    state = load_json(config.state_path)
    if (not state and not config.lock.exists()) or (state and state.get("phase") in {"stopped", "failed"}
            and state.get("cleanup_confirmed") is True and not config.lock.exists()):
        print("Учебная среда уже остановлена. Данные и volumes сохранены.")
        return 0
    live = request_control(state, "stop")
    if not live:
        if state and not pid_alive(state.get("pid")):
            raise DemoError("Supervisor is absent but prior component exits are unconfirmed. Ownership is retained; no stored PID or container was stopped.")
        raise DemoError("Cannot authenticate supervisor ownership; no stored PID or container was stopped.")
    deadline = time.monotonic() + 60
    while time.monotonic() < deadline:
        current = load_json(config.state_path)
        if current and current.get("run_id") == state.get("run_id") and current.get("phase") in {"stopped", "failed"} and current.get("cleanup_confirmed") is True and not config.lock.exists():
            print("Учебные процессы остановлены; БД, volumes, PDF и .env сохранены.")
            return 0
        time.sleep(.2)
    raise DemoError("Stop not yet confirmed; inspect private status. No unrelated process was terminated.")


def main(argv=None):
    parser = argparse.ArgumentParser(description="Safe existing BERI academic demo environment")
    parser.add_argument("action", choices=["start", "stop", "status", "supervise"])
    parser.add_argument("--seed", action="store_true")
    parser.add_argument("--no-browser", action="store_true")
    parser.add_argument("--status", action="store_true")
    args = parser.parse_args(argv)
    config = Config()
    if args.action == "supervise":
        run_id = os.environ.get("BERI_DEMO_RUN_ID", "")
        owner = load_json(config.lock / "owner.json")
        if not owner or not secrets.compare_digest(owner.get("run_id", ""), run_id):
            raise DemoError("Supervisor must be launched by start_demo.")
        private_json(config.lock / "owner.json", {"pid": os.getpid(), "run_id": run_id})
        Supervisor(config, run_id).run(seed=args.seed)
        return 0
    if args.action == "status" or args.status:
        stored = load_json(config.state_path)
        live = request_control(stored, "status")
        display(config, live or stored or {"phase": "stopped-or-unreachable", "components": {}})
        return 0 if live else 1
    return start(config, args) if args.action == "start" else stop(config)


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except DemoError as error:
        print("БЕРИ:", error, file=sys.stderr)
        raise SystemExit(1)
    except Exception:
        print("БЕРИ: unexpected launcher/configuration error; no raw application or secret output was logged.", file=sys.stderr)
        raise SystemExit(1)
