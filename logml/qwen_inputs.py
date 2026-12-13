"""Shared, label-blind inputs and scheduling for local Qwen analysis."""

from collections import Counter
from dataclasses import dataclass

from .early_warning_data import RECENT_WINDOW
from .windows import LEVELS, STEP, WINDOW


@dataclass(frozen=True, slots=True)
class LogEvent:
    event_id: str
    ts: int
    location: str
    level: str
    component: str
    message: str


@dataclass(frozen=True, slots=True)
class PreparedWindow:
    location: str
    tick: int
    counts: tuple[tuple[int, ...], tuple[int, ...]]
    evidence: tuple[LogEvent, ...]

    @property
    def eligible(self):
        return bool(self.counts[1][0] or any(self.counts[0][1:]))

    def payload(self):
        names = ("total", *LEVELS)
        logs = []
        for i, event in enumerate(self.evidence, 1):
            component, message = event.component, event.message
            for identifier, replacement in ((self.location, "<LOC>"), (event.event_id, "<ID>")):
                if identifier:
                    component = component.replace(identifier, replacement)
                    message = message.replace(identifier, replacement)
            logs.append({"id": f"L{i:02d}", "age_seconds": self.tick - event.ts, "level": event.level,
                         "component": component[:80], "message": message[:160]})
        return {
            "counts_30m": dict(zip(names, self.counts[0], strict=True)),
            "counts_5m": dict(zip(names, self.counts[1], strict=True)),
            "logs": logs,
        }


def read_window(location, tick, events):
    if type(tick) is not int or tick % STEP:
        raise ValueError("Expected an aligned integer decision tick")
    return tuple(event for event in events if type(event.ts) is int and
                 event.location == location and tick - WINDOW <= event.ts < tick)


def filter_sort(location, tick, events):
    ordered = sorted(events, key=lambda event: (event.ts, event.event_id))
    counts = Counter(event.level for event in ordered)
    recent = Counter(event.level for event in ordered if event.ts >= tick - RECENT_WINDOW)
    aggregates = tuple((counter.total(), *(counter[level] for level in LEVELS))
                       for counter in (counts, recent))
    prioritized = [i for i, event in enumerate(ordered) if event.level in LEVELS][-16:]
    chosen = set(prioritized)
    others = [i for i in range(len(ordered)) if i not in chosen][-(24 - len(chosen)):]
    # Retain only the abbreviated display fields in a job that may cross threads.
    evidence = tuple(LogEvent(event.event_id, event.ts, event.location, event.level,
                              event.component[:80], event.message[:160])
                     for event in (ordered[i] for i in sorted(chosen | set(others))))
    return PreparedWindow(location, tick, aggregates, evidence)


def prepare_window(location, tick, events):
    return filter_sort(location, tick, read_window(location, tick, events))


class InvocationGate:
    def __init__(self):
        self.last_bucket = {}

    def admit(self, location, tick, eligible):
        bucket = tick // RECENT_WINDOW
        if not eligible or bucket <= self.last_bucket.get(location, -1):
            return False
        self.last_bucket[location] = bucket
        return True
