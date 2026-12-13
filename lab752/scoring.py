"""Time-of-publication matching. Neither an update nor a later horizon gives extra credit."""

from collections import Counter

from lab7 import selection
from ops752.forecast import SHORT, band

HORIZONS = ("early","near","imminent","short")
MAX_LEAD = {"imminent":60,"near":180,"short":180,"early":600}


def match(notices, spans, end, horizon):
    """Notices are chronological (publication, promised band) pairs."""
    counts=Counter()
    leads=[]
    credited=set()
    previous=None
    for published,promise in notices:
        if (previous is not None and published<previous) or published>end:
            raise ValueError("Invalid publication order or observation end")
        if (horizon=="short" and promise not in SHORT) or (horizon!="short" and promise!=horizon):
            raise ValueError("Cannot transfer credit across forecast horizons")
        previous=published
        onset=selection.next_event(published,spans)
        if onset=="active":
            counts["ongoing"]+=1
        elif onset is None or onset-published>MAX_LEAD[promise]:
            counts["censored" if published+MAX_LEAD[promise]+60>end else "unmatched"]+=1
        elif onset in credited:
            counts["repeated"]+=1
        elif band(onset-published)!=promise:
            counts["late"]+=1
        else:
            credited.add(onset)
            counts["useful"]+=1
            leads.append(onset-published)
    return counts,leads,credited


def summarize(spans,publications,opportunities,end):
    result={}
    credits={}
    for name in HORIZONS:
        counts,leads,credited=match(publications[name],spans,end,name)
        credits[name]=credited
        available=set()
        for published in opportunities[name]:
            onset=selection.next_event(published,spans)
            if isinstance(onset,(int,float)):
                actual=band(onset-published)
                if actual==name or (name=="short" and actual in SHORT):
                    available.add(onset)
        if not credited<=available:
            raise ValueError("Missing eligible warning opportunity")
        cadence=60 if name=="early" else 5
        result[name]=dict(total=len(spans),counts=counts,seconds=leads,opportunities=len(available),
                          exposure=len(opportunities[name])*cadence,
                          setup_possible=sum(lead>30 for lead in leads))
    short_bands=credits["near"] | credits["imminent"]
    result["combined"]=dict(any_short_band=len(short_bands),short_only=len(credits["short"]-credits["early"]),
                            any_operator_warning=len(credits["early"] | credits["short"]),
                            early_and_short=len(credits["early"] & credits["short"]))
    return result


def live_forecasts(timeline,spans,end):
    publications={name:[] for name in HORIZONS}
    opportunities={name:[] for name in HORIZONS}
    updates=0
    for step in timeline:
        early=step["early"]
        if early and early["published"]<=end and not step["stale"] and early["value"] is not None:
            opportunities["early"].append(early["published"])
            if early["warning"]:
                publications["early"].append((early["published"],"early"))
        short=step["short"]
        if short["published"]>end or not short["usable"]:
            continue
        for name in (*SHORT,"short"):
            opportunities[name].append(short["published"])
        if short["event"]:
            pair=(short["published"],short["band"])
            publications[short["band"]].append(pair)
            if short["event"]=="warning":
                publications["short"].append(pair)
            else:
                updates+=1
    result=summarize(spans,publications,opportunities,end)
    result["combined"]["urgency_updates"]=updates
    return result
