"""Retrospective integration check on the selected shop profile. Test library is temporary."""

import argparse
from contextlib import closing
import json
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
from time import monotonic, time

from ops7.profile import load_profile
from ops8.advisor import advise
from ops8.investigate import JOURNEY, SCOPE, investigate
from ops81 import memory
from ops81.retrieve import retrieve


def replay(path, provider="off"):
    with closing(sqlite3.connect(path.resolve().as_uri()+"?mode=ro", uri=True)) as db:
        records = db.execute("""SELECT id,state FROM incidents WHERE scope=? AND journey=?
            ORDER BY opened DESC LIMIT 10""", (SCOPE, JOURNEY)).fetchall()
    if not records:
        raise ValueError("No archived checkout cases")
    results = []
    with TemporaryDirectory() as tmp:
        home = Path(tmp)
        for ref in memory.put(home, memory.guide_documents()):
            memory.review(home, ref, "approve")
        for uid, state in records:
            case = investigate(path, uid)
            row = dict(family=case["family"], state=state, finding=case["finding"])
            try:
                doc = memory.resolved_document(path, uid)
            except ValueError:
                row["capture"] = "excluded"
            else:
                if state != "resolved":
                    raise ValueError("Open case entered memory")
                ref = memory.put(home, [doc])[0]
                later = dict(case, incident="later-fixture", cutoff=time())
                if any(hit["ref"] == ref for hit in retrieve(home, later)["incidents"]):
                    raise ValueError("Draft entered retrieval")
                memory.review(home, ref, "approve")
                later["cutoff"] = time()
                if not any(hit["ref"] == ref for hit in retrieve(home, later)["incidents"]):
                    raise ValueError("Missing reviewed precedent")
                row["capture"] = "review_path_verified"
            initial = retrieve(home, case)
            if initial["runbooks"] or initial["incidents"]:
                raise ValueError("Knowledge traveled back in time")
            case["knowledge"] = retrieve(home, case, mode="current")
            row["runbooks"] = len(case["knowledge"]["runbooks"])
            start = monotonic()
            answer = advise(case, provider)
            row.update(status=answer["status"], seconds=round(monotonic()-start, 3))
            if answer["status"] == "validated":
                guide = next(h for h in case["knowledge"]["runbooks"] if h["ref"] == answer["runbook"])
                expected = [f["id"] for f in case["evidence"] if f["code"] == guide["observation"]
                            and f["id"] in case["hypotheses"][0]["support"]]
                if not expected or expected != answer["references"] or guide["check"] != answer["check"]:
                    raise ValueError("Invalid response citation")
                row["guide"] = guide["key"]
            results.append(row)
    return dict(source="retrospective_shop", provider=provider, cases=results, authority=False)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--advisor", choices=["off", "nvidia", "local"], default="off")
    args = parser.parse_args()
    print(json.dumps(replay(load_profile().home/"platform.sqlite", args.advisor), indent=2))
