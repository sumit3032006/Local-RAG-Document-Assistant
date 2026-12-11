"""Manual setup / diagnostics for the Local RAG Document Assistant.

Normal users do not need this file: ``launch.bat`` performs the same checks
automatically.  It is useful for repairs, CI and first-time developer setup:

    py -3.11 setup.py --check
    py -3.11 setup.py --install
    py -3.11 setup.py --frontend
    py -3.11 setup.py --models
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except (OSError, ValueError):
        pass

APP_ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(APP_ROOT))
# Diagnostics must not leave __pycache__ folders in an installed program dir.
sys.dont_write_bytecode = True

from launcher import bootstrap  # noqa: E402


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="setup.py",
        description="Prepare Python dependencies and the production frontend.",
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="Report the environment without changing anything.",
    )
    parser.add_argument(
        "--install",
        action="store_true",
        help="Force reinstalling backend Python dependencies.",
    )
    parser.add_argument(
        "--frontend",
        action="store_true",
        help="Force rebuilding the frontend (requires Node.js).",
    )
    parser.add_argument(
        "--models",
        action="store_true",
        help="Show local Ollama/model availability and exit.",
    )
    parser.add_argument("--data-dir", default=None, help="Persistent data directory.")
    parser.add_argument("--json", action="store_true", help="Machine-readable output.")
    return parser.parse_args(argv)


def _prepare_env(args: argparse.Namespace) -> None:
    if args.data_dir:
        os.environ["LRA_DATA_DIR"] = str(Path(args.data_dir).expanduser().resolve())
    else:
        # Match the launcher/installed layout instead of creating a stray
        # ./data folder next to a source checkout.
        os.environ.setdefault("LRA_DATA_DIR", str(bootstrap.data_dir()))


def _backend_paths() -> None:
    backend = str(bootstrap.backend_dir())
    if backend not in sys.path:
        sys.path.insert(0, backend)


def _ollama_status() -> dict:
    _backend_paths()
    try:
        from app.config import get_config
        from app.services.model_manager import ModelManager

        config = get_config()
        manager = ModelManager()
    except Exception as exc:
        return {"available": False, "error": str(exc)}
    try:
        installed = [item.name for item in manager.list_models()]
    except Exception:
        installed = []
    return {
        "available": True,
        "installed": manager.is_installed(),
        "running": manager.is_server_running(),
        "models": installed,
        "generation": {
            "name": config.generation_model,
            "installed": manager.has_model(config.generation_model),
        },
        "embedding": {
            "name": config.embedding_model,
            "installed": manager.has_model(config.embedding_model),
        },
    }


def _check(args: argparse.Namespace) -> int:
    report = bootstrap.inspect_environment()
    report["ollama"] = _ollama_status()
    if args.json:
        print(json.dumps(report, indent=2))
    else:
        print("Local RAG Document Assistant - environment check")
        print(f"  App root:        {report['app_root']}")
        print(f"  Data directory:  {report['data_dir']}")
        print(f"  Base Python:     {report['python_found'] or 'NOT FOUND'}")
        print(f"  Runtime Python:  {report['runtime_python'] or 'not created yet'}")
        deps = "ready" if report["dependencies_ok"] else "missing/incomplete"
        print(f"  Python packages: {deps}")
        if not report["dependencies_ok"]:
            missing = report["dependencies"].get("missing") or []
            reason = report["dependencies"].get("reason")
            if missing:
                print("    Missing: " + ", ".join(missing))
            elif reason:
                print("    " + str(reason).splitlines()[0])
        print(f"  Frontend build:  {'ready' if report['frontend_ready'] else 'missing'}")
        if report["frontend_needs_build"]:
            print("    Sources are newer than dist; launch will rebuild it.")
        ollama = report["ollama"]
        if ollama.get("available"):
            print(f"  Ollama:          {'running' if ollama['running'] else 'stopped'}")
            installed = ollama["models"] or []
            print("  Local models:    " + (", ".join(installed) if installed else "none"))
        else:
            print(f"  Ollama:          check failed ({ollama.get('error', 'unknown')})")

    problems = []
    if not report["python_found"]:
        problems.append("Python 3.11+ not found")
    if not report["dependencies_ok"]:
        problems.append("Python dependencies are not installed")
    if not report["frontend_ready"] and not report["frontend_needs_build"]:
        problems.append("Frontend build is missing")
    if problems:
        if not args.json:
            print("\nRun: py -3.11 setup.py --install")
        return 1
    if not args.json:
        print("\nEnvironment is ready. Start with launch.bat.")
    return 0


def _models(args: argparse.Namespace) -> int:
    runtime = bootstrap.choose_runtime_python()
    if runtime is None:
        print("Python dependencies are not ready. Run: py -3.11 setup.py --install")
        return 1
    status = _ollama_status()
    if args.json:
        print(json.dumps(status, indent=2))
        return 0 if status.get("available") else 1
    if not status.get("available"):
        print("Ollama status could not be checked: " + status.get("error", "unknown"))
        return 1
    print(f"Ollama installed: {status['installed']}")
    print(f"Ollama running:   {status['running']}")
    print("Installed models: " + (", ".join(status["models"]) or "none"))
    print(
        "Required: "
        f"{status['generation']['name']} "
        f"({'yes' if status['generation']['installed'] else 'no'}), "
        f"{status['embedding']['name']} "
        f"({'yes' if status['embedding']['installed'] else 'no'})"
    )
    if not status["generation"]["installed"] or not status["embedding"]["installed"]:
        print("\nOpen the application setup screen or run: python -m model_manager pull")
    return 0


def _same_python(left: str | Path, right: str | Path) -> bool:
    return os.path.normcase(os.path.realpath(str(left))) == os.path.normcase(
        os.path.realpath(str(right))
    )


def _reexec_in_runtime() -> None:
    runtime = bootstrap.choose_runtime_python()
    if runtime and not _same_python(runtime, sys.executable):
        print(f"Using the application Python environment: {runtime}")
        sys.stdout.flush()
        sys.stderr.flush()
        result = subprocess.run(
            [str(runtime), str(APP_ROOT / "setup.py"), *sys.argv[1:]],
            cwd=str(APP_ROOT),
        )
        raise SystemExit(result.returncode)


def _run(args: argparse.Namespace) -> int:
    _prepare_env(args)
    _reexec_in_runtime()
    if args.check:
        return _check(args)
    if args.models:
        return _models(args)

    print("Preparing the Local RAG Document Assistant...")
    try:
        paths = bootstrap.ensure_environment(force=args.install)
    except bootstrap.BootstrapError as exc:
        print("\nPython setup failed:\n" + str(exc))
        return 1
    print(f"Python environment ready: {paths.python} ({paths.kind})")
    print(f"Persistent data: {paths.data_dir}")

    try:
        bootstrap.ensure_frontend(force=args.frontend)
    except bootstrap.BootstrapError as exc:
        print("\nFrontend setup failed:\n" + str(exc))
        return 1

    if (bootstrap.frontend_dist() / "index.html").is_file():
        print("Frontend build ready.")
    print("\nSetup complete. Start the assistant with launch.bat.")
    return 0


def main(argv: list[str] | None = None) -> int:
    return _run(_parse_args(argv))


if __name__ == "__main__":
    raise SystemExit(main())
