"""Disconnect a loopback client during actual OCR, then verify capacity recovery."""

import argparse
import json
import socket
import time
from pathlib import Path

from check_worker_deadline import get
from dotenv import dotenv_values

ROOT = Path(__file__).resolve().parents[2]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--report", type=Path, required=True)
    args = parser.parse_args()
    key = dotenv_values(ROOT / "backend/.env")["OCR_API_KEY"]
    ready = get(key, "/api/ready")
    assert ready[0] == 200
    baseline = ready[1].get("terminated_cancellations", 0)
    path = ROOT / "backend/tests/fixtures/robustness/california-separated-name-labels-clean.png"
    raw = path.read_bytes()
    boundary = "cancel-loopback-probe"
    body = (
        f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="probe.png"\r\nContent-Type: image/png\r\n\r\n'.encode()
        + raw
        + f"\r\n--{boundary}--\r\n".encode()
    )
    headers = (
        f"POST /api/v1/ocr/driver-license/front HTTP/1.1\r\nHost: 127.0.0.1:8000\r\nX-API-Key: {key}\r\nContent-Type: multipart/form-data; boundary={boundary}\r\nContent-Length: {len(body)}\r\n\r\n"
    ).encode()
    probes = []
    with socket.create_connection(("127.0.0.1", 8000), timeout=3) as connection:
        connection.sendall(headers + body)
        # Let the completed upload claim admission before readiness probes; a
        # simultaneous ready call can otherwise win the single available slot.
        time.sleep(0.1)
        until = time.monotonic() + 2
        while time.monotonic() < until:
            status, result, elapsed = get(key, "/api/ready")
            probes.append({"status": status, "elapsed_ms": elapsed})
            if status == 429:
                break
            time.sleep(0.025)
        assert probes[-1]["status"] == 429, "Native request must actually be admitted before disconnect"
        connection.shutdown(socket.SHUT_RDWR)
    started = time.monotonic()
    recovery = []
    while time.monotonic() - started < 6:
        status, result, elapsed = get(key, "/api/ready")
        recovery.append(
            {
                "status": status,
                "elapsed_ms": elapsed,
                "terminated_cancellations": result.get("terminated_cancellations"),
                "worker_generation": result.get("worker_generation"),
            }
        )
        if status == 200:
            break
        time.sleep(0.05)
    passed = status == 200 and result.get("terminated_cancellations", 0) > baseline
    report = {
        "passed": passed,
        "route_mocks": False,
        "physical_camera": False,
        "request_admitted_before_disconnect": True,
        "capacity_recovered": status == 200,
        "native_child_stopped": result.get("terminated_cancellations", 0) > baseline,
        "elapsed_disconnect_to_ready_ms": round((time.monotonic() - started) * 1000, 2),
        "admission_probes": probes,
        "recovery": recovery,
    }
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps(report))
    if not passed:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
