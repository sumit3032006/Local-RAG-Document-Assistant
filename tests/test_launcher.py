"""Tests for launcher helpers that do not spawn a browser or server."""

from __future__ import annotations

import json
import socket

from launcher import process


def test_run_info_round_trip_and_atomic_write(tmp_path):
    payload = {
        "pid": 1234,
        "port": 8123,
        "url": "http://127.0.0.1:8123/",
        "shutdown_token": "secret",
    }

    path = process.write_run_info(tmp_path, payload)

    assert path.is_file()
    assert process.read_run_info(tmp_path) == payload
    assert not path.with_suffix(".tmp").exists()


def test_missing_or_invalid_run_info_is_ignored(tmp_path):
    assert process.read_run_info(tmp_path) is None
    path = process.run_info_path(tmp_path)
    path.parent.mkdir(parents=True)
    path.write_text("{not json", "utf-8")
    assert process.read_run_info(tmp_path) is None
    path.write_text(json.dumps({"port": 8123}), "utf-8")
    assert process.read_run_info(tmp_path) is None


def test_remove_run_info_respects_expected_pid(tmp_path):
    process.write_run_info(tmp_path, {"pid": 111, "port": 8123})
    process.remove_run_info(tmp_path, expected_pid=999)
    assert process.read_run_info(tmp_path) is not None

    process.remove_run_info(tmp_path, expected_pid=111)
    assert process.read_run_info(tmp_path) is None


def test_busy_port_is_not_reported_free():
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as listener:
        listener.bind(("127.0.0.1", 0))
        listener.listen(1)
        port = listener.getsockname()[1]
        assert process.port_is_free(port) is False
        alternative = process.choose_port(port + 1, attempts=50)
        assert alternative > port


def test_tail_file_returns_only_the_requested_lines(tmp_path):
    path = tmp_path / "backend.log"
    path.write_text("\n".join(f"line {index}" for index in range(1, 8)), "utf-8")

    tail = process.tail_file(path, lines=3)

    assert tail == "line 5\nline 6\nline 7"
    assert process.tail_file(tmp_path / "missing.log") == ""
