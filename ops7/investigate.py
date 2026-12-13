"""Bounded evidence, hypotheses and explicit counter-evidence."""

from hashlib import sha256

from .windows import gauge, series


def investigate(windows,tick,changes=()):
    items = []
    def add(code,value):
        key = sha256(f"{tick}:{code}:{value}".encode()).hexdigest()[:16]
        items.append(dict(id=key,code=code,value=value))
        return key

    depths = series(windows,60,"queue_depth")
    net = []
    for width in (60,300):
        a,c = (series(windows,width,name) for name in ("arrivals","completions"))
        net.append(sum(v for _,v in a)-sum(v for _,v in c) if a and c else None)
    latency = windows[60]["latency"].get("payments")
    usage = gauge(windows,"pool_usage","payments")
    growing = len(depths)>=2 and depths[-1][1]>depths[0][1] and all(n is not None and n>0 for n in net)
    pressure = add("rising_queue" if growing else "no_growth",net[-1]) if depths else None
    delay = add("payment_p95",round(latency,2)) if latency is not None else None
    pool = add("pool_usage",round(usage,3)) if usage is not None else None
    recent = [add("recent_change",tick-at) for at,service in changes
              if tick-900<=at<tick and service in ("gateway","orders","payments","fulfilment")][:4]
    ready = all(windows[300]["quality"].get(s)=="ready" for s in ("fulfilment","payments"))
    supported,opposing = [],[]
    cause = "unknown"
    if ready and pressure and delay and pool and all(n is not None for n in net):
        if latency>500 or usage>=.7:
            supported = [delay,pool]
            if growing:
                opposing.append(pressure)
            elif latency>500:
                cause = "dependency_slow"
        elif growing:
            cause,supported = "local_capacity",[pressure,delay,pool]
        elif recent:
            cause,supported = "change_related",recent
            opposing = [pressure]
    return dict(cause=cause,support=supported,contradictions=opposing,changes=recent,
                evidence=items,quality="ready" if ready else "partial",tick=tick)
