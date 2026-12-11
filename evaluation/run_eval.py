"""End-to-end evaluation for the Local RAG Document Assistant.

The script talks to a running backend over HTTP. It uploads a small synthetic
corpus (including a two-page PDF), asks grounded questions through the real
Ollama pipeline, and checks three things independently:

1. the answer contains the expected facts;
2. the backend returned citations from the expected document (and PDF page);
3. out-of-scope questions get the exact no-context answer.

Run it against an isolated server/data directory, for example:

    backend\\.venv\\Scripts\\python.exe evaluation\\run_eval.py ^
        --base-url http://127.0.0.1:8050 --complete-setup

Use ``--cleanup`` to delete the evaluation documents and conversations created
by the run. Existing documents with identical content are reused, never
deleted.
"""

from __future__ import annotations

import argparse
import json
import mimetypes
import sys
import time
import urllib.error
import urllib.request
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

EVAL_ROOT = Path(__file__).resolve().parent
DEFAULT_DATASET = EVAL_ROOT / "dataset.json"
DEFAULT_DOCUMENTS = EVAL_ROOT / "documents"
DEFAULT_REPORT = EVAL_ROOT / "results" / "latest.json"
NO_CONTEXT_ANSWER = "I could not find this information in your uploaded documents."


class ApiError(RuntimeError):
    def __init__(self, status: int, detail: Any) -> None:
        self.status = status
        self.detail = detail
        super().__init__(f"HTTP {status}: {detail}")


def _normalize(value: str) -> str:
    text = value.casefold()
    for character in "\u2013\u2014":
        text = text.replace(character, "-")
    text = text.replace(",", "")
    return " ".join(text.split())


def _matches(haystack: str, needle: str) -> bool:
    return _normalize(needle) in haystack


class ApiClient:
    def __init__(self, base_url: str, timeout: float = 240.0) -> None:
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout

    def _request(
        self,
        method: str,
        path: str,
        *,
        data: bytes | None = None,
        headers: dict[str, str] | None = None,
        timeout: float | None = None,
    ) -> tuple[int, Any]:
        request = urllib.request.Request(
            self.base_url + path,
            data=data,
            method=method,
            headers={"Accept": "application/json", **(headers or {})},
        )
        try:
            with urllib.request.urlopen(
                request, timeout=timeout or self.timeout
            ) as response:
                body = response.read()
                payload = json.loads(body) if body else None
                return response.status, payload
        except urllib.error.HTTPError as exc:
            raw = exc.read().decode("utf-8", "replace")
            try:
                detail = json.loads(raw)
            except ValueError:
                detail = raw
            raise ApiError(exc.code, detail) from exc
        except urllib.error.URLError as exc:
            raise RuntimeError(f"Cannot reach {self.base_url}: {exc.reason}") from exc

    def get(self, path: str, timeout: float | None = None) -> Any:
        return self._request("GET", path, timeout=timeout)[1]

    def post(
        self,
        path: str,
        payload: dict[str, Any] | None = None,
        timeout: float | None = None,
    ) -> Any:
        data = json.dumps(payload or {}).encode("utf-8")
        return self._request(
            "POST",
            path,
            data=data,
            headers={"Content-Type": "application/json"},
            timeout=timeout,
        )[1]

    def delete(self, path: str) -> Any:
        return self._request("DELETE", path)[1]

    def upload(self, path: Path) -> tuple[dict[str, Any], bool]:
        boundary = "----LRAEval" + uuid.uuid4().hex
        content_type = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
        body = bytearray()
        body.extend(f"--{boundary}\r\n".encode())
        body.extend(
            (
                f'Content-Disposition: form-data; name="file"; '
                f'filename="{path.name}"\r\n'
            ).encode()
        )
        body.extend(f"Content-Type: {content_type}\r\n\r\n".encode())
        body.extend(path.read_bytes())
        body.extend(f"\r\n--{boundary}--\r\n".encode())
        try:
            _, payload = self._request(
                "POST",
                "/api/documents/upload",
                data=bytes(body),
                headers={
                    "Content-Type": f"multipart/form-data; boundary={boundary}"
                },
                timeout=max(self.timeout, 120.0),
            )
            return payload["document"], True
        except ApiError as exc:
            # 409 is a normal duplicate; the API includes the existing document.
            if exc.status == 409 and isinstance(exc.detail, dict):
                detail = exc.detail.get("detail", exc.detail)
                if isinstance(detail, dict) and "document" in detail:
                    return detail["document"], False
            raise


def wait_for_documents(
    client: ApiClient, document_ids: list[str], timeout: float
) -> list[dict[str, Any]]:
    deadline = time.monotonic() + timeout
    pending = set(document_ids)
    latest: dict[str, dict[str, Any]] = {}
    while pending and time.monotonic() < deadline:
        for document_id in list(pending):
            document = client.get(f"/api/documents/{document_id}", timeout=30)
            latest[document_id] = document
            status = document.get("status")
            if status == "ready":
                pending.discard(document_id)
            elif status == "failed":
                raise RuntimeError(
                    f"Indexing failed for {document.get('filename')}: "
                    f"{document.get('error') or 'unknown error'}"
                )
        if pending:
            time.sleep(2.0)
    if pending:
        names = ", ".join(latest.get(item, {}).get("filename", item) for item in pending)
        raise RuntimeError(f"Timed out waiting for indexing: {names}")
    return [latest[item] for item in document_ids]


def wait_for_health(client: ApiClient, timeout: float) -> dict[str, Any]:
    deadline = time.monotonic() + timeout
    last_error: Exception | None = None
    while time.monotonic() < deadline:
        try:
            health = client.get("/api/health", timeout=15)
            if health.get("status") in {"ok", "degraded"}:
                return health
        except Exception as exc:  # noqa: BLE001 - retry until the deadline
            last_error = exc
        time.sleep(1.5)
    raise RuntimeError(
        f"The backend did not become healthy within {timeout:.0f}s: {last_error}"
    )


def ensure_setup(client: ApiClient, *, complete: bool) -> dict[str, Any]:
    status = client.get("/api/setup/status", timeout=60)
    if status.get("setup_completed"):
        return status
    if not complete:
        raise RuntimeError(
            "First-run setup is not complete on this server. Open the app and "
            "finish setup, or rerun with --complete-setup (requires Ollama and "
            "the configured models to be installed)."
        )
    print("First-run setup is incomplete; completing it without downloading models...")
    try:
        client.post(
            "/api/setup/complete",
            {"verify_generation": False},
            timeout=300,
        )
    except ApiError as exc:
        raise RuntimeError(
            "Setup could not be completed. Install Ollama and the configured "
            f"models first. Server said: {exc.detail}"
        ) from exc
    return client.get("/api/setup/status", timeout=60)


def evaluate_case(
    client: ApiClient,
    case: dict[str, Any],
    document_ids: list[str],
) -> dict[str, Any]:
    started = time.perf_counter()
    error: str | None = None
    response: dict[str, Any] = {}
    try:
        response = client.post(
            "/api/chat/ask",
            {"question": case["question"], "document_ids": document_ids},
            timeout=client.timeout,
        )
    except Exception as exc:  # noqa: BLE001 - record and continue with other cases
        error = str(exc)

    latency_ms = int((time.perf_counter() - started) * 1000)
    answer = str(response.get("assistant_message", {}).get("content") or "")
    sources = response.get("assistant_message", {}).get("sources") or []
    source_names = [str(source.get("document_name") or "") for source in sources]
    conversation_id = response.get("conversation_id")
    model = response.get("model")

    checks: dict[str, bool] = {}
    notes: list[str] = []

    if error:
        checks["request"] = False
        notes.append(error)
    else:
        checks["request"] = True

    if case.get("no_context"):
        checks["exact_no_context"] = answer.strip() == NO_CONTEXT_ANSWER
        if not checks["exact_no_context"]:
            notes.append("expected the exact no-context sentence")
        checks["no_sources"] = not sources
        if sources:
            notes.append("unexpected citations: " + ", ".join(source_names))
    else:
        normalized_answer = _normalize(answer)
        normalized_question = _normalize(case["question"])
        checks["answer_not_question"] = normalized_answer != normalized_question
        checks["non_empty"] = bool(answer.strip())
        checks["keywords_all"] = all(
            _matches(normalized_answer, keyword)
            for keyword in case.get("expect_all", [])
        )
        expected_any = case.get("expect_any", [])
        checks["keywords_any"] = (
            any(_matches(normalized_answer, keyword) for keyword in expected_any)
            if expected_any
            else True
        )
        checks["citations_present"] = bool(sources)
        checks["source_match"] = any(
            expected.casefold() in name.casefold()
            for expected in case.get("expected_sources", [])
            for name in source_names
        )
        expected_page = case.get("expected_page")
        if expected_page is None:
            checks["page_match"] = True
        else:
            matching_sources = [
                source
                for source in sources
                if any(
                    expected.casefold()
                    in str(source.get("document_name") or "").casefold()
                    for expected in case.get("expected_sources", [])
                )
            ]
            checks["page_match"] = any(
                source.get("page_number") == expected_page
                for source in matching_sources
            )
            if not checks["page_match"]:
                notes.append(f"expected page {expected_page}")
        if not checks["keywords_all"]:
            notes.append(
                "missing: "
                + ", ".join(
                    keyword
                    for keyword in case.get("expect_all", [])
                    if not _matches(normalized_answer, keyword)
                )
            )
        if not checks["keywords_any"]:
            notes.append("missing any of: " + ", ".join(expected_any))
        if not checks["source_match"]:
            notes.append(
                "expected source: "
                + ", ".join(case.get("expected_sources", []))
                + "; got: "
                + (", ".join(source_names) or "none")
            )

    return {
        "id": case["id"],
        "question": case["question"],
        "answer": answer,
        "sources": [
            {
                "document_name": source.get("document_name"),
                "page_number": source.get("page_number"),
                "similarity": source.get("similarity"),
                "excerpt": source.get("excerpt"),
            }
            for source in sources
        ],
        "checks": checks,
        "passed": bool(checks) and all(checks.values()),
        "latency_ms": latency_ms,
        "conversation_id": conversation_id,
        "model": model,
        "error": error,
        "notes": notes,
    }


def _print_report(
    results: list[dict[str, Any]], document_names: list[str], model: str | None
) -> None:
    print()
    print("Evaluation corpus: " + ", ".join(document_names))
    if model:
        print(f"Model: {model}")
    print()
    print(f"{'CASE':28} {'RESULT':8} {'TIME':>8}  NOTES")
    print("-" * 86)
    for result in results:
        note = "; ".join(result["notes"])
        print(
            f"{result['id'][:28]:28} "
            f"{'PASS' if result['passed'] else 'FAIL':8} "
            f"{result['latency_ms'] / 1000:7.1f}s  {note[:120]}"
        )
    passed = sum(1 for result in results if result["passed"])
    total = len(results)
    print("-" * 86)
    print(f"{passed}/{total} cases passed ({passed / total * 100:.0f}%)")


def _write_report(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False), "utf-8")


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Run the real end-to-end evaluation against a running backend."
    )
    parser.add_argument(
        "--base-url",
        default="http://127.0.0.1:8000",
        help="Running backend URL (default: http://127.0.0.1:8000).",
    )
    parser.add_argument("--dataset", type=Path, default=DEFAULT_DATASET)
    parser.add_argument("--documents", type=Path, default=DEFAULT_DOCUMENTS)
    parser.add_argument("--report", type=Path, default=DEFAULT_REPORT)
    parser.add_argument(
        "--timeout",
        type=float,
        default=240.0,
        help="Per-question HTTP timeout in seconds (default: 240).",
    )
    parser.add_argument(
        "--index-timeout",
        type=float,
        default=180.0,
        help="Time allowed for indexing each upload (default: 180).",
    )
    parser.add_argument(
        "--complete-setup",
        action="store_true",
        help="Complete first-run setup if needed (never downloads models).",
    )
    parser.add_argument(
        "--cleanup",
        action="store_true",
        help="Delete evaluation documents and conversations created by this run.",
    )
    parser.add_argument(
        "--min-pass-rate",
        type=float,
        default=0.75,
        help="Exit non-zero below this pass rate (default: 0.75).",
    )
    parser.add_argument(
        "--health-timeout",
        type=float,
        default=30.0,
        help="Seconds to wait for the backend health endpoint (default: 30).",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    dataset = json.loads(args.dataset.read_text("utf-8"))
    cases = dataset["cases"]
    document_paths = sorted(
        path for path in args.documents.iterdir() if path.suffix.lower() in {".pdf", ".docx", ".txt", ".md"}
    )
    if not document_paths:
        print(f"No evaluation documents found in {args.documents}.", file=sys.stderr)
        return 2

    client = ApiClient(args.base_url, timeout=args.timeout)
    started_at = datetime.now(timezone.utc).isoformat()
    created_document_ids: list[str] = []
    created_conversation_ids: list[str] = []
    document_ids: list[str] = []
    document_records: list[dict[str, Any]] = []

    try:
        print(f"Checking {args.base_url} ...")
        health = wait_for_health(client, args.health_timeout)
        print(f"Backend health: {health.get('status')}")
        setup = ensure_setup(client, complete=args.complete_setup)
        if setup.get("setup_skipped"):
            print("Warning: setup was skipped; model checks may fail.")

        print("Uploading evaluation documents...")
        for path in document_paths:
            document, created = client.upload(path)
            document_ids.append(document["id"])
            document_records.append(
                {"filename": document["filename"], "id": document["id"], "created": created}
            )
            if created:
                created_document_ids.append(document["id"])
            state = "uploaded" if created else "already present"
            print(f"  {document['filename']}: {state} ({document['id']})")
        documents = wait_for_documents(client, document_ids, args.index_timeout)
        print("Indexing complete: " + ", ".join(item["filename"] for item in documents))

        results: list[dict[str, Any]] = []
        for case in cases:
            print(f"Asking: {case['question']}")
            result = evaluate_case(client, case, document_ids)
            results.append(result)
            if result.get("conversation_id"):
                created_conversation_ids.append(result["conversation_id"])
            if result["passed"]:
                print("  PASS")
            else:
                print("  FAIL: " + ("; ".join(result["notes"]) or "check failed"))

        models = sorted({result["model"] for result in results if result.get("model")})
        _print_report(
            results,
            [item["filename"] for item in documents],
            ", ".join(models) if models else None,
        )

        passed = sum(1 for result in results if result["passed"])
        pass_rate = passed / len(results) if results else 0.0
        report = {
            "started_at": started_at,
            "finished_at": datetime.now(timezone.utc).isoformat(),
            "base_url": args.base_url,
            "dataset": str(args.dataset),
            "documents": document_records,
            "results": results,
            "summary": {
                "total": len(results),
                "passed": passed,
                "failed": len(results) - passed,
                "pass_rate": round(pass_rate, 4),
                "min_pass_rate": args.min_pass_rate,
            },
        }
        _write_report(args.report, report)
        print(f"Report: {args.report}")

        if not health.get("status") == "ok":
            print("Note: the backend health status is not 'ok'.")
        return 0 if pass_rate >= args.min_pass_rate else 1
    except (ApiError, RuntimeError) as exc:
        print(f"Evaluation failed: {exc}", file=sys.stderr)
        return 2
    finally:
        if args.cleanup:
            for document_id in created_document_ids:
                try:
                    client.delete(f"/api/documents/{document_id}")
                    print(f"Deleted evaluation document {document_id}")
                except Exception as exc:  # noqa: BLE001 - best-effort cleanup
                    print(f"Could not delete document {document_id}: {exc}")
            for conversation_id in created_conversation_ids:
                try:
                    client.delete(f"/api/chat/history/{conversation_id}")
                except Exception:
                    pass


if __name__ == "__main__":
    raise SystemExit(main())
