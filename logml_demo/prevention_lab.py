"""Local, bounded presentation of verified FIFO experiment pairs."""

from pathlib import Path
from threading import Event, Lock, Thread
from uuid import uuid4

from logml.v6_evidence import fingerprint, read, sources, verify
from .service import ServiceError

ROOT = Path(__file__).resolve().parents[1] / "artifacts/v6"
ACTIVE = {"starting", "running"}


def evidence(root):
    folder = root / "prevention"
    verify(folder)
    inputs = read(folder / "seal.json")["inputs"]
    report = read(folder / "summary.json")
    if (report["protocol"] != fingerprint(inputs) or inputs["fit"] != verify(root/"worker-fit")
            or inputs["test"] != verify(root/"worker-test")
            or inputs["code"] != sources("prevention_agent", "prevention_policy", "prevention_loop",
                                         "prevention_metrics", "prevention_benchmark")
            or report["runs"] != 480):
        raise ValueError("Evidence mismatch")
    examples = {k:v for k,v in read(folder/"examples.json").items() if v}
    # Recorded unit-test traces are never routed to the simulator.
    if not report["efficacy_test"] and (root/"mechanics").exists():
        verify(root/"mechanics")
        mechanics = read(root/"mechanics/report.json")
        if mechanics["scope"] != "scripted_mechanics_only":
            raise ValueError("Wrong scope")
        for name, traces in mechanics["cases"].items():
            examples["scripted_"+name] = dict(kind="scripted_mechanics_only", traces=traces)
    return report, examples, inputs


def recompute(root, item, report, inputs, stop):
    from logml.prevention_benchmark import Authority, Spec, load_models, replay

    record = next(r for r in inputs["records"] if r["tape"] == item["tape"])
    spec = Spec(**{k:v for k,v in record.items() if k != "tape"})
    fit = root/"worker-fit"
    authority = Authority(fit, root/"worker-test/eligibility.json")
    if authority.identity != inputs["authority"] or authority.enabled != report["efficacy_test"]:
        raise ValueError("Mismatched authority")
    output = replay(spec, authority, load_models(fit), report["diagnostic"], stop.is_set)
    if fingerprint(output) != fingerprint(item["traces"]):
        raise ValueError("Replay disagreement")
    return output


def timeline(traces):
    rows = []
    for left, right in zip(traces["passive"]["frames"], traces["feedback"]["frames"], strict=True):
        t = left["t"]
        if t != right["t"] or len(rows) >= 91:
            raise ValueError("Invalid chronology")
        row = {"t": t}
        for key, frame in (("passive", left), ("feedback", right)):
            confirmed = [e for e in traces[key]["truth"]["episodes"] if e["confirmed_at"] <= t]
            row[key] = dict(**frame, stalls=len(confirmed))
        rows.append(row)
    return rows


class PreventionLab:
    def __init__(self, root=ROOT, pace=.16):
        self.root = root
        self.pace = pace
        self.lock = Lock()
        self.run = self.thread = self.stop_event = None

    def _load(self):
        try:
            return evidence(self.root)
        except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
            raise ServiceError(503, "Résultats V6 absents ou invalides. Vérifiez les fichiers scellés.") from exc

    def summary(self):
        report, examples, _ = self._load()
        return dict(verdict=report["verdict"], runs=report["runs"], policy=report["policy"],
                    diagnostic=report["diagnostic"], efficacy_test=report["efficacy_test"],
                    examples={k:v["kind"] for k,v in examples.items()},
                    groups={k:dict(runs=g["runs"], stalls=g["arms"]["passive"]["stalled_runs"],
                                   reserve_s=g["arms"]["feedback"]["reserve_s"]) for k,g in report["groups"].items()})

    def current(self):
        with self.lock:
            return {"run": self.run}

    def start(self, token):
        report, examples, inputs = self._load()
        if token not in examples:
            raise ServiceError(422, "Exemple non publié.")
        with self.lock:
            if self.run and self.run["state"] in ACTIVE:
                raise ServiceError(409, "Une comparaison est déjà active.")
            item = examples[token]
            run_id = uuid4().hex
            self.stop_event = Event()
            self.run = dict(run_id=run_id, example=token, state="starting", frames=[], events=[],
                            source="scripted_mechanics_only" if "tape" not in item else "recomputed")
            self.thread = Thread(target=self._play, args=(self.stop_event, run_id, item, report, inputs), daemon=True)
            self.thread.start()
            return self.run

    def _play(self, stop, run_id, item, report, inputs):
        def update(**fields):
            with self.lock:
                if not stop.is_set() and self.run["run_id"] == run_id:
                    self.run = {**self.run, **fields}
        try:
            traces = (recompute(self.root, item, report, inputs, stop) if "tape" in item else item["traces"])
            frames = timeline(traces)
            events = traces["feedback"]["events"]
            for n, frame in enumerate(frames, 1):
                if stop.is_set():
                    return
                last = n == len(frames)
                update(state="completed" if last else "running", frames=frames[:n],
                       events=[e for e in events if e["t"] <= frame["t"]], outcome=item["kind"] if last else None)
                if not last and stop.wait(self.pace):
                    return
        except Exception:
            update(state="failed", frames=[], events=[], error="La paire n’a pas pu être vérifiée.")

    def stop(self, run_id):
        with self.lock:
            if not self.run or self.run["run_id"] != run_id or self.run["state"] not in ACTIVE:
                raise ServiceError(409, "Cette comparaison n’est plus active.")
            self.stop_event.set()
            self.run = {**self.run, "state":"stopped", "outcome":None}
            return self.run

    def shutdown(self):
        with self.lock:
            thread = self.thread
            if thread:
                self.stop_event.set()
        if thread:
            thread.join(timeout=5)
