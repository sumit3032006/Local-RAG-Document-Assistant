"""Shared environment bootstrap for the launcher, setup and installer.

The application supports two layouts:

* source checkout - ``backend/.venv`` is reused when valid;
* installed build - a user-writable virtual environment is created under
  ``%LOCALAPPDATA%\\LocalRAGDocumentAssistant\\runtime``.  Nothing is written
  into the installation directory, so an uninstall/upgrade never touches the
  user's documents, SQLite history or Chroma database.

Python packages are installed only when they are missing or when the
requirements file changes.  Models are never downloaded here; that is an
explicit, consent-based action in the first-run setup screen.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path

APP_ROOT = Path(__file__).resolve().parents[1]
APP_NAME = "Local RAG Document Assistant"
USER_FOLDER = "LocalRAGDocumentAssistant"
MIN_PYTHON = (3, 11)
REQUIRED_DISTRIBUTIONS = (
    "fastapi",
    "uvicorn",
    "pydantic",
    "pydantic-settings",
    "python-multipart",
    "httpx",
    "chromadb",
    "PyMuPDF",
    "python-docx",
)
REQUIRED_IMPORTS = (
    "fastapi",
    "uvicorn",
    "pydantic_settings",
    "multipart",
    "httpx",
    "chromadb",
    "fitz",
    "docx",
)

_CREATE_NO_WINDOW = (
    getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0
)


class BootstrapError(RuntimeError):
    """A user-facing bootstrap failure."""


@dataclass(frozen=True)
class RuntimePaths:
    python: Path
    kind: str
    venv: Path | None
    data_dir: Path


def _env_path(name: str) -> Path | None:
    value = os.environ.get(name)
    if not value:
        return None
    return Path(value).expanduser().resolve()


def user_root() -> Path:
    override = _env_path("LRA_USER_ROOT")
    if override:
        return override
    base = os.environ.get("LOCALAPPDATA") or os.environ.get("APPDATA")
    if base:
        return Path(base) / USER_FOLDER
    return Path.home() / ".local" / "share" / USER_FOLDER


def data_dir() -> Path:
    override = _env_path("LRA_DATA_DIR")
    return override if override else user_root() / "data"


def run_dir() -> Path:
    return data_dir() / "run"


def logs_dir() -> Path:
    return data_dir() / "logs"


def user_venv_dir() -> Path:
    return user_root() / "runtime" / "venv"


def frontend_dir() -> Path:
    return APP_ROOT / "frontend"


def frontend_dist() -> Path:
    return frontend_dir() / "dist"


def backend_dir() -> Path:
    return APP_ROOT / "backend"


def requirements_path() -> Path:
    return backend_dir() / "requirements.txt"


def venv_python(directory: Path) -> Path:
    if os.name == "nt":
        return directory / "Scripts" / "python.exe"
    return directory / "bin" / "python"


def bundled_python() -> Path:
    if os.name == "nt":
        candidate = APP_ROOT / "runtime" / "python" / "python.exe"
    else:
        candidate = APP_ROOT / "runtime" / "python" / "bin" / "python3"
    return candidate


def requirements_digest() -> str:
    path = requirements_path()
    try:
        return hashlib.sha256(path.read_bytes()).hexdigest()
    except OSError:
        return ""


def _clean_output(value: str | bytes | None, limit: int = 1600) -> str:
    if value is None:
        return ""
    if isinstance(value, bytes):
        value = value.decode("utf-8", "replace")
    value = value.strip()
    if len(value) > limit:
        value = "..." + value[-limit:]
    return value


def _run(
    command: list[str],
    *,
    timeout: float | None = None,
    capture: bool = True,
    cwd: Path | None = None,
) -> subprocess.CompletedProcess:
    return subprocess.run(
        command,
        cwd=str(cwd) if cwd else None,
        capture_output=capture,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
        creationflags=_CREATE_NO_WINDOW,
    )


def _probe_python(path: Path | str, extra_args: list[str] | None = None) -> dict | None:
    command = [str(path)]
    if extra_args:
        command.extend(extra_args)
    command.extend(
        [
            "-c",
            "import json,sys; print(json.dumps({"
            "'executable': sys.executable, "
            "'version': list(sys.version_info[:3]), "
            "'prefix': sys.prefix, "
            "'base_prefix': getattr(sys, 'base_prefix', sys.prefix)}))",
        ]
    )
    try:
        result = _run(command, timeout=20)
    except (OSError, subprocess.SubprocessError):
        return None
    if result.returncode != 0:
        return None
    for line in reversed((result.stdout or "").splitlines()):
        try:
            payload = json.loads(line)
        except ValueError:
            continue
        if isinstance(payload, dict) and payload.get("executable"):
            return payload
    return None


def _version_ok(info: dict) -> bool:
    version = info.get("version") or []
    return tuple(version[:2]) >= MIN_PYTHON


def find_base_python() -> Path | None:
    """Find a usable Python 3.11+ interpreter for creating the user venv."""
    candidates: list[tuple[Path | str, list[str] | None]] = []

    env_value = os.environ.get("LRA_BASE_PYTHON")
    if env_value:
        candidates.append((env_value, None))

    candidates.append((sys.executable, None))
    for name in ("python", "python3"):
        found = shutil.which(name)
        if found:
            candidates.append((found, None))

    if os.name == "nt":
        py_launcher = shutil.which("py")
        if py_launcher:
            candidates.append((py_launcher, ["-3.11"]))
            candidates.append((py_launcher, ["-3"]))
        for variable in ("LOCALAPPDATA", "ProgramFiles", "ProgramFiles(x86)"):
            base = os.environ.get(variable)
            if not base:
                continue
            programs = Path(base)
            if variable == "LOCALAPPDATA":
                programs = programs / "Programs"
            for pattern in ("Python3*", "Python3*\\python.exe"):
                for candidate in programs.glob(pattern):
                    if candidate.is_dir():
                        candidate = candidate / "python.exe"
                    if candidate.is_file():
                        candidates.append((candidate, None))

    seen: set[str] = set()
    for candidate, extra_args in candidates:
        probe_key = f"{candidate}|{extra_args or []}"
        if probe_key in seen:
            continue
        seen.add(probe_key)
        info = _probe_python(candidate, extra_args)
        if not info or not _version_ok(info):
            continue
        executable = Path(info["executable"])
        if executable.is_file():
            return executable.resolve()
    return None


def _dependencies_status(python: Path) -> tuple[bool, dict]:
    names = ", ".join(repr(name) for name in REQUIRED_DISTRIBUTIONS)
    imports = ", ".join(REQUIRED_IMPORTS)
    code = (
        "import json, sys\n"
        "if sys.version_info[:2] < (3, 11):\n"
        "    print(json.dumps({'ok': False, 'reason': 'Python 3.11+ required'}))\n"
        "    raise SystemExit(0)\n"
        "import importlib.metadata as metadata\n"
        f"names = [{names}]\n"
        "versions = {}\n"
        "missing = []\n"
        "for name in names:\n"
        "    try:\n"
        "        versions[name] = metadata.version(name)\n"
        "    except Exception:\n"
        "        missing.append(name)\n"
        f"exec('import {imports}')\n"
        "print(json.dumps({'ok': not missing, 'missing': missing, "
        "'versions': versions, 'executable': sys.executable}))\n"
    )
    try:
        result = _run([str(python), "-c", code], timeout=120)
    except (OSError, subprocess.SubprocessError) as exc:
        return False, {"ok": False, "reason": str(exc)}
    for line in reversed((result.stdout or "").splitlines()):
        try:
            payload = json.loads(line)
        except ValueError:
            continue
        if isinstance(payload, dict):
            payload.setdefault("ok", False)
            if result.returncode != 0:
                payload["ok"] = False
                payload.setdefault("reason", _clean_output(result.stderr))
            return bool(payload.get("ok")), payload
    return False, {
        "ok": False,
        "reason": _clean_output(result.stderr) or "Dependency check failed.",
    }


def _requirements_marker(environment_dir: Path) -> Path:
    return environment_dir / "lra-requirements.json"


def _read_marker(environment_dir: Path) -> dict:
    try:
        payload = json.loads(_requirements_marker(environment_dir).read_text("utf-8"))
        return payload if isinstance(payload, dict) else {}
    except (OSError, ValueError):
        return {}


def _write_marker(environment_dir: Path, digest: str, python: Path) -> None:
    try:
        environment_dir.mkdir(parents=True, exist_ok=True)
        _requirements_marker(environment_dir).write_text(
            json.dumps(
                {
                    "requirements_sha256": digest,
                    "python": str(python),
                    "updated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                },
                indent=2,
            ),
            "utf-8",
        )
    except OSError:
        # A read-only bundled runtime is still usable without a marker.
        pass


def _ensure_pip(python: Path) -> None:
    try:
        result = _run([str(python), "-m", "pip", "--version"], timeout=60)
    except (OSError, subprocess.SubprocessError) as exc:
        raise BootstrapError("Python's pip module could not be started.") from exc
    if result.returncode == 0:
        return
    ensurepip = _run([str(python), "-m", "ensurepip", "--upgrade"], timeout=180)
    if ensurepip.returncode != 0:
        raise BootstrapError(
            "Python's pip module is unavailable. Reinstall Python 3.11 and "
            "select the pip component."
        )


def _install_requirements(python: Path, *, quiet: bool = False) -> None:
    requirements = requirements_path()
    if not requirements.is_file():
        raise BootstrapError(
            f"Missing dependency list: {requirements}. Reinstall the application."
        )
    _ensure_pip(python)
    if not quiet:
        print("Installing Python dependencies (first run only; this can take a few minutes)...")
    command = [
        str(python),
        "-m",
        "pip",
        "install",
        "--disable-pip-version-check",
        "--no-input",
        "-r",
        str(requirements),
    ]
    result = subprocess.run(
        command,
        capture_output=quiet,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    if result.returncode != 0:
        detail = _clean_output(
            (result.stderr or "") + "\n" + (result.stdout or "")
        )
        raise BootstrapError(
            "Python dependency installation failed. Check your internet "
            "connection and try again.\n" + detail
        )


def _create_venv(base_python: Path, target: Path) -> Path:
    python = venv_python(target)
    if python.is_file() and _probe_python(python):
        return python

    if target.exists():
        # A broken/half-created virtual environment is disposable. Never touch
        # the persistent data directory while repairing it.
        shutil.rmtree(target, ignore_errors=True)
    target.parent.mkdir(parents=True, exist_ok=True)
    print(f"Creating the local Python environment at {target}...")
    result = _run([str(base_python), "-m", "venv", str(target)], timeout=300)
    if result.returncode != 0 or not python.is_file():
        raise BootstrapError(
            "A local Python environment could not be created.\n"
            + _clean_output((result.stderr or "") + "\n" + (result.stdout or ""))
        )
    _ensure_pip(python)
    return python


def _candidate_targets() -> list[tuple[Path, str]]:
    bundled = bundled_python()
    targets: list[tuple[Path, str]] = []
    if bundled.is_file():
        targets.append((bundled, "bundled"))
    development_venv = backend_dir() / ".venv"
    if venv_python(development_venv).is_file():
        targets.append((venv_python(development_venv), "development"))
    targets.append((venv_python(user_venv_dir()), "user"))
    return targets


def choose_runtime_python() -> Path | None:
    """Return an existing interpreter whose dependencies are importable."""
    override = _env_path("LRA_PYTHON")
    if override:
        if override.is_file() and _dependencies_status(override)[0]:
            return override
        return None
    for python, _kind in _candidate_targets():
        if python.is_file() and _dependencies_status(python)[0]:
            return python
    return None


def ensure_environment(*, force: bool = False, quiet: bool = False) -> RuntimePaths:
    """Create/repair the venv and ensure requirements are installed.

    Existing source-checkout virtual environments are reused. When an
    installed copy has no bundled runtime, a private venv is created under the
    user's local application data directory.
    """
    base_python = find_base_python()
    if not base_python:
        raise BootstrapError(
            "Python 3.11 or newer was not found. Install Python 3.11 from "
            "https://www.python.org/downloads/windows/ and enable "
            "'Add python.exe to PATH', then run the launcher again."
        )

    override = _env_path("LRA_PYTHON")
    if override:
        if not override.is_file():
            raise BootstrapError(f"LRA_PYTHON does not point to a file: {override}")
        ok, detail = _dependencies_status(override)
        if not ok:
            raise BootstrapError(
                "The Python interpreter selected by LRA_PYTHON is missing "
                "required packages. Run setup.py --install with that interpreter "
                "or unset LRA_PYTHON.\n" + str(detail.get("missing", ""))
            )
        return RuntimePaths(override, "custom", None, data_dir())

    target_python: Path | None = None
    target_kind = ""
    target_venv: Path | None = None

    for python, kind in _candidate_targets():
        if kind == "bundled" and python.is_file():
            ok, _detail = _dependencies_status(python)
            if ok:
                return RuntimePaths(python, "bundled", None, data_dir())
            if not force:
                # A damaged bundled runtime falls through to a user venv.
                continue

    development_venv = backend_dir() / ".venv"
    development_python = venv_python(development_venv)
    if development_python.is_file():
        info = _probe_python(development_python)
        if info and _version_ok(info):
            target_python = development_python
            target_kind = "development"
            target_venv = development_venv

    if target_python is None:
        target_python = _create_venv(base_python, user_venv_dir())
        target_kind = "user"
        target_venv = user_venv_dir()

    info = _probe_python(target_python)
    if not info or not _version_ok(info):
        raise BootstrapError(
            "The local Python environment is unusable. Delete "
            f"{user_venv_dir()} and run the launcher again."
        )

    ok, detail = _dependencies_status(target_python)
    digest = requirements_digest()
    marker = _read_marker(target_venv) if target_venv else {}
    marker_current = bool(digest) and marker.get("requirements_sha256") == digest
    # A marker is only actionable when one exists. A fresh source checkout may
    # already have a working venv without our marker; trust the import check
    # instead of reinstalling everything on the very first launch.
    requirements_changed = bool(marker) and not marker_current

    if force or not ok or requirements_changed:
        _install_requirements(target_python, quiet=quiet)
        ok, detail = _dependencies_status(target_python)
        if not ok:
            missing = detail.get("missing") or detail.get("reason") or "unknown"
            raise BootstrapError(
                "Python dependencies are still incomplete after installation: "
                + str(missing)
            )
        if target_venv:
            _write_marker(target_venv, digest, target_python)
    elif target_venv:
        _write_marker(target_venv, digest, target_python)

    return RuntimePaths(target_python, target_kind, target_venv, data_dir())


def frontend_needs_build() -> bool:
    dist_index = frontend_dist() / "index.html"
    if not dist_index.is_file():
        return True
    source_dir = frontend_dir() / "src"
    if not source_dir.is_dir():
        return False
    try:
        dist_time = dist_index.stat().st_mtime
        for path in source_dir.rglob("*"):
            if path.is_file() and path.stat().st_mtime > dist_time:
                return True
        for name in ("index.html", "package.json", "vite.config.js"):
            path = frontend_dir() / name
            if path.is_file() and path.stat().st_mtime > dist_time:
                return True
    except OSError:
        return False
    return False


def _find_npm() -> str | None:
    for name in ("npm.cmd", "npm"):
        found = shutil.which(name)
        if found:
            return found
    return None


def _run_npm(npm: str, args: list[str]) -> None:
    if os.name == "nt" and npm.lower().endswith((".cmd", ".bat")):
        command = [
            os.environ.get("COMSPEC", "cmd.exe"),
            "/d",
            "/s",
            "/c",
            subprocess.list2cmdline([npm, *args]),
        ]
    else:
        command = [npm, *args]
    result = subprocess.run(
        command,
        cwd=str(frontend_dir()),
        capture_output=False,
        text=True,
    )
    if result.returncode != 0:
        raise BootstrapError(
            "The frontend build failed. Open a terminal in the frontend folder, "
            "run 'npm install' and 'npm run build', then launch again."
        )


def ensure_frontend(*, force: bool = False) -> None:
    if not force and not frontend_needs_build():
        return
    if not (frontend_dir() / "package.json").is_file():
        raise BootstrapError(
            "The frontend source is missing and no production build was found. "
            "Reinstall the application."
        )
    npm = _find_npm()
    if not npm:
        raise BootstrapError(
            "The frontend needs to be built, but Node.js/npm was not found. "
            "Install Node.js 20+ or reinstall a build that includes frontend/dist."
        )
    if not (frontend_dir() / "node_modules").is_dir():
        print("Installing frontend packages (first run only)...")
        _run_npm(npm, ["install", "--no-audit", "--no-fund"])
    print("Building the frontend...")
    _run_npm(npm, ["run", "build"])


def inspect_environment() -> dict:
    base = find_base_python()
    chosen = choose_runtime_python()
    target = chosen
    kind = "existing"
    if not target and base:
        target = _create_placeholder_target()
        kind = "missing"
    ok, detail = _dependencies_status(target) if target else (False, {})
    return {
        "app_root": str(APP_ROOT),
        "python_found": str(base) if base else None,
        "runtime_python": str(target) if target else None,
        "runtime_kind": kind,
        "dependencies_ok": ok,
        "dependencies": detail,
        "data_dir": str(data_dir()),
        "frontend_dist": str(frontend_dist()),
        "frontend_ready": (frontend_dist() / "index.html").is_file(),
        "frontend_needs_build": frontend_needs_build(),
        "ollama_installed": None,
    }


def _create_placeholder_target() -> Path:
    for python, _kind in _candidate_targets():
        if python.is_file():
            return python
    return venv_python(user_venv_dir())


def backend_environment(
    *, port: int | None = None, shutdown_token: str | None = None
) -> dict[str, str]:
    env = os.environ.copy()
    env["LRA_DATA_DIR"] = str(data_dir())
    env["PYTHONUTF8"] = "1"
    env["PYTHONUNBUFFERED"] = "1"
    env["PYTHONIOENCODING"] = "utf-8"
    if port is not None:
        env["LRA_PORT"] = str(port)
        env["LRA_HOST"] = "127.0.0.1"
    if shutdown_token:
        env["LRA_SHUTDOWN_TOKEN"] = shutdown_token
    existing_path = env.get("PYTHONPATH", "")
    env["PYTHONPATH"] = str(backend_dir()) + (
        os.pathsep + existing_path if existing_path else ""
    )
    return env
