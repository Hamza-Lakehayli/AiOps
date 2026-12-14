"""Self-contained synthetic slow-checkout investigation; no production writes."""

import argparse
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from time import time

from lab812.evaluate import SHOP
from ops8.advisor import advise
from ops8.investigate import assemble
from ops81 import memory, retrieve
from ops811 import library
from ops812.context import enrich


def demo(provider, method):
    with TemporaryDirectory() as tmp:
        home = Path(tmp)
        library.review(home, library.stage(home, SHOP), "approve")
        for ref in memory.put(home, memory.guide_documents()):
            memory.review(home, ref, "approve")
        tick = time()
        spans = {s:[] for s in ("gateway", "orders", "payments")}
        for i in range(60):
            for svc, parent, target, ms in (("gateway", None, "orders", 1350), ("orders", "gateway", "payments", 1310),
                                            ("payments", "orders", "payments", 1250)):
                spans[svc].append(dict(trace_id=str(i), span_id=svc, parent_id=parent, dependency=target,
                                       duration_ms=ms, result="ok"))
        releases = dict.fromkeys((*spans, "fulfilment"), "v1")
        current = dict(spans=spans, metrics={("payments", "pool_usage"):[(tick-1, .875)]},
                       quality=dict.fromkeys(releases, "ready"))
        windows = {60:current, 300:dict(quality=current["quality"])}
        decision = dict(family="checkout_latency", tick=tick, count=60, value=1350)
        case = assemble("synthetic-example", decision, windows, [])
        case["versions"] = dict.fromkeys(spans, "v1")
        case["knowledge"] = retrieve.retrieve(home, case, method=method)
        case["application_context"] = enrich(home, case, releases, windows, method=method)
        context = case["application_context"]
        answer = advise(case, provider)
        return dict(source="synthetic_demo", symptom=case["family"], finding=case["finding"],
                    evidence=case["evidence"], topology=context["topology"]["observed_paths"],
                    dependencies=context["topology"]["dependencies"], resources=context["resources"],
                    documentation=context["documentation"]["hits"][:3], advisor=answer, authority=False)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--advisor", choices=["nvidia", "local", "off"], default="nvidia")
    parser.add_argument("--retrieval", choices=["lexical", "hybrid"], default="lexical")
    args = parser.parse_args()
    print(json.dumps(demo(args.advisor, args.retrieval), indent=2, ensure_ascii=False))
