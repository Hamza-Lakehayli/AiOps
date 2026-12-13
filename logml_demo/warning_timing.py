"""Operational timing report, separate from the frozen V1/V3 benchmarks."""

from bisect import bisect_right

from logml.early_warning_data import MIN_LEAD
from logml.windows import HORIZON


def summarize(warnings, references, cursor, terminal, variants=()):
    """One replay location. Inputs contain only published warnings and revealed onsets."""
    starts = sorted(ref["start"] for ref in references)
    counts = dict(advance=0, imminent=0, late=0, pending=0, unmatched=0, incomplete=0)
    details = []
    first_delivery = {}
    variant_matches = {name: {} for name in variants}
    variant_counts = {name: counts.copy() for name in variants}
    for variant, tick, published in sorted(warnings, key=lambda item: (item[2], item[0], item[1])):
        index = bisect_right(starts, tick)
        previous = starts[index - 1] if index else None
        following = starts[index] if index < len(starts) else None
        onset = None
        horizon_observed = cursor is not None and cursor >= tick + HORIZON
        if previous == tick:
            onset = previous
        elif following is not None and following - tick < HORIZON:
            onset = following
        elif horizon_observed and previous is not None and tick - previous <= HORIZON:
            onset = previous
        lead = None if onset is None else onset - published
        if lead is not None:
            tag = "advance" if lead >= MIN_LEAD else "imminent" if lead > 0 else "late"
            first_delivery.setdefault(onset, tag)
            variant_matches.setdefault(variant, {}).setdefault(onset, tag)
        elif horizon_observed:
            tag = "unmatched"
        else:
            tag = "incomplete" if terminal else "pending"
        counts[tag] += 1
        variant_counts.setdefault(variant, dict.fromkeys(counts, 0))[tag] += 1
        details.append(dict(variant=variant, tick=tick, published=published, forecast_end=tick + HORIZON,
                            onset=onset, lead_seconds=lead, tag=tag))
    summary_by_variant = {}
    for variant, volume in variant_counts.items():
        matched = variant_matches.get(variant, {})
        missed = sum(onset not in matched and terminal and cursor is not None
                     and cursor >= onset + 2 * HORIZON for onset in starts)
        summary_by_variant[variant] = dict(counts=volume, detected=len(matched), missed=missed,
                                           unresolved=len(starts) - len(matched) - missed)
    return dict(counts=counts, detected=len(first_delivery), observed=len(starts),
                by_variant=summary_by_variant,
                episodes={key: sum(tag == key for tag in first_delivery.values())
                          for key in ("advance", "imminent", "late")},
                recent=list(reversed(details[-50:])))
