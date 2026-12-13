"""Observe worker stalls from queue transitions and job acknowledgements."""

from dataclasses import dataclass

CONFIRMATION_SECONDS = 120


@dataclass(frozen=True)
class Transition:
    time: int
    pending: int
    acknowledged: tuple[int, ...] = ()


def observe_stalls(transitions, *, start, end):
    """Return confirmed episodes and any unconfirmed stretch at the right edge."""
    if end <= start:
        raise ValueError("Invalid observation bounds")
    onset = None
    episodes = []
    previous = start - 1

    def close(time, reason):
        if onset is not None and time - onset >= CONFIRMATION_SECONDS:
            episodes.append(dict(onset=onset, confirmed_at=onset + CONFIRMATION_SECONDS,
                                 end=time, end_reason=reason))

    for step in transitions:
        if not previous < step.time <= end or step.pending < 0:
            raise ValueError("Worker transitions must be ordered within observation bounds")
        previous = step.time
        if step.acknowledged or not step.pending:
            close(step.time, "completion" if step.acknowledged else "empty_queue")
            onset = None
        if step.pending and onset is None:
            onset = step.time
    unknown = None
    if onset is not None:
        close(end, "observation_end")
        if end < onset + CONFIRMATION_SECONDS:
            unknown = onset
    return dict(observed_from=start, observed_until=end, episodes=episodes, unconfirmed_onset=unknown)
