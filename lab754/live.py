"""One prospective shop trial with a transient pulse and a monitor transport outage."""

import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import multiprocessing
import time
from uuid import uuid4

from lab7 import client, evidence, metrics, soak, stack, truth
from lab752 import scoring
from lab752.live import demand, reconcile
from lab753.live import DURATION, OFFER_END
from ops7.rules import FAMILIES
from ops7.windows import percentile
from ops754.shadow import Monitor
from . import protocol


def inputs(root):
    return dict(protocol=evidence.verify(root/"protocol", protocol.inputs()),
                code=evidence.code("lab754.live", "ops754.shadow", "ops752.shadow", "ops751.shadow",
                                   "ops75.shadow", "lab753.live", "lab752.live", "lab751.live", "lab752.scoring",
                                   "lab7.client", "lab7.stack", "lab7.soak", "lab7.metrics", "ops7.stream",
                                   "shop.orders", "shop.worker", "shop.sampling", "shop.telemetry"),
                duration=DURATION, authority=False)


def analyze(log, spans, end):
    results = {}
    delays = [s for s in spans if s["family"] == "fulfilment_delay"]
    for arm in ("v753", "v754"):
        rows = [p[arm] for p in log]
        families = {}
        for family in FAMILIES:
            targets = [s for s in spans if s["family"] == family]
            pages = [r["published"] for r in rows if r["indicators"][family]["page"]]
            exposure = sum(5 for r in rows if r["indicators"][family]["value"] is not None)
            match = metrics.page_metrics(targets, pages, exposure)
            families[family] = dict(**match, emitted=len(pages), p95_s=percentile(match["seconds"]))
        results[arm] = dict(families=families, forecasts=scoring.live_forecasts(rows, delays, end),
                            stale=sum(r["stale"] for r in rows), ticks=len(rows))
    return dict(results=results, levels=Counter(p["v754"]["short"]["level"] for p in log),
                local_only=sum(p["v754"]["source"] == "local_only" for p in log))


def exercise(stage, root):
    monitor = Monitor(root)
    cfg = soak.isolated("stable")
    journal = cfg.home/"observer.sqlite"
    client.initialize(journal)
    origin = multiprocessing.get_context("spawn").Value("d", float("inf"))
    prefix = uuid4().hex
    log, orders = [], []
    with (stack.running(cfg, soak_origin=origin) as cancelled,
          client.gateway_client() as web, stack.http(8781) as merchant):
        session = client.login(web, cfg.credential("customer"))
        start = (int(time.time())//5+2)*5
        anchor = time.monotonic()+start-time.time()
        origin.value = anchor-720
        next_offer = .25
        with ThreadPoolExecutor(max_workers=8) as pool:
            for second in range(1, DURATION+1):
                while next_offer < min(second, OFFER_END):
                    time.sleep(max(0, anchor+next_offer-time.monotonic()))
                    if time.monotonic()-anchor-next_offer > 5:
                        raise RuntimeError("Scheduling gap; refusing catch-up burst")
                    order = client.Offer(start+next_offer, f"{prefix}-{len(orders)}")
                    orders.append(pool.submit(client.drive, web, session, journal, order))
                    speed = 4.2 if 915 <= next_offer < 955 else demand(next_offer)
                    next_offer += 1/speed
                time.sleep(max(0, anchor+second-time.monotonic()))
                if abs(time.time()-start-second) > 5 or (second % 5 == 0 and cancelled()):
                    raise RuntimeError("Invalid trial clock")
                pair = monitor.observe(cfg.home, start+second, masked=1170 < second <= 1350)
                if pair:
                    log.append(pair)
        client.collect(merchant, cfg.credential("observer"), cfg.credential("receipt-signing"), journal)
        attempts, jobs = truth.journal(journal)
        spans = truth.episodes(attempts, jobs, start, start+DURATION)["episodes"]
        accepted = [uid for code, uid in (f.result() for f in orders) if code == 201]
        check = reconcile(cfg.home/"platform.sqlite", journal, accepted)
        completed = sum(done is not None and done <= start+DURATION for _, done in jobs)
        summary = analyze(log, spans, start+DURATION)
        evidence.write(stage/"timeline.json", log)
        return dict(**check, **summary, start=start, end=start+DURATION, episodes=spans,
                    clock="real", authority=False, offered=len(orders), attempts=len(attempts),
                    accepted=len(jobs), completed=completed,
                    integrity=bool(check["reconciled"] and not check["starts"] and
                                   len(orders) == len(jobs) == completed == len(accepted) and
                                   len(log) == DURATION//5 and not any(v["stale"] for v in summary["results"].values())))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["run"])
    parser.add_argument("--study", required=True)
    root = protocol.study(parser.parse_args().study)
    result = evidence.publish(root/"live", inputs(root), lambda stage:exercise(stage, root))
    print(result["integrity"], result["completed"], evidence.verify(root/"live"))
