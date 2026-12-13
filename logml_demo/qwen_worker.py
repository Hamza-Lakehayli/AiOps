"""An asynchronous Qwen worker that drains one finite Kafka replay in order."""

from collections import Counter, deque
from threading import Condition, Event, Lock, Thread
from time import monotonic

from logml.qwen_inputs import LogEvent, prepare_window
from logml.windows import HORIZON, WINDOW


def load_local_qwen(cancelled):
    from logml.qwen_agents import LocalQwen

    return LocalQwen(timeout=120, cancelled=cancelled)


class QwenWorker:
    def __init__(self, run_id, location, *, load=None, inference_slot=None):
        self.run_id = run_id
        self.location = location
        self._cancel_event = Event()
        self.load = load or (lambda: load_local_qwen(self._cancel_event.is_set))
        self._slot = Lock() if inference_slot is None else inference_slot
        self._events = deque()
        self._new_logs = 0
        self._condition = Condition()
        self._thread = None
        self._closed = False
        self._cancelled = False
        self._pending = deque()
        self._in_flight = False
        self._cursor = None
        self._runtime = None
        self._history = deque(maxlen=50)
        self._last_valid = None
        self._warning_times = []
        self._counts = Counter({name: 0 for name in (
            "scheduled", "completed", "expired", "failed", "cancelled",
            "lines_queued", "lines_analyzed", "lines_validated",
        )})

    def push(self, event):
        # Called only by the Kafka consumer, in validated envelope order.
        self._events.append(LogEvent(**event))
        self._new_logs += 1
        self._prune(event["ts"])

    def _prune(self, tick):
        while self._events and self._events[0].ts < tick - WINDOW:
            self._events.popleft()

    def tick(self, tick, *, schedule=True):
        self._prune(tick)
        # Kafka delivers a tick before logs with the same timestamp. Newly
        # consumed lines therefore belong to this first strictly later tick.
        new_logs, self._new_logs = self._new_logs, 0
        with self._condition:
            self._cursor = tick
            if self._closed or not schedule or not new_logs:
                return
        window = prepare_window(self.location, tick, self._events)
        with self._condition:
            if self._closed:
                return
            self._counts["scheduled"] += 1
            self._counts["lines_queued"] += new_logs
            self._pending.append((window, new_logs))
            if self._thread is None:
                self._thread = Thread(target=self._run, name=f"bgl-qwen-{self.run_id[:8]}", daemon=True)
                self._thread.start()
            self._condition.notify()

    def close(self, *, cancel, cursor=None):
        with self._condition:
            self._closed = True
            self._cancelled |= cancel
            if cancel:
                self._cancel_event.set()
            if cursor is not None:
                self._cursor = cursor
            if cancel:
                self._counts["cancelled"] += len(self._pending)
                self._pending.clear()
            self._condition.notify()

    def busy(self):
        with self._condition:
            return self._is_busy()

    def _is_busy(self):
        return not self._cancelled and (bool(self._pending) or self._in_flight)

    def snapshot(self):
        with self._condition:
            busy = self._is_busy()
            latest = self._history[-1] if self._history else None
            current = self._last_valid
            if current is not None and (self._closed or self._cursor >= current["tick"] + HORIZON):
                current = None
            status = latest["status"] if latest else "waiting"
            if busy:
                status = "running"
            elif self._cancelled:
                status = "stopped"
            elif current is None and status == "valid":
                status = "historical"
            return dict(status=status, busy=busy, counters=dict(self._counts), latest=latest,
                        current=current, last_valid=self._last_valid, history=list(self._history),
                        runtime=self._runtime, pending=len(self._pending), warning_times=list(self._warning_times))

    def _run(self):
        model = None
        while True:
            with self._condition:
                self._condition.wait_for(lambda: self._pending or self._closed)
                if not self._pending:
                    return
            # A cancelled run may still be finishing its current Ollama call.
            if not self._slot.acquire(timeout=0.2):
                continue
            try:
                with self._condition:
                    if self._cancelled:
                        return
                    window, new_logs = self._pending.popleft()
                    self._in_flight = True
                started = monotonic()
                try:
                    if model is None:
                        model = self.load()
                        with self._condition:
                            self._runtime = getattr(model, "info", None)
                    response = model(window)
                except Exception as exc:
                    response = dict(status="unavailable", error=type(exc).__name__,
                                    seconds=round(monotonic() - started, 4))
                self._publish(window.tick, new_logs, response)
            finally:
                self._slot.release()

    def _publish(self, tick, new_logs, response):
        with self._condition:
            self._in_flight = False
            if self._cancelled:
                self._counts["cancelled"] += 1
                return
            expired = self._cursor >= tick + HORIZON
            valid = response["status"] == "valid"
            self._counts["completed" if valid else "failed"] += 1
            self._counts["expired"] += int(expired)
            self._counts["lines_analyzed"] += new_logs
            self._counts["lines_validated"] += new_logs if valid else 0
            published = dict(response, run_id=self.run_id, location=self.location, tick=tick,
                             publication_cursor=self._cursor, late=expired, after_replay=self._closed,
                             lines=new_logs)
            self._history.append(published)
            # Keep late outputs for diagnostics but never present them as a live decision.
            if valid:
                self._last_valid = published
                if response["decision"] == "warn":
                    self._warning_times.append((tick, self._cursor))
