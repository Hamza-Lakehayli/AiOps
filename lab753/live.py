"""Two prospective local shop trials. Impair only the monitor input in the second."""

import argparse
from concurrent.futures import ThreadPoolExecutor
import multiprocessing
import time
from uuid import uuid4

from lab7 import client, evidence, metrics, soak, stack, truth
from lab751.live import rate
from lab752 import scoring
from lab752.live import demand, reconcile
from ops7.rules import FAMILIES
from ops7.windows import percentile
from ops75.observations import Bin
from ops753.shadow import Monitor
from . import protocol

TRIALS = ("wave", "blackout")
DURATION = 1920
OFFER_END = 1540


def inputs(root, trial):
    if trial not in TRIALS:
        raise ValueError("Unknown shop trial")
    return dict(protocol=evidence.verify(root/"protocol", protocol.inputs()), trial=trial,
                code=evidence.code("lab753.live", "ops753.shadow", "ops753.progress", "ops752.shadow",
                                   "ops752.alerts", "ops751.alerts", "ops751.shadow", "ops75.shadow",
                                   "ops7.rules", "lab752.live", "lab751.live", "lab752.scoring",
                                   "lab7.client", "lab7.stack", "lab7.soak", "lab7.metrics", "ops7.stream",
                                   "shop.orders", "shop.worker", "shop.sampling", "shop.telemetry"),
                duration=DURATION, offers=OFFER_END, authority=False)


def analyze(log, spans, end):
    result = {}
    for arm in ("v752", "v753"):
        steps = [pair[arm] for pair in log]
        families = {}
        for family in FAMILIES:
            targets = [s for s in spans if s["family"] == family]
            pages = [r["published"] for r in steps if r["indicators"][family]["page"]]
            exposure = sum(5 for r in steps if r["indicators"][family]["value"] is not None)
            match = metrics.page_metrics(targets, pages, exposure)
            families[family] = dict(**match, emitted=len(pages), p95_s=percentile(match["seconds"]))
        delays = [s for s in spans if s["family"] == "fulfilment_delay"]
        result[arm] = dict(families=families, forecasts=scoring.live_forecasts(steps, delays, end),
                           stale=sum(r["stale"] for r in steps), ticks=len(steps),
                           decision_p95_s=percentile([r["published"]-r["tick"] for r in steps]))
    predictions = [r["v753"]["learned"] for r in log]
    notices = [(p["published"], p["band"]) for p in predictions if p["warning"] and p["published"] <= end]
    counts, leads, _ = scoring.match(notices, delays, end, "short")
    result["v753"]["empirical"] = dict(counts=counts, seconds=leads, total=len(delays))
    return result


def exercise(stage, root, trial):
    monitor = Monitor(root)
    cfg = soak.isolated("resilient")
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
                    speed = demand(next_offer) if trial == "wave" else rate(next_offer)*1.06
                    next_offer += 1/speed
                time.sleep(max(0, anchor+second-time.monotonic()))
                tick = start+second
                if abs(time.time()-tick) > 5 or (second % 5 == 0 and cancelled()):
                    raise RuntimeError("Invalid trial clock")
                if trial == "blackout" and 1170 < second <= 1350 and second % 5 == 0:
                    progress = monitor.sampler.sample(cfg.home/"orders.sqlite", tick)
                    pair = monitor.step(Bin(tick), progress)
                else:
                    pair = monitor.observe(cfg.home, tick)
                if pair:
                    log.append(pair)
        client.collect(merchant, cfg.credential("observer"), cfg.credential("receipt-signing"), journal)
        attempts, jobs = truth.journal(journal)
        spans = truth.episodes(attempts, jobs, start, start+DURATION)["episodes"]
        accepted = [uid for code, uid in (f.result() for f in orders) if code == 201]
        check = reconcile(cfg.home/"platform.sqlite", journal, accepted)
        completed = sum(done is not None and done <= start+DURATION for _, done in jobs)
        results = analyze(log, spans, start+DURATION)
        evidence.write(stage/"timeline.json", log)
        return dict(**check, trial=trial, start=start, end=start+DURATION, episodes=spans, results=results,
                    clock="real", authority=False, offered=len(orders), attempts=len(attempts),
                    accepted=len(jobs), completed=completed, extra_probes=monitor.sampler.extra,
                    local_only=sum(p["v753"]["source"] == "local_only" for p in log),
                    integrity=bool(check["reconciled"] and not check["starts"] and
                                   len(orders) == len(jobs) == completed == len(accepted) and
                                   len(log) == DURATION//5 and not any(v["stale"] for v in results.values())))


def run(root, trial):
    return evidence.publish(root/trial, inputs(root, trial), lambda stage: exercise(stage, root, trial))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["run"])
    parser.add_argument("--study", required=True)
    args = parser.parse_args()
    root = protocol.study(args.study)
    for trial in TRIALS:
        result = run(root, trial)
        print(trial, result["integrity"], result["completed"], evidence.verify(root/trial), flush=True)
