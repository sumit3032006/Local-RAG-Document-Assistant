"""Optional command-line model manager for the local Ollama runtime."""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

sys.dont_write_bytecode = True

from launcher import bootstrap

os.environ.setdefault("LRA_DATA_DIR", str(bootstrap.data_dir()))

if str(bootstrap.backend_dir()) not in sys.path:
    sys.path.insert(0, str(bootstrap.backend_dir()))


def _same_python(left: str | Path, right: str | Path) -> bool:
    return os.path.normcase(os.path.realpath(str(left))) == os.path.normcase(
        os.path.realpath(str(right))
    )


def _ensure_runtime() -> bool:
    runtime = bootstrap.choose_runtime_python()
    if runtime is None:
        print("Python dependencies are not installed. Run: py -3.11 setup.py --install")
        return False
    if not _same_python(runtime, sys.executable):
        print(f"Using the application Python environment: {runtime}")
        sys.stdout.flush()
        sys.stderr.flush()
        result = subprocess.run(
            [str(runtime), "-m", "model_manager", *sys.argv[1:]],
            cwd=str(bootstrap.APP_ROOT),
        )
        raise SystemExit(result.returncode)
    return True


def _allowed_models() -> tuple[dict, dict]:
    from app.config import get_config
    from app.schemas import RuntimeSettings

    config = get_config()
    settings = None
    if (Path(config.data_dir) / "app.db").is_file():
        try:
            from app.database.db import initialize_database
            from app.services.settings_service import SettingsService

            initialize_database()
            settings = SettingsService().get()
        except Exception:
            settings = None
    return settings or RuntimeSettings(), config


def _manager():
    from app.services.model_manager import ModelManager

    return ModelManager()


def _print_progress(model: str, event: dict, last: list[float]) -> None:
    status = str(event.get("status") or "working")
    completed = int(event.get("completed") or 0)
    total = int(event.get("total") or 0)
    percent = (completed / total * 100.0) if total else None
    if percent is not None:
        if last and percent - last[0] < 2.0 and status == "pulling manifest":
            return
        last[:] = [percent]
        print(f"\r  {model}: {percent:5.1f}%  {status[:60]}", end="", flush=True)
    else:
        print(f"\r  {model}: {status[:80]}", end="", flush=True)


def _status(args: argparse.Namespace) -> int:
    settings, config = _allowed_models()
    manager = _manager()
    installed = []
    running = manager.is_server_running()
    if running:
        try:
            installed = [item.name for item in manager.list_models()]
        except Exception:
            installed = []
    payload = {
        "ollama_installed": manager.is_installed(),
        "ollama_running": running,
        "configured": {
            "generation": settings.generation_model,
            "fallback": config.fallback_model,
            "embedding": settings.embedding_model,
        },
        "installed": installed,
    }
    if args.json:
        print(json.dumps(payload, indent=2))
        return 0
    print(f"Ollama installed: {payload['ollama_installed']}")
    print(f"Ollama running:   {payload['ollama_running']}")
    print(f"Installed models: {', '.join(installed) if installed else 'none'}")
    for label, name in (
        ("generation", settings.generation_model),
        ("fallback (optional)", config.fallback_model),
        ("embedding", settings.embedding_model),
    ):
        mark = "yes" if manager.has_model(name) else "no"
        print(f"  {label:20} {name:24} {mark}")
    return 0


def _start(args: argparse.Namespace) -> int:
    manager = _manager()
    if manager.is_server_running():
        print("Ollama is already running.")
        return 0
    print("Starting Ollama...")
    try:
        manager.start_server(wait_seconds=30.0)
    except Exception as exc:
        print(f"Could not start Ollama: {exc}")
        return 1
    print("Ollama is ready.")
    return 0


def _pull(args: argparse.Namespace) -> int:
    from app.services.model_manager import ModelPullError

    settings, config = _allowed_models()
    allowed = {
        settings.generation_model,
        config.fallback_model,
        settings.embedding_model,
    }
    requested = args.models or [settings.generation_model, settings.embedding_model]
    requested = list(dict.fromkeys(item.strip() for item in requested if item.strip()))
    invalid = [name for name in requested if name not in allowed]
    if invalid:
        print(
            "Only configured models may be downloaded. Allowed: "
            + ", ".join(sorted(allowed))
        )
        return 2

    manager = _manager()
    if not manager.is_server_running():
        try:
            manager.start_server(wait_seconds=30.0)
        except Exception as exc:
            print(f"Ollama is not available: {exc}")
            return 1

    for model in requested:
        if manager.has_model(model):
            print(f"{model} is already installed.")
            continue
        print(f"Downloading {model} (this can take several minutes)...")
        last = [0.0]
        try:
            for event in manager.pull_model(model):
                _print_progress(model, event, last)
            print()
        except ModelPullError as exc:
            print(f"\nDownload failed: {exc}")
            return 1
        if not manager.has_model(model):
            print(f"\n{model} did not appear in Ollama after the download.")
            return 1
        print(f"{model} installed.")
    return 0


def _verify(args: argparse.Namespace) -> int:
    settings, config = _allowed_models()
    model = args.model or settings.generation_model
    manager = _manager()
    try:
        result = manager.verify_generation(model)
    except Exception as exc:
        print(f"Verification failed: {exc}")
        return 1
    print(
        f"Verified {result.get('model', model)} generated text in "
        f"{result.get('latency_ms', '?')} ms."
    )
    return 0


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="python -m model_manager",
        description="Inspect and manage the local Ollama models.",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    status = subparsers.add_parser("status", help="Show model availability.")
    status.add_argument("--json", action="store_true")
    status.set_defaults(func=_status)

    start = subparsers.add_parser("start", help="Start the Ollama server.")
    start.set_defaults(func=_start)

    pull = subparsers.add_parser(
        "pull", help="Download configured models with progress (explicit action)."
    )
    pull.add_argument(
        "models",
        nargs="*",
        help="Model names; defaults to the configured generation and embedding model.",
    )
    pull.set_defaults(func=_pull)

    verify = subparsers.add_parser("verify", help="Run a tiny local generation test.")
    verify.add_argument("--model", default=None)
    verify.set_defaults(func=_verify)
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(argv)
    if not _ensure_runtime():
        return 1
    try:
        return int(args.func(args))
    except KeyboardInterrupt:
        print("\nCancelled.")
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
