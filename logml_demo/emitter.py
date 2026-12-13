"""Reproducible application logs and a separate synthetic reference journal."""

from random import Random

DEFAULT_SCENARIO = "degradation-with-incident"
SCENARIOS = ("healthy", "benign-spike", DEFAULT_SCENARIO, "degradation-without-incident")
ORIGIN = 1_800_000_000


def build_scenario(name=DEFAULT_SCENARIO, *, seed=42, origin=ORIGIN):
    if name not in SCENARIOS or type(origin) is not int or origin % 60:
        raise ValueError("Scénario synthétique ou origine invalide.")
    random = Random(seed)
    location = "service-simule"
    logs = []
    for minute in range(30):
        count = 6 if name == "benign-spike" and 5 <= minute <= 8 else 1
        for number in range(count):
            level, message = "INFO", "requête terminée"
            if name.startswith("degradation-") and 5 <= minute <= 10:
                level = "WARNING" if minute < 8 else "ERROR"
                message = "file d’attente en hausse" if minute < 8 else "nouvelle tentative après délai dépassé"
            elif name == DEFAULT_SCENARIO and 11 <= minute <= 12:
                level, message = "ERROR", "service momentanément indisponible"
            logs.append(dict(event_id=f"sim:{seed}:{origin}:{minute:02d}:{number}",
                             ts=origin + 60 * minute + 8 * number + random.randrange(1, 7),
                             location=location, level=level, component="worker", message=message))
    manifest = dict(location=location, selection=name, warmup_start_epoch=origin - 1800,
                    visible_start_epoch=origin, visible_end_epoch_exclusive=origin + 1800,
                    logs_total=len(logs), speed_multiplier=30.0, seed=seed)
    references = []
    if name == DEFAULT_SCENARIO:
        references.append(dict(location=location, start=origin + 660, end=origin + 779,
                               covered_30m=True, reference_type="synthetic"))
    return manifest, logs, references
