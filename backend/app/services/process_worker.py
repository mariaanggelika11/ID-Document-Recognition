"""Persistent local OCR processes with a killable native-inference boundary.

Only the service process sees a document. Queue length is zero: occupied workers
reject admission. Timed-out/cancelled workers are reaped before reuse, and the
next request lazily starts a fresh cached-model process.
"""

import multiprocessing
import threading
import time
import uuid
from dataclasses import replace

from app.core.errors import ServiceError


def _child_loop(connection, settings):
    from app.ocr.engine import PaddleEngine
    from app.services.recognition import RecognitionService

    engine = PaddleEngine(settings)
    service = RecognitionService(settings, engine)
    try:
        connection.send({"booted": True})
        while True:
            command = connection.recv()
            try:
                if command["kind"] == "ready":
                    result = engine.ready()
                else:
                    result = service.recognize(
                        command["payload"],
                        command["content_type"],
                        command["request_id"],
                        command["diagnostics"],
                        command["deadline"],
                        command["admitted"],
                    ).model_dump()
                    result["processing"]["worker_model_load_count"] = engine.load_count
                connection.send({"ok": True, "result": result})
            except ServiceError as error:
                connection.send(
                    {"ok": False, "code": error.code, "message": error.message, "status": error.status_code}
                )
            except Exception:
                connection.send(
                    {
                        "ok": False,
                        "code": "OCR_INFERENCE_FAILED",
                        "message": "The local OCR worker could not process this image.",
                        "status": 503,
                    }
                )
            finally:
                # Keep model objects warm, release the previous document while
                # the persistent worker waits for another request.
                command = result = None
    except (EOFError, BrokenPipeError, OSError):
        pass
    finally:
        connection.close()


class _Worker:
    def __init__(self, context, settings, target):
        self.context, self.settings, self.target = context, settings, target
        self.process = self.connection = None
        self.busy = self.quarantined = False
        self.request_id = None
        self.cancelled = threading.Event()
        self.generation = 0

    def start(self):
        if self.process is not None and self.process.is_alive():
            return False
        self.stop()
        parent, child = self.context.Pipe()
        process = self.context.Process(target=self.target, args=(child, self.settings), daemon=True)
        try:
            process.start()
        except Exception:
            parent.close()
            child.close()
            raise
        child.close()
        self.process, self.connection = process, parent
        self.generation += 1
        return True

    def stop(self):
        process = self.process
        if process is not None:
            if process.is_alive():
                process.terminate()
                process.join(0.08)
                if process.is_alive():
                    process.kill()
                    process.join(0.08)
            else:
                process.join(0)
            if process.is_alive():
                # Never admit more work while an un-reaped native process exists.
                self.quarantined = True
                return False
            process.close()
        if self.connection is not None:
            self.connection.close()
        self.process = self.connection = None
        self.quarantined = False
        return True


class ProcessWorkerPool:
    name = "paddleocr"

    def __init__(self, settings, *, target=_child_loop):
        self.settings = settings
        self._lock = threading.Lock()
        self._closed = False
        self._workers = [
            _Worker(multiprocessing.get_context("spawn"), replace(settings, api_key=""), target)
            for _ in range(settings.inference_concurrency)
        ]
        self.terminated_timeouts = 0
        self.terminated_cancellations = 0

    def _claim(self, request_id, cancel_event=None):
        with self._lock:
            if self._closed:
                raise ServiceError("OCR_ENGINE_UNAVAILABLE", "The OCR service is shutting down.", 503)
            for worker in self._workers:
                if worker.quarantined and not worker.busy:
                    worker.stop()
                if not worker.busy and not worker.quarantined:
                    worker.busy, worker.request_id = True, request_id
                    worker.cancelled = cancel_event if cancel_event is not None else threading.Event()
                    return worker
        raise ServiceError("OCR_BUSY", "The OCR worker is busy. Try again shortly.", 429)

    def cancel(self, request_id):
        with self._lock:
            for worker in self._workers:
                if worker.busy and worker.request_id == request_id:
                    worker.cancelled.set()

    def _wait(self, worker, abort):
        while True:
            abort()
            if worker.connection.poll(0.025):
                return worker.connection.recv()

    def _run(self, command, deadline, cancel_event=None):
        # Reserve a little response time for kill/reap, signing and serialization.
        reserve = min(0.2, self.settings.processing_budget_seconds * 0.1)
        work_deadline = deadline - reserve
        if time.monotonic() >= work_deadline:
            raise ServiceError("OCR_TIMEOUT", "The processing time budget was reached.", 504)
        worker = self._claim(command["request_id"], cancel_event)
        finished = threading.Event()
        reason, reason_lock = [], threading.Lock()
        watchdog = None

        def abort():
            code = (
                "OCR_CANCELLED"
                if worker.cancelled.is_set()
                else "OCR_TIMEOUT"
                if time.monotonic() >= work_deadline
                else None
            )
            if code:
                with reason_lock:
                    if not reason:
                        reason.append(code)
                        # Kill only here. The request owner closes/reaps handles,
                        # after synchronous framed IPC has unblocked. This also
                        # bounds a stalled send or a partially received message.
                        try:
                            worker.process.kill()
                        except (OSError, ValueError, AttributeError):
                            pass
            if reason:
                status = 499 if reason[0] == "OCR_CANCELLED" else 504
                raise ServiceError(reason[0], "The OCR worker was stopped before this request completed.", status)

        def watch():
            while not finished.wait(0.025):
                try:
                    abort()
                except ServiceError:
                    return

        try:
            if worker.cancelled.is_set():
                raise ServiceError("OCR_CANCELLED", "The OCR request was cancelled.", 499)
            newly_started = worker.start()
            watchdog = threading.Thread(target=watch, name="ocr-deadline", daemon=True)
            watchdog.start()
            if newly_started:
                if self._wait(worker, abort) != {"booted": True}:
                    worker.stop()
                    raise ServiceError("OCR_WORKER_STOPPED", "The OCR worker could not start.", 503)
            command["deadline"] = work_deadline
            worker.connection.send(command)
            reply = self._wait(worker, abort)
            abort()
            if not reply.get("ok"):
                raise ServiceError(reply["code"], reply["message"], reply["status"])
            result = reply["result"]
            if command["kind"] == "recognize":
                result["processing"].update(execution_mode="isolated_process", worker_generation=worker.generation)
            else:
                result.update(
                    execution_mode="isolated_process",
                    worker_generation=worker.generation,
                    terminated_timeouts=self.terminated_timeouts,
                    terminated_cancellations=self.terminated_cancellations,
                )
            return result
        except ServiceError:
            raise
        except (EOFError, OSError, BrokenPipeError):
            abort()
            worker.stop()
            raise ServiceError("OCR_WORKER_STOPPED", "The local OCR worker stopped. Retry the document.", 503) from None
        except Exception:
            abort()
            worker.stop()
            raise ServiceError("OCR_ENGINE_UNAVAILABLE", "The local OCR worker could not start.", 503) from None
        finally:
            finished.set()
            if watchdog:
                watchdog.join(0.1)
            if reason:
                worker.stop()
                if reason[0] == "OCR_TIMEOUT":
                    self.terminated_timeouts += 1
                else:
                    self.terminated_cancellations += 1
            with self._lock:
                if self._closed:
                    worker.stop()
                worker.busy, worker.request_id = False, None

    def recognize(
        self,
        payload,
        content_type,
        request_id,
        include_diagnostics=False,
        deadline=None,
        admitted=None,
        cancel_event=None,
    ):
        from app.schemas.models import OCRResult

        admitted = admitted if admitted is not None else time.monotonic()
        deadline = min(
            deadline if deadline is not None else float("inf"), admitted + self.settings.processing_budget_seconds
        )
        result = self._run(
            {
                "kind": "recognize",
                "payload": payload,
                "content_type": content_type,
                "request_id": request_id,
                "diagnostics": include_diagnostics,
                "admitted": admitted,
            },
            deadline,
            cancel_event,
        )
        return OCRResult.model_validate(result)

    def ready(self):
        return self._run(
            {"kind": "ready", "request_id": str(uuid.uuid4())},
            time.monotonic() + self.settings.processing_budget_seconds,
        )

    def close(self):
        with self._lock:
            self._closed = True
            for worker in self._workers:
                if worker.busy:
                    worker.cancelled.set()
                else:
                    worker.stop()
