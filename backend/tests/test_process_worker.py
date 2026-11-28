"""Actual OS process lifecycle tests; fake child work is never an OCR benchmark."""

import os
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from pathlib import Path

import pytest
from app.core.errors import ServiceError
from app.services.process_worker import ProcessWorkerPool


def child_fixture(connection, settings):
    connection.send({"booted": True})
    try:
        while True:
            command = connection.recv()
            if command.get("crash"):
                os._exit(7)
            if command.get("started"):
                Path(command["started"]).write_text("started")
            time.sleep(command.get("delay", 0))
            if command.get("late_marker"):
                Path(command["late_marker"]).write_text("late work survived")
            connection.send({"ok": True, "result": {"ready": True, "key_absent": not settings.api_key}})
    except (EOFError, OSError):
        pass
    finally:
        connection.close()


def call(pool, **kwargs):
    return pool._run({"kind": "ready", "request_id": "lifecycle-test", **kwargs}, time.monotonic() + 2)


def wait_for_file(path):
    deadline = time.monotonic() + 3
    while not path.exists() and time.monotonic() < deadline:
        time.sleep(0.01)
    assert path.exists(), "Child must actually begin work before cancellation"


@pytest.fixture
def pool(settings):
    instance = ProcessWorkerPool(replace(settings, inference_timeout=2), target=child_fixture)
    yield instance
    instance.close()


def test_persistent_process_reuses_worker_without_service_secret(pool):
    first, second = call(pool), call(pool)
    assert first["key_absent"] is True
    assert first["worker_generation"] == second["worker_generation"] == 1
    assert first["execution_mode"] == "isolated_process"
    process = pool._workers[0].process
    pool.close()
    assert pool._workers[0].process is None
    with pytest.raises(ValueError):
        process.is_alive()  # closed/reaped process handle


def test_timeout_kills_native_equivalent_work_before_reuse(pool, tmp_path):
    assert call(pool)["worker_generation"] == 1
    late = tmp_path / "late"
    started = time.monotonic()
    with pytest.raises(ServiceError) as error:
        pool._run({"kind": "ready", "request_id": "deadline", "delay": 5, "late_marker": str(late)}, started + 0.7)
    assert error.value.code == "OCR_TIMEOUT"
    assert time.monotonic() - started < 1.1
    assert pool._workers[0].process is None
    assert not late.exists()
    assert call(pool)["worker_generation"] == 2
    assert pool.terminated_timeouts == 1


def test_cancel_busy_and_shutdown_have_no_orphan(pool, tmp_path):
    call(pool)
    marker = tmp_path / "started"
    late = tmp_path / "late"
    with ThreadPoolExecutor(max_workers=1) as executor:
        future = executor.submit(call, pool, delay=5, started=str(marker), late_marker=str(late))
        wait_for_file(marker)
        with pytest.raises(ServiceError) as busy:
            call(pool)
        assert busy.value.code == "OCR_BUSY"
        pool.cancel("lifecycle-test")
        with pytest.raises(ServiceError) as cancelled:
            future.result(timeout=1)
        assert cancelled.value.code == "OCR_CANCELLED"
        assert pool._workers[0].process is None
        assert not late.exists()
        marker.unlink()
        future = executor.submit(call, pool, delay=5, started=str(marker))
        wait_for_file(marker)
        pool.close()
        with pytest.raises(ServiceError) as cancelled:
            future.result(timeout=1)
        assert cancelled.value.code == "OCR_CANCELLED"
        assert pool._workers[0].process is None
    with pytest.raises(ServiceError) as closed:
        call(pool)
    assert closed.value.status_code == 503


def test_crashed_process_is_reaped_and_next_request_recovers(pool):
    call(pool)
    with pytest.raises(ServiceError) as error:
        call(pool, crash=True)
    assert error.value.code == "OCR_WORKER_STOPPED"
    assert pool._workers[0].process is None
    assert call(pool)["worker_generation"] == 2


def test_cancel_before_executor_claim_never_starts_work(pool):
    cancelled = threading.Event()
    cancelled.set()
    with pytest.raises(ServiceError) as error:
        pool._run({"kind": "ready", "request_id": "pre-cancelled"}, time.monotonic() + 2, cancelled)
    assert error.value.code == "OCR_CANCELLED"
    assert pool._workers[0].process is None
    assert call(pool)["worker_generation"] == 1
