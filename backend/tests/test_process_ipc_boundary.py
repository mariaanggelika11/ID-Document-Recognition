"""Real OS pipe stalls are bounded; fake child work is not an OCR benchmark."""

import os
import struct
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from pathlib import Path

import pytest
from app.core.errors import ServiceError
from app.services.process_worker import ProcessWorkerPool


def ipc_fixture_child(connection, settings):
    connection.send({"booted": True})
    try:
        while True:
            command = connection.recv()
            if command.get("partial_reply"):
                # A readable pipe/header does not imply a complete pickle frame.
                os.write(connection.fileno(), struct.pack("!i", 65536) + b"\x80\x04")
                Path(command["started"]).write_text("partial frame written")
                time.sleep(10)
                Path(command["late_marker"]).write_text("late partial-frame work")
            else:
                connection.send({"ok": True, "result": {"ready": True}})
            if command.get("stop_reading"):
                Path(command["started"]).write_text("child stopped reading commands")
                time.sleep(10)
                Path(command["late_marker"]).write_text("late unread-command work")
    except (EOFError, OSError):
        pass
    finally:
        connection.close()


def wait_for_file(path):
    deadline = time.monotonic() + 2
    while not path.exists() and time.monotonic() < deadline:
        time.sleep(0.005)
    assert path.exists(), "The child must reach the actual IPC stall before cancellation"


@pytest.fixture
def ipc_pool(settings):
    pool = ProcessWorkerPool(replace(settings, inference_timeout=2), target=ipc_fixture_child)
    yield pool
    pool.close()


def prepare(pool, mode, tmp_path):
    started, late = tmp_path / "started", tmp_path / "late"
    # Warm once so the timeout comparison covers IPC, without process-start jitter.
    warm = {"kind": "ready", "request_id": "warm", "started": str(started), "late_marker": str(late)}
    if mode == "stalled_send":
        warm["stop_reading"] = True
    assert pool._run(warm, time.monotonic() + 2)["worker_generation"] == 1
    command = {"kind": "ready", "request_id": "ipc-stall", "started": str(started), "late_marker": str(late)}
    if mode == "stalled_send":
        wait_for_file(started)
        command["payload"] = b"x" * (2 * 1024 * 1024)  # Exceeds the native socket buffer.
    else:
        command["partial_reply"] = True
    return command, started, late


def assert_reaped_and_recovered(pool, late):
    assert pool._workers[0].process is None
    assert not pool._workers[0].busy and not pool._workers[0].quarantined
    assert not late.exists()
    recovered = pool._run({"kind": "ready", "request_id": "recovery"}, time.monotonic() + 2)
    assert recovered["ready"] and recovered["worker_generation"] == 2


@pytest.mark.parametrize("mode", ["stalled_send", "partial_reply"])
def test_native_pipe_stalls_are_killed_and_reaped_before_the_declared_deadline(ipc_pool, mode, tmp_path):
    command, started, late = prepare(ipc_pool, mode, tmp_path)
    began = time.monotonic()
    budget = 1.2
    with pytest.raises(ServiceError) as error:
        ipc_pool._run(command, began + budget)
    assert error.value.code == "OCR_TIMEOUT"
    assert time.monotonic() - began < budget
    assert started.exists()
    assert ipc_pool.terminated_timeouts == 1
    assert_reaped_and_recovered(ipc_pool, late)


@pytest.mark.parametrize("mode", ["stalled_send", "partial_reply"])
def test_cancelling_a_blocked_pipe_releases_capacity_without_waiting_for_deadline(ipc_pool, mode, tmp_path):
    command, started, late = prepare(ipc_pool, mode, tmp_path)
    cancelled = threading.Event()
    with ThreadPoolExecutor(max_workers=1) as executor:
        future = executor.submit(ipc_pool._run, command, time.monotonic() + 5, cancelled)
        wait_for_file(started)
        # In the stalled-send case the marker precedes this command; allow the
        # request thread to enter the synchronous write before testing its abort.
        time.sleep(0.05)
        assert not future.done()
        began = time.monotonic()
        cancelled.set()
        with pytest.raises(ServiceError) as error:
            future.result(timeout=0.7)
    assert error.value.code == "OCR_CANCELLED"
    assert time.monotonic() - began < 0.7
    assert ipc_pool.terminated_cancellations == 1
    assert_reaped_and_recovered(ipc_pool, late)
