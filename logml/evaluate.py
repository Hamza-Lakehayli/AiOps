"""Evaluate frozen BGL thresholds on a held-out split and export a trace."""

import csv
import json
import pickle
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
from sklearn.metrics import average_precision_score

from .bgl import write_json
from .models import (
    Predictions,
    _eligible_episode_count,
    _score_split,
    evaluate_threshold,
)
from .windows import HORIZON, json_rows


def _utc(ts):
    return datetime.fromtimestamp(int(ts), timezone.utc).isoformat()


def build_prediction_trace(predictions, threshold, cooldown=300, horizon=HORIZON):
    last_notice, matched = {}, set()
    trace = []
    leads = []
    false_notifications = 0
    notification_count = 0
    for location, ts, score, episode_start in zip(
        predictions.locations, predictions.timestamps, predictions.scores,
        predictions.episode_starts, strict=True,
    ):
        row = {
            "location": location,
            "timestamp": int(ts),
            "score": float(score),
            "threshold": float(threshold),
            "target_episode": None if episode_start < 0 else int(episode_start),
            "notify": False,
            "outcome": "below_threshold",
            "lead_seconds": None,
        }
        if score >= threshold:
            previous = last_notice.get(location)
            if previous is not None and ts - previous < cooldown:
                row["outcome"] = "cooldown_suppressed"
            else:
                last_notice[location] = int(ts)
                row["notify"] = True
                notification_count += 1
                if episode_start > ts and episode_start < ts + horizon:
                    key = (location, int(episode_start))
                    if key in matched:
                        row["outcome"] = "redundant_episode_warning"
                        false_notifications += 1
                    else:
                        matched.add(key)
                        row["outcome"] = "early_warning"
                        row["lead_seconds"] = int(episode_start - ts)
                        leads.append(row["lead_seconds"])
                elif episode_start == ts:
                    row["outcome"] = "at_episode_start_not_early"
                    false_notifications += 1
                else:
                    row["outcome"] = "no_episode_in_horizon"
                    false_notifications += 1
        trace.append(row)
    return {
        "rows": trace,
        "matched_episodes": len(matched),
        "notification_count": notification_count,
        "false_notifications": false_notifications,
        "median_lead_seconds": float(np.median(leads)) if leads else None,
        "mean_lead_seconds": float(np.mean(leads)) if leads else None,
        "leads": leads,
    }


def _load_verified_model(out, manifest, name):
    info = manifest["models"][name]
    path = out / info["file"]
    import hashlib

    if hashlib.sha256(path.read_bytes()).hexdigest() != info["sha256"]:
        raise ValueError(f"Frozen model checksum mismatch: {path.name}")
    with path.open("rb") as stream:
        return pickle.load(stream)


def _window_metrics(labels, scores, threshold):
    labels = np.asarray(labels, dtype=np.int8)
    scores = np.asarray(scores, dtype=np.float32)
    positives = int(labels.sum())
    ap = float(average_precision_score(labels, scores)) if 0 < positives < len(labels) else None
    predicted = scores >= threshold
    tp = int(np.sum(predicted & (labels == 1)))
    fp = int(np.sum(predicted & (labels == 0)))
    fn = int(np.sum(~predicted & (labels == 1)))
    precision = tp / (tp + fp) if tp + fp else None
    recall = tp / (tp + fn) if tp + fn else None
    f1 = 2 * precision * recall / (precision + recall) if precision is not None and recall else 0.0
    return {
        "positive_windows": positives,
        "window_prevalence": positives / len(labels) if len(labels) else None,
        "pr_auc_average_precision": ap,
        "threshold": float(threshold),
        "window_tp": tp, "window_fp": fp, "window_fn": fn,
        "window_precision": precision, "window_recall": recall, "window_f1": f1,
    }


def _write_predictions(path, traces):
    fields = [
        "timestamp_utc", "location", "variant", "score", "threshold", "target_episode_utc",
        "notify", "outcome", "lead_seconds",
    ]
    tmp = path.with_suffix(path.suffix + ".tmp")
    with tmp.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        for variant, result in traces.items():
            for row in result["rows"]:
                writer.writerow({
                    "timestamp_utc": _utc(row["timestamp"]),
                    "location": row["location"],
                    "variant": variant,
                    "score": f'{row["score"]:.8f}',
                    "threshold": f'{row["threshold"]:.8f}',
                    "target_episode_utc": (
                        _utc(row["target_episode"]) if row["target_episode"] is not None else ""
                    ),
                    "notify": str(row["notify"]).lower(),
                    "outcome": row["outcome"],
                    "lead_seconds": "" if row["lead_seconds"] is None else row["lead_seconds"],
                })
    tmp.replace(path)


def _write_markdown(path, report):
    lines = [
        "# Résultats — V1 Loghub BGL",
        "",
        f"- **Cible :** `{report['target']}` — {report['target_semantics']}.",
        f"- **Période du test :** {report['test_period']['start_utc']} – {report['test_period']['end_utc']}.",
        f"- **Cohorte :** {report['cohort_percent']} % des emplacements, sélection déterministe.",
        f"- **Fenêtres :** observation {report['window_seconds']} s, pas {report['step_seconds']} s, horizon {report['horizon_seconds']} s.",
        f"- **Décisions test :** {report['test_windows']:,}; épisodes observés : {report['episodes_total']:,}; "
        f"épisodes couverts par la fenêtre d’observation : {report['episodes_eligible']:,}.",
        "",
        "## Comparaison sur le test gelé",
        "",
        "| Variante | PR-AUC fenêtre | Seuil gelé | Rappel épisodes couverts | Épisodes détectés | Fausses alertes / emplacement-jour | Avance médiane (s) |",
        "|---|---:|---:|---:|---:|---:|---:|",
    ]
    for name, values in report["variants"].items():
        fmt = lambda v: "n/a" if v is None else f"{v:.4f}" if isinstance(v, float) else str(v)
        lines.append(
            f"| {name} | {fmt(values['pr_auc_average_precision'])} | {fmt(values['threshold'])} "
            f"| {fmt(values['episode_recall_eligible'])} | {values['matched_episodes']} "
            f"| {fmt(values['false_notifications_per_location_day'])} | {fmt(values['median_lead_seconds'])} |"
        )
    lines += [
        "",
        "Le seuil est choisi sur validation uniquement. Les avertissements à l’instant de l’épisode sont "
        "comptés comme tardifs, pas comme anticipations. Une alerte BGL n’est pas un crash serveur.",
        "",
        "## Résultats détaillés",
        "",
    ]
    for name, values in report["variants"].items():
        lines += [
            f"### {name}",
            "",
            f"- Fenêtres positives : {values['positive_windows']:,} "
            f"({fmt(values['window_prevalence'])} de prévalence).",
            f"- PR-AUC : {fmt(values['pr_auc_average_precision'])}.",
            f"- Politique : {values['notification_count']:,} notifications, "
            f"{values['false_notifications']:,} fausses ou répétées.",
            f"- Rappel sur tous les épisodes observés : {fmt(values['episode_recall_all'])}.",
            f"- Avance médiane/moyenne : {fmt(values['median_lead_seconds'])} / "
            f"{fmt(values['mean_lead_seconds'])} secondes.",
            f"- Fenêtres sans anticipation mais avec avertissement à l’instant de l’alerte : "
            f"{values['at_episode_start_notifications']}.",
            "",
        ]
    lines += [
        "## Limites",
        "",
        "- BGL porte des marqueurs d’alerte au niveau événementiel ; ce jeu n’étiquette pas les crashes de l’application future.",
        "- Les identifiants regroupés sont des localisations BGL, non des identifiants génériques de serveurs.",
        "- Ces résultats historiques ne démontrent ni prévention d’un crash réel ni effet d’une action.",
        "- Le rappel est rapporté à la fois sur les épisodes ayant une fenêtre de précurseurs exploitable et sur tous les épisodes observés.",
    ]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def evaluate_test(out, split="test"):
    out = Path(out)
    if split != "test":
        raise ValueError("V1 evaluation is reserved for the frozen test split.")
    manifest_path = out / "frozen_model_manifest.json"
    if not manifest_path.exists():
        raise ValueError("Missing frozen validation manifest; run `logml train` first.")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    structured = _load_verified_model(out, manifest, "structured")
    hybrid = _load_verified_model(out, manifest, "hybrid")
    scored = {
        "rule": _score_split(out, split),
        "structured": _score_split(out, split, structured),
        "hybrid": _score_split(out, split, hybrid, hybrid=True),
    }
    split_info = json.loads((out / "splits.json").read_text(encoding="utf-8"))
    test_counts = split_info["counts"][split]
    eligible = _eligible_episode_count(out, split)
    episode_total = sum(1 for _ in json_rows(out / f"episodes.{split}.jsonl"))
    traces, variants = {}, {}
    for name, predictions in scored.items():
        threshold_result = manifest["validation_thresholds"][name]
        threshold = threshold_result["threshold"]
        trace = build_prediction_trace(predictions, threshold)
        traces[name] = trace
        summary = _window_metrics(predictions.labels, predictions.scores, threshold)
        matched = trace["matched_episodes"]
        summary.update({
            "validation_threshold": threshold,
            "validation_episode_recall": threshold_result["episode_recall"],
            "validation_false_notifications": threshold_result["false_notifications"],
            "matched_episodes": matched,
            "episodes_total": episode_total,
            "episodes_eligible": eligible,
            "episode_recall_eligible": matched / eligible if eligible else None,
            "episode_recall_all": matched / episode_total if episode_total else None,
            "notification_count": trace["notification_count"],
            "false_notifications": trace["false_notifications"],
            "monitored_location_days": test_counts["monitored_location_days"],
            "false_notifications_per_location_day": (
                trace["false_notifications"] / test_counts["monitored_location_days"]
                if test_counts["monitored_location_days"] else None
            ),
            "false_notification_budget": int(test_counts["monitored_location_days"]),
            "median_lead_seconds": trace["median_lead_seconds"],
            "mean_lead_seconds": trace["mean_lead_seconds"],
            "at_episode_start_notifications": sum(
                row["outcome"] == "at_episode_start_not_early" for row in trace["rows"]
            ),
            "cooldown_suppressed": sum(
                row["outcome"] == "cooldown_suppressed" for row in trace["rows"]
            ),
            "eligible_episodes_with_early_warning": matched,
        })
        variants[name] = summary
    report = {
        "target": manifest["target"],
        "target_semantics": manifest["target_semantics"],
        "cohort_percent": manifest["cohort_percent"],
        "test_period": {
            "start_epoch": split_info["bounds"][split][0],
            "end_epoch_exclusive": split_info["bounds"][split][1],
            "start_utc": _utc(split_info["bounds"][split][0]),
            "end_utc": _utc(split_info["bounds"][split][1]),
        },
        "window_seconds": split_info["window_seconds"],
        "step_seconds": split_info["step_seconds"],
        "horizon_seconds": split_info["horizon_seconds"],
        "test_windows": test_counts["windows"],
        "episodes_total": episode_total,
        "episodes_eligible": eligible,
        "variants": variants,
        "artifacts": {"predictions": "predictions.csv", "frozen_model_manifest": "frozen_model_manifest.json"},
    }
    _write_predictions(out / "predictions.csv", traces)
    write_json(out / "report.json", report)
    _write_markdown(out / "report.md", report)
    return report
