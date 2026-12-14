"use strict";

const $ = (selector) => document.querySelector(selector);
const variants = ["rule", "structured", "hybrid"];
const activeStates = new Set(["starting", "warming_up", "running", "draining"]);
const severityLabels = {
  critical: "Critique",
  error: "Erreur",
  warning: "Avertissement",
  info: "Information",
  unknown: "Non classé",
  none: "En attente",
};
const variantNames = {
  rule: "Règle de sévérité",
  structured: "Forêt numérique",
  hybrid: "Forêt + embeddings",
};
const stateNames = {
  idle: "EN ATTENTE",
  starting: "DÉMARRAGE",
  warming_up: "PRÉCHAUFFAGE",
  running: "EN DIRECT",
  draining: "FINALISATION",
  completed: "TERMINÉ",
  stopped: "ARRÊTÉ",
  failed: "ÉCHEC",
};
const stateCopy = {
  idle: "Choisissez un mode de test pour lancer le rejeu.",
  starting: "Préparation du topic dédié et du calcul des scores.",
  warming_up: "Les messages historiques remplissent la fenêtre de 30 minutes.",
  running: "Traitement des lignes et calcul des scores en cours.",
  draining: "Vérification des derniers acquittements et références.",
  completed: "Rejeu terminé. Les résultats du clip restent séparés du test complet.",
  stopped: "Rejeu arrêté à la demande. Les épisodes non échus restent indéterminés.",
  failed: "Le rejeu n’a pas pu se terminer. Consultez le détail de l’erreur.",
};
const outcomeNames = {
  anticipated: "Anticipée",
  late: "À l’instant ou après",
  missed: "Manquée",
  pending: "En observation",
  undetermined: "Non déterminée",
};
const logScoreStates = {
  pending: "En attente",
  warmup: "Préchauffage",
  unscored: "Non scorée",
};
const numberFormat = new Intl.NumberFormat("fr-FR", { maximumFractionDigits: 0 });
const latencyFormat = new Intl.NumberFormat("fr-FR", { maximumFractionDigits: 1 });
const scoreFormat = new Intl.NumberFormat("fr-FR", { minimumFractionDigits: 4, maximumFractionDigits: 4 });
const smallScoreFormat = new Intl.NumberFormat("fr-FR", { notation: "scientific", maximumSignificantDigits: 3 });
const averagePrecisionFormat = new Intl.NumberFormat("fr-FR", { minimumFractionDigits: 5, maximumFractionDigits: 5 });
const coefficientFormat = new Intl.NumberFormat("en-US", {
  minimumFractionDigits: 1, maximumFractionDigits: 4, useGrouping: false,
});
const rateFormat = new Intl.NumberFormat("fr-FR", { minimumFractionDigits: 3, maximumFractionDigits: 3 });
const percentFormat = new Intl.NumberFormat("fr-FR", { style: "percent", maximumFractionDigits: 2 });
const dateTimeFormat = new Intl.DateTimeFormat("fr-FR", {
  timeZone: "UTC",
  day: "2-digit",
  month: "short",
  hour: "2-digit",
  minute: "2-digit",
  second: "2-digit",
});
const timeFormat = new Intl.DateTimeFormat("fr-FR", {
  timeZone: "UTC",
  hour: "2-digit",
  minute: "2-digit",
  second: "2-digit",
});
const chartDateFormat = new Intl.DateTimeFormat("fr-FR", {
  timeZone: "UTC", day: "numeric", month: "short", hour: "2-digit", minute: "2-digit",
});

const view = {
  booting: true,
  health: null,
  runId: null,
  run: null,
  after: -1,
  warnings: [],
  references: [],
  polling: false,
  pollTimer: null,
  starting: false,
  stopping: false,
  status: "idle",
  renderedLogs: 0,
  lastLogNumber: 0,
  chartPointer: null,
};

function element(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = String(text);
  return node;
}

function appendCell(row, text, className) {
  const cell = element("td", className || "", text);
  row.append(cell);
  return cell;
}

function utc(epoch) {
  if (epoch === null || epoch === undefined) return "—";
  return dateTimeFormat.format(new Date(Number(epoch) * 1000)) + " UTC";
}

function setAnnouncement(text) {
  $("#live-announcer").textContent = text;
}

function setHealthError(message, retryKafka = false) {
  const target = $("#health-error");
  target.hidden = !message;
  if ($("#error-message").textContent !== (message || "")) {
    $("#error-message").textContent = message || "";
  }
  $("#retry-health").hidden = !retryKafka;
}

function setRunStatus(status, message) {
  const changed = view.status !== status;
  view.status = status;
  const badge = $("#run-state-badge");
  badge.dataset.state = status;
  badge.textContent = stateNames[status] || status.toUpperCase();
  $("#run-state-copy").textContent = message || stateCopy[status] || "État du rejeu mis à jour.";
  if (changed && status !== "idle") setAnnouncement($("#run-state-copy").textContent);
  updateControls();
}

function renderContinuous() {
  const selected=$("#log-source").value==="bgl-continuous";
  $("#long-controls").hidden=$("#long-progress").hidden=!selected;
  $("#replay-duration").hidden=$("#scenario-description").hidden=selected;
  const run=view.run?.source==="bgl-continuous"?view.run:null;
  const inventory=view.inventory, progress=run?.continuous || inventory?.progress;
  const done=progress?.finished || run?.state==="completed";
  $("#monitor-button").textContent=selected?(done?"Rejeu terminé":progress?"Reprendre":"Démarrer"):"Surveiller BGL";
  $("#stop-button").textContent=selected?"Pause":"Arrêter";
  if(!selected) return false;
  const locked=view.booting || view.starting || activeStates.has(view.run?.state);
  $("#rate").disabled=locked;
  $("#rewind").disabled=locked || !progress;
  const info=$("#long-progress");
  if(!inventory?.ready) {
    info.textContent=inventory?.error || "Lecture de la période de test…";
    return false;
  }
  const total=run?.logs_consumed ?? progress?.logs ?? 0,seconds=run?.elapsed_seconds || 0;
  const quality=progress?.quality?.overall;
  info.textContent=`Historique · ${inventory.visible_start_utc} → ${inventory.visible_end_utc} · `+
    `${numberFormat.format(total)} / ${numberFormat.format(inventory.logs_total)} événements uniques · `+
    `${numberFormat.format(progress?.locations || 0)} emplacements · horloge ${run?.cursor_utc || (progress?.watermark?utc(progress.watermark):"—")} · `+
    `${Math.floor(seconds)} s réelles · ${seconds?Math.round(total/seconds):0} événements/s · retard ${run?.lag || 0}. `+
    `Cohorte 5 % : ${numberFormat.format(progress?.decisions || 0)} décisions · ${quality?.hits || 0} épisodes anticipés sur ${quality?.episodes || 0} observés.`+
    (done?" Rejeu terminé.":!view.health?.broker.ready?" Kafka indisponible.":"");
  return !done && view.health?.broker.ready;
}

function updateControls() {
  const active = activeStates.has(view.run?.state);
  const busy = active || view.run?.qwen_shadow?.busy;
  const source = $("#log-source").value;
  const ready = {bgl: view.health?.can_simulate, delta: view.health?.can_simulate_delta,
    synthetic: view.health?.can_simulate_synthetic}[source];
  const controlsLocked = Boolean(view.booting || busy || view.starting);
  const blocked = !ready || controlsLocked;
  const continuousReady=renderContinuous();
  const monitorReady = source==="bgl-continuous"?continuousReady:source === "bgl" ? view.health?.can_monitor :
    source === "delta" && view.health?.can_monitor_delta;
  $("#monitor-button").disabled = !monitorReady || controlsLocked;
  $("#log-source").disabled = controlsLocked;
  $("#synthetic-scenario").disabled = controlsLocked;
  $("#synthetic-options").hidden = source !== "synthetic";
  $("#synthetic-note").hidden = source !== "synthetic";
  $("#simulate-button").disabled = blocked;
  const qwenDisabled = view.health?.qwen_full_allowed === false;
  const fullButton = $("#simulate-full-button");
  fullButton.disabled = blocked || qwenDisabled;
  if (qwenDisabled) fullButton.setAttribute("aria-describedby", "qwen-availability");
  else fullButton.removeAttribute("aria-describedby");
  $("#qwen-availability").hidden = !qwenDisabled;
  $("#stop-button").disabled = !busy || view.run.stop_requested || view.stopping;
}

function replayAvailable() {
  const health = view.health;
  return health?.can_simulate || health?.can_simulate_delta || health?.can_simulate_synthetic ||
    (view.inventory?.ready && health?.broker?.ready);
}

async function requestJson(path, options) {
  const response = await fetch(path, {
    cache: "no-store",
    ...options,
    headers: {
      ...(options?.headers || {}),
      ...(options?.body ? { "Content-Type": "application/json" } : {}),
    },
  });
  let body = null;
  try {
    body = await response.json();
  } catch {
    body = {};
  }
  if (!response.ok) {
    const error = new Error(body.detail || `La requête a échoué (${response.status}).`);
    error.status = response.status;
    throw error;
  }
  return body;
}

async function refreshHealth() {
  try {
    const health = await requestJson("/api/health");
    view.health = health;
    $("#log-source option[value=delta]").hidden = !health.can_simulate_delta;
    const connection = $("#connection-state");
    connection.dataset.state = health.broker.ready ? "ready" : "error";
    $("#connection-label").textContent = health.broker.ready
      ? "Kafka prêt"
      : "Kafka indisponible";
    $("#broker-endpoint").textContent = `Broker : ${health.broker.bootstrap}`;
    if (health.scenario?.ready) {
      const scenario = health.scenario;
      const seconds = Math.round(scenario.duration_seconds);
      const duration = seconds >= 60
        ? `${Math.floor(seconds / 60)} min ${String(seconds % 60).padStart(2, "0")} s` : `${seconds} s`;
      $("#replay-duration").textContent = Number.isFinite(seconds)
        ? `Environ ${duration} après chargement.${scenario.compresses_gaps ? " Périodes sans logs accélérées." : ""}`
        : "";
      if (scenario.location) {
        $("#scenario-description").textContent =
          `${scenario.location} · extrait du test gelé · préchauffage de 30 minutes. ` +
          (["fixed-example", "activity-clip", "progression-clip", "extended-clip"].includes(scenario.selection)
            ? "Exemple illustratif sélectionné, non aléatoire."
            : "Exemple de remplacement sélectionné selon l’ordre documenté.");
      }
    }
    if (!health.broker.ready) {
      setHealthError(
        `Kafka n’est pas joignable à ${health.broker.bootstrap}. ` +
          "Démarrez le broker dédié, puis vérifiez Kafka.",
        true
      );
    } else if (!health.scenario.ready && !health.can_simulate_synthetic && !health.can_simulate_delta) {
      setHealthError(`Scénario BGL indisponible : ${health.scenario.error || "préparez le scénario V1."}`);
    } else {
      setHealthError("");
    }
    if (!view.run) {
      setRunStatus("idle", replayAvailable() ? stateCopy.idle : "Rejeu indisponible.");
      renderChart();
    }
    updateControls();
  } catch (error) {
    view.health = null;
    $("#connection-state").dataset.state = "error";
    $("#connection-label").textContent = "API locale indisponible";
    setHealthError(`API locale indisponible : ${error.message}`, true);
    if (!view.run) {
      setRunStatus("idle", "Rejeu indisponible.");
      renderChart();
    }
    updateControls();
  }
}

function renderBenchmarkError(message) {
  const body = $("#benchmark-body");
  body.replaceChildren();
  const row = element("tr");
  const cell = element("td");
  cell.colSpan = 7;
  cell.setAttribute("role", "alert");
  cell.append(document.createTextNode(message + " "));
  const retry = element("button", "text-button", "Réessayer");
  retry.type = "button";
  retry.addEventListener("click", loadBenchmark);
  cell.append(retry);
  row.append(cell);
  body.append(row);
  $("#benchmark-conclusion").textContent = "Le rapport V1 n’a pas pu être chargé.";
}

async function loadBenchmark() {
  const body = $("#benchmark-body");
  body.setAttribute("aria-busy", "true");
  try {
    const report = await requestJson("/api/benchmark");
    $("#benchmark-windows").textContent = numberFormat.format(report.test_windows);
    $("#benchmark-episodes").textContent = numberFormat.format(report.episodes_total);
    $("#benchmark-eligible").textContent =
      `${numberFormat.format(report.episodes_eligible)} / ${numberFormat.format(report.episodes_total)}`;
    $("#benchmark-period").textContent =
      `${report.test_period.start_utc.slice(0, 10)} — ${report.test_period.end_utc.slice(0, 10)} UTC`;
    $("#benchmark-scope").textContent =
      `Cible : futur épisode d’alerte BGL, pas un crash serveur. Période ${report.test_period.start_utc.slice(0, 10)} ` +
      `au ${report.test_period.end_utc.slice(0, 10)} UTC ; seuils choisis sur validation.`;
    body.replaceChildren();
    for (const name of variants) {
      const result = report.variants[name];
      const row = element("tr");
      const heading = element("th", "", variantNames[name]);
      heading.scope = "row";
      row.append(heading);
      appendCell(
        row,
        `${numberFormat.format(result.matched_episodes)} / ${numberFormat.format(result.episodes_eligible)}`,
        "numeric"
      );
      appendCell(row, percentFormat.format(result.episode_recall_eligible), "numeric");
      appendCell(row, percentFormat.format(result.episode_recall_all), "numeric");
      appendCell(
        row,
        rateFormat.format(result.false_notifications_per_location_day),
        "numeric"
      );
      appendCell(
        row,
        result.median_lead_seconds === null
          ? "—"
          : `${numberFormat.format(result.median_lead_seconds)} s`,
        "numeric"
      );
      appendCell(row, averagePrecisionFormat.format(result.pr_auc_average_precision), "numeric");
      body.append(row);
    }
    const rule = report.variants.rule;
    const hybrid = report.variants.hybrid;
    $("#benchmark-conclusion").textContent =
      hybrid.pr_auc_average_precision < rule.pr_auc_average_precision
        ? "Sur le test V1, la précision moyenne de la règle dépasse celle de la forêt hybride."
        : "Sur le test V1, la précision moyenne de la forêt hybride atteint ou dépasse celle de la règle.";
  } catch (error) {
    renderBenchmarkError(`Rapport V1 indisponible : ${error.message}`);
  } finally {
    body.setAttribute("aria-busy", "false");
  }
}

function clearRunView() {
  view.after = -1;
  view.warnings = [];
  view.references = [];
  view.renderedLogs = 0;
  view.lastLogNumber = 0;
  view.chartPointer = null;
  $("#log-feed").replaceChildren();
  $("#warning-list").replaceChildren(element("p", "panel-note", "Aucun avertissement émis."));
  renderReviewGroups([]);
  renderMode(null);
  renderQwen(null);
  renderWarningTiming(null);
  setText("#observed-alarms-label", "Alarmes BGL observées");
  setText("#reference-note", "Les erreurs sont comptées d’après les niveaux des logs. Les alarmes BGL correspondent aux épisodes annotés.");
  setText("#reference-heading", "Alertes BGL observées");
  $("#reference-items").replaceChildren();
  $("#log-history-note").hidden = true;
  renderFindings(null);
  renderPrediction(null);
  $("#replay-clock").textContent = "—";
  renderLogScores([]);
  $("#decision-count").textContent = "0";
  $("#logs-sent").textContent = "0";
  $("#progress-wrap").hidden = true;
  $("#reference-empty").hidden = false;
  const emptyLog = element("li", "empty-message", "En attente des premiers logs consommés.");
  emptyLog.id = "log-empty";
  $("#log-feed").append(emptyLog);
}

function renderFindings(run) {
  const count = run?.logs_consumed ?? 0;
  const levels = run?.severity_counts ?? {};
  const warnings = levels.warning ?? 0;
  const critical = levels.critical ?? 0;
  $("#logs-consumed").textContent = run?.logs_total > 0
    ? `${numberFormat.format(count)} / ${numberFormat.format(run.logs_total)}`
    : numberFormat.format(count);
  $("#log-warnings").textContent = numberFormat.format(warnings);
  $("#log-errors").textContent = numberFormat.format((levels.error ?? 0) + critical);
  $("#observed-alarms").textContent = numberFormat.format(run?.references?.length ?? 0);
  const highest = Object.keys(severityLabels).find((level) => levels[level] > 0) ?? "none";
  const label = $("#severity-label");
  label.dataset.severity = highest;
  label.textContent = severityLabels[highest];
  $("#severity-description").textContent = count
    ? `Niveau le plus élevé observé · Lignes critiques : ${numberFormat.format(critical)}.`
    : "La gravité correspond au niveau le plus élevé dans les lignes traitées.";
}

function renderPredictionBadge(prediction, synthetic, monitor) {
  const badge = $("#prediction-badge");
  const model = prediction?.model;
  let state = "waiting";
  let label = prediction ? "Données insuffisantes" : "En attente";
  let description = prediction ? "Pas assez de logs récents pour établir une prévision." : "En attente de logs à analyser.";

  if (prediction?.status === "scored" && monitor) {
    const above = prediction.rule_above_threshold;
    state = above ? "alarming" : "normal";
    label = above ? "Seuil atteint" : "Sous le seuil";
    description = `Règle de sévérité · ${formatModelValue(prediction.rule_score, "rule")} lignes sur 30 min ` +
      `· seuil : ${formatModelValue(prediction.rule_threshold, "rule")}.`;
  } else if (prediction?.status === "scored") {
    const method = model?.model === "hybrid_v1" ? "forêt hybride V1" : "logistique V3";
    const prefix = `Prévision expérimentale (${method}) : `;
    if (model?.above_threshold) {
      state = "critical";
      label = "Seuil expérimental atteint";
      description = prefix + `alerte BGL possible entre ${utc(prediction.timestamp)} et ` +
        `${utc(prediction.timestamp + (prediction.horizon_seconds ?? 600))}. Vérifier les logs récents.`;
    } else if (model?.threshold != null) {
      state = "normal";
      label = "Sous le seuil expérimental";
      description = prefix + "seuil non atteint. Un épisode reste possible dans les dix prochaines minutes.";
    } else {
      label = "Prévision indisponible";
      description = "La prévision d’alerte BGL est désactivée pour ce rejeu.";
    }
  }

  const note = $("#prediction-status-description");
  if (synthetic && prediction?.status === "scored") {
    description = model?.above_threshold
      ? `Signal du modèle BGL sur données synthétiques : ${utc(prediction.timestamp)} → ` +
        `${utc(prediction.timestamp + (prediction.horizon_seconds ?? 600))}. Risque non validé sur cette source.`
      : "Score BGL appliqué à des données synthétiques. Les prévisions ne sont pas validées sur cette source.";
  }
  if (note.textContent !== description) note.textContent = description;
  if (badge.dataset.state !== state || badge.textContent !== label) {
    badge.dataset.state = state;
    badge.textContent = label;
  }
}

function renderPrediction(run) {
  const latest = run?.prediction;
  renderPredictionBadge(latest, run?.source === "synthetic", run?.mode === "monitor");
  const scored = latest?.status === "scored";
  setText("#reference-rule", scored
    ? `Règle de référence : ${formatModelValue(latest.rule_score, "rule")} sur 30 min · seuil ${formatModelValue(latest.rule_threshold, "rule")} · ${latest.rule_above_threshold ? "atteint" : "non atteint"}.`
    : "Règle de référence : en attente de données.");
  $("#reference-rule").hidden = run?.mode === "monitor";
  const reviews = run?.simulated_reviews ?? 0;
  const lastReview = run?.last_simulated_review;
  const active = activeStates.has(run?.state);
  const action = $("#prevention-action");
  const reviewNow = scored && latest.rule_above_threshold && lastReview === latest.timestamp;
  let forecast = "En attente du rejeu";
  if (latest) {
    forecast = `${active ? "Dernier calcul" : "Dernier état du rejeu"} · ${utc(latest.timestamp)}`;
  } else if (active) {
    forecast = "En attente d’une fenêtre de logs";
  }
  $("#prediction-tick").textContent = forecast;
  action.closest(".prediction-action").dataset.alert = String(reviewNow);
  if (reviewNow) {
    action.textContent = "Nouvelle demande après franchissement du seuil de la règle.";
  } else if (scored && latest.rule_above_threshold) {
    action.textContent = "Seuil atteint · réémission suspendue pendant cinq minutes.";
  } else {
    action.textContent = scored ? "Aucune nouvelle demande de vérification." : "En attente d’une analyse.";
  }
  const history = $("#prevention-history");
  const historyText = `${numberFormat.format(reviews)} ${reviews === 1 ? "demande" : "demandes"} de vérification` +
    (lastReview == null ? "." : ` · dernière : ${utc(lastReview)}.`);
  if (history.textContent !== historyText) history.textContent = historyText;
  const observed = run?.references?.length ?? 0;
  $("#prevention-observed").textContent = observed
    ? `${run.episodes_after_early_review} / ${observed} épisodes observés précédés d’une demande (au moins 60 s).`
    : "Aucun épisode de référence observé.";
}

function updateRunSnapshot(run) {
  view.run = run;
  renderMode(run);
  renderPrediction(run);
  renderReviewGroups(run.rule_reviews ?? []);
  renderQwen(run);
  renderWarningTiming(run.warning_timing);
  const synthetic = run.source === "synthetic";
  setText("#observed-alarms-label", synthetic ? "Incidents simulés observés" : "Alarmes BGL observées");
  setText("#reference-note", synthetic
    ? "Les erreurs sont comptées d’après les niveaux des logs. Les incidents proviennent du scénario simulé."
    : "Les erreurs sont comptées d’après les niveaux des logs. Les alarmes BGL correspondent aux épisodes annotés.");
  setText("#reference-heading", synthetic ? "Incidents simulés observés" : "Alertes BGL observées");
  $("#run-id").textContent = run.run_id ? `run ${run.run_id.slice(0, 8)}` : "";
  $("#logs-sent").textContent = numberFormat.format(run.logs_sent || 0);
  renderFindings(run);
  $("#decision-count").textContent = numberFormat.format(run.decisions || 0);
  if (run.cursor_epoch !== null && run.cursor_epoch !== undefined) {
    $("#replay-clock").textContent = dateTimeFormat.format(new Date(run.cursor_epoch * 1000));
    const start = Number(run.visible_start_epoch) - 1800;
    const end = Number(run.visible_end_epoch_exclusive);
    const total = run.logs_total;
    const fraction = total > 0 ? run.logs_consumed / total : (run.cursor_epoch - start) / (end - start);
    const percent = Math.max(0, Math.min(100, fraction * 100));
    $("#progress-wrap").hidden = false;
    $("#replay-progress").value = percent;
    $("#progress-label").textContent = total > 0
      ? `${numberFormat.format(run.logs_consumed)} / ${numberFormat.format(total)} lignes`
      : `${Math.round(percent)} %`;
  }
  const logs = run.recent_logs ?? [];
  const firstRetained = run.logs_consumed - logs.length + 1;
  for (let number = Math.max(firstRetained, view.lastLogNumber + 1); number <= run.logs_consumed; number++) {
    appendLog(logs[number - firstRetained]);
    view.lastLogNumber = number;
  }
  $("#log-history-note").hidden = firstRetained <= 1;
  renderLogScores(logs, firstRetained);
  if (run.error) {
    setHealthError(run.error);
  }
  const finishing = run.state === "running" && run.logs_total > 0 && run.logs_consumed === run.logs_total;
  setRunStatus(run.state, run.error ? `Erreur : ${run.error}` :
    finishing ? "Toutes les lignes ont été traitées. Calcul des dernières décisions en cours." : stateCopy[run.state]);
  renderChart();
  if(run.source==="bgl-continuous") {
    setText("#run-mode","Rejeu historique · cohorte 5 %");
    setText("#prediction-heading","Règle par emplacement · historique");
    setText("#score-explanation","Tous les événements sont comptés. Seules les fenêtres admissibles de la cohorte sont évaluées.");
    setText("#observed-alarms-label","Épisodes annotés de la cohorte");
    if(run.continuous) setText("#observed-alarms",String(run.continuous.quality.overall.episodes || 0));
    if(run.state==="stopped") setRunStatus("stopped","Rejeu en pause. Reprise au dernier point validé.");
    if(run.state==="completed") setRunStatus("completed","Rejeu terminé.");
    updateControls();
  }
}

function renderMode(run) {
  const monitor = run?.mode === "monitor";
  const mode = $("#run-mode");
  mode.hidden = !run;
  setText("#run-mode", monitor ? "Surveillance BGL" : run?.mode === "full" ?
    "Modèles + agents Qwen" : "Modèles seuls");
  for (const node of document.querySelectorAll("[data-comparison-only]")) {
    node.toggleAttribute("hidden", monitor);
  }
  setText("#prediction-heading", monitor ? "Surveillance en direct" : "Prédiction en direct");
  setText("#scores-heading", monitor ? "Résultats de la règle" : "Résultats des modèles");
  setText("#score-explanation", monitor ?
    "La règle compte les logs de sévérité sur les 30 minutes précédant la décision. Chaque ligne affiche la première décision après sa réception." :
    "Chaque minute, les variantes utilisent les 30 dernières minutes de logs pour chercher les signes " +
    "d’une alerte BGL dans les 10 minutes suivantes. Chaque ligne affiche la première décision calculée " +
    "après sa réception : plusieurs lignes peuvent donc partager les mêmes scores.");
}

function setText(selector, text) {
  const node = $(selector);
  if (node.textContent !== text) node.textContent = text;
}

const timingNames = {
  advance: "Alerte anticipée", imminent: "Alerte imminente", late: "Détection tardive",
  pending: "En observation", unmatched: "Sans épisode associé", incomplete: "Observation incomplète",
};

function renderWarningTiming(report) {
  const counts = report?.counts;
  setText("#timing-totals", counts ? `Avertissements anticipés : ${counts.advance} · ` +
    `Imminents : ${counts.imminent} · Tardifs : ${counts.late}.` : "En attente des avertissements.");
  setText("#timing-episodes", report ? `${report.detected} / ${report.observed} épisodes observés signalés ` +
    `(chaque épisode compte une fois). Sans épisode : ${counts.unmatched} · ` +
    `En observation : ${counts.pending} · Observation incomplète : ${counts.incomplete}.` : "");
  const modelList = $("#timing-by-model");
  const text = Object.entries(report?.by_variant ?? {}).map(([variant, data]) => {
    const name = variantNames[variant] ?? (variant === "qwen" ? "Qwen" : "Modèle V3");
    const volume = data.counts;
    return `${name} · Avertissements : anticipés ${volume.advance}, imminents ${volume.imminent}, ` +
      `tardifs ${volume.late}. Épisodes : signalés ${data.detected}, manqués ${data.missed}, ` +
      `non résolus : ${data.unresolved}.`;
  });
  if (text.length !== modelList.children.length ||
      text.some((line, i) => modelList.children[i].textContent !== line)) {
    modelList.replaceChildren(...text.map(line => element("li", "", line)));
  }
  const list = $("#timing-items");
  const nodes = (report?.recent ?? []).map(item => {
    const name = variantNames[item.variant] ?? (item.variant === "qwen" ? "Qwen" : "Modèle V3");
    const row = element("li", "reference-item");
    const badge = element("strong", "outcome-tag", timingNames[item.tag]);
    badge.dataset.timing = item.tag;
    row.append(badge);
    const delay = item.lead_seconds;
    const timing = delay === 0 ? "au début de l’épisode" :
      `${Math.abs(delay)} s ${delay > 0 ? "avant" : "après"} le début`;
    row.append(document.createTextNode(` ${name} · Prévision : ${utc(item.tick)} → ${utc(item.forecast_end)}. ` +
      `Disponible à ${utc(item.published)}.` +
      (item.onset == null ? "" : ` Épisode observé : ${utc(item.onset)} (${timing}).`)));
    return row;
  });
  if (nodes.length !== list.children.length ||
      nodes.some((node, i) => node.textContent !== list.children[i].textContent)) list.replaceChildren(...nodes);
}

function renderReviewGroups(reviews) {
  const list = $("#review-groups");
  const groups = [];
  for (const review of reviews) {
    const key = review.evidence_ids?.length ? JSON.stringify(review.evidence_ids) : null;
    const previous = groups.at(-1);
    if (key && previous?.key === key) {
      previous.last = review.timestamp;
      previous.count += 1;
    } else {
      groups.push({key, first: review.timestamp, last: review.timestamp, count: 1});
    }
  }
  const text = groups.length ? groups.reverse().map(({first, last, count}) => count === 1
    ? `${utc(first)} · 1 demande`
    : `${utc(first)} → ${utc(last)} · ${count} demandes (${count - 1} répétées)`)
    : ["Aucune demande de vérification."];
  if (text.length !== list.children.length ||
      text.some((line, index) => list.children[index].textContent !== line)) {
    list.replaceChildren(...text.map((line) => element("li", "", line)));
  }
}

const qwenStates = {
  waiting: "En attente d’une fenêtre de logs.",
  running: "Analyse locale en cours.",
  unavailable: "Analyse indisponible. Le rejeu des modèles continue.",
  timeout: "Ollama n’a pas répondu dans le délai technique.",
  invalid: "Réponse Qwen rejetée : format ou preuves non valides.",
  stopped: "Analyse arrêtée.",
  valid: "Décision expérimentale disponible.",
  historical: "Dernière décision conservée pour consultation.",
};
const qwenDecisions = {warn: "Alerte suggérée", no_warning: "Pas d’alerte suggérée", abstain: "Abstention"};
const qwenExpired = " · horizon du rejeu dépassé";
const qwenRejections = {
  schema: "format non conforme", duplicate_id: "citation répétée", unknown_id: "ligne inconnue",
  not_ranked: "ligne absente du classement", missing_evidence: "avertissement sans citation",
};

function qwenResultLabel(item) {
  const label = qwenDecisions[item?.decision] ?? qwenStates[item?.status];
  const reason = qwenRejections[item?.rejection];
  if (!reason) return label;
  return `Réponse rejetée (${item.stage === "rank" ? "classement" : "décision"}) : ${reason}.`;
}

function renderQwen(run) {
  const full = run?.mode === "full";
  const shadow = full ? run.qwen_shadow : null;
  const counts = shadow?.counters;
  let status = qwenStates[shadow?.status] ?? qwenStates.waiting;
  if (shadow?.busy && run.state === "completed") status = "Rejeu terminé. Qwen traite encore les fenêtres en attente.";
  else if (shadow?.status === "invalid" && shadow.latest) status = qwenResultLabel(shadow.latest) ?? status;
  setText("#qwen-status", full ? status : "Qwen non lancé.");
  $("#qwen-timing-note").hidden = !full;
  $("#qwen-activity").hidden = !counts;
  if (counts) {
    const total = run.logs_total ?? counts.lines_queued;
    const progress = counts.lines_analyzed == null ? "" :
      `Lignes traitées par la file : ${counts.lines_analyzed} / ${total} · Avec réponse validée : ${counts.lines_validated} · `;
    const queue = shadow.pending == null ? `Remplacées : ${counts.coalesced ?? 0}` : `En attente : ${shadow.pending}`;
    setText("#qwen-activity", `${progress}Fenêtres : ${counts.completed + counts.failed} / ${counts.scheduled} traitées · ` +
      `${queue} · Hors horizon : ${counts.expired} · Échecs : ${counts.failed} · Annulées : ${counts.cancelled}.`);
  }
  const result = shadow?.current ?? shadow?.last_valid;
  $("#qwen-result").hidden = !result || result.run_id !== run?.run_id;
  if (result && !$("#qwen-result").hidden) {
    const timing = result.late ? qwenExpired : result.after_replay ? " · après le rejeu" :
      shadow.current ? "" : " · historique";
    const label = shadow.current ? "" : "Dernière réponse validée : ";
    setText("#qwen-decision", `${label}${qwenDecisions[result.decision]} · ${utc(result.tick)} · ${latencyFormat.format(result.seconds)} s${timing}`);
    setText("#qwen-explanation", result.reason);
    const lines = result.evidence.map((line) => `${line.event_id} · ${line.level} · ${line.message}`);
    const evidence = $("#qwen-evidence");
    if (lines.length !== evidence.children.length ||
        lines.some((line, index) => evidence.children[index].textContent !== line)) {
      evidence.replaceChildren(...lines.map((line) => element("li", "", line)));
    }
  }
  const history = (shadow?.history ?? []).filter((item) => item.run_id === run?.run_id);
  $("#qwen-history").hidden = history.length === 0;
  const items = $("#qwen-history-items");
  const lines = history.toReversed().map((item) => {
    const decision = qwenResultLabel(item) ?? item.status;
    return `${utc(item.tick)} · ${decision} · ${latencyFormat.format(item.seconds)} s${item.late ? qwenExpired : ""}`;
  });
  if (lines.length !== items.children.length ||
      lines.some((line, index) => items.children[index].textContent !== line)) {
    items.replaceChildren(...lines.map((line) => element("li", "", line)));
  }
}

function appendLog(data) {
  const feed = $("#log-feed");
  const region = feed.parentElement;
  const follow = region.scrollHeight - region.clientHeight - region.scrollTop < 24;
  const empty = $("#log-empty");
  if (empty) empty.remove();
  const row = element("li", "log-row");
  const time = element("time", "log-time", dateTimeFormat.format(new Date(data.timestamp * 1000)));
  time.dateTime = new Date(data.timestamp * 1000).toISOString();
  const level = element("span", "log-level", data.level);
  level.dataset.severity = data.severity;
  const message = element("span", "log-message");
  message.append(element("span", "log-component", data.component));
  message.append(document.createTextNode(data.message || "(message vide)"));
  row.append(time, level, message);
  feed.append(row);
  view.renderedLogs += 1;
  while (view.renderedLogs > 200) {
    feed.firstElementChild?.remove();
    view.renderedLogs -= 1;
    $("#log-history-note").hidden = false;
  }
  if (follow) region.scrollTop = region.scrollHeight;
}

function formatModelValue(value, variant) {
  if (!Number.isFinite(value)) return "—";
  if (variant === "rule" && Number.isInteger(value)) return numberFormat.format(value);
  return (value !== 0 && Math.abs(value) < 0.0001 ? smallScoreFormat : scoreFormat).format(value);
}

function createLogScoreRow(log, key, state) {
  const row = element("tr");
  row.dataset.eventId = key;
  row.dataset.scoreState = state;
  const time = element("time", "log-time", utc(log.timestamp));
  time.dateTime = new Date(log.timestamp * 1000).toISOString();
  appendCell(row).append(time);
  const level = element("span", "log-level", log.level);
  level.dataset.severity = log.severity;
  appendCell(row).append(level);
  appendCell(row, log.message || "(message vide)", "score-message");
  const decision = log.decision;
  appendCell(row, state === "scored" ? utc(decision.timestamp) : logScoreStates[state], "numeric");
  const monitor = view.run?.mode === "monitor";
  for (const name of monitor ? ["rule"] : variants) {
    appendCell(row, formatModelValue(decision?.scores?.[name], name), "numeric");
    appendCell(row, formatModelValue(decision?.thresholds?.[name], name), "numeric");
  }
  if (!monitor) {
    const experimental = decision?.experimental_prediction;
    appendCell(row, formatModelValue(experimental?.score), "numeric experimental-column");
    appendCell(row, experimental?.threshold === null ? "Désactivé" : formatModelValue(experimental?.threshold),
      "numeric experimental-column");
  }
  return row;
}

function renderLogScores(logs, firstRetained = 1) {
  const body = $("#score-body");
  $("#score-region").hidden = logs.length === 0;
  $("#score-empty").hidden = logs.length > 0;
  $("#score-history-note").hidden = firstRetained <= 1;
  body.closest("table").toggleAttribute("data-experimental",
    logs.some((log) => Number.isFinite(log.decision?.experimental_prediction?.score)));
  const existing = new Map(Array.from(body.rows, (row) => [row.dataset.eventId, row]));
  const rows = logs.map((log, index) => {
    const key = log.event_id ?? String(firstRetained + index);
    const state = log.score_state ?? "unscored";
    const row = existing.get(key);
    return row?.dataset.scoreState === state ? row : createLogScoreRow(log, key, state);
  });
  if (rows.length !== body.rows.length || rows.some((row, index) => row !== body.rows[index])) {
    body.replaceChildren(...rows);
  }
}

function addWarning(warning) {
  view.warnings.push(warning);
  if (view.warnings.length > 150) view.warnings.shift();
  const row = element("div", "warning-item");
  row.append(element("strong", "", variantNames[warning.variant]));
  row.append(document.createTextNode(`${utc(warning.timestamp)} · ${formatModelValue(warning.score, warning.variant)}`));
  const list = $("#warning-list");
  list.querySelector(".panel-note")?.remove();
  list.prepend(row);
  if (list.children.length > 6) list.lastElementChild.remove();
}

function revealReference(reference) {
  const existing = view.references.findIndex((item) => item.reference_id === reference.reference_id);
  if (existing >= 0) view.references[existing] = reference;
  else view.references.push(reference);
  $("#reference-empty").hidden = view.references.length > 0;
  renderReferences();
}

function updateReferenceOutcome(data) {
  const reference = view.references.find((item) => item.reference_id === data.reference_id);
  if (!reference) return;
  reference.outcomes[data.variant] = data.outcome;
  renderReferences();
}

function renderReferences() {
  const list = $("#reference-items");
  list.replaceChildren();
  $("#reference-empty").hidden = view.references.length > 0;
  for (const reference of view.references) {
    const row = element("li", "reference-item");
    const details = element(
      "span",
      "",
      `${utc(reference.start)} · ${reference.location}${reference.covered_30m ? " · fenêtre 30 min couverte" : ""}`
    );
    const outcomes = element("span", "reference-outcomes");
    for (const name of Object.keys(reference.outcomes)) {
      const tag = element(
        "span",
        "outcome-tag",
        `${variantNames[name]} : ${outcomeNames[reference.outcomes[name]] || reference.outcomes[name]}`
      );
      outcomes.append(tag);
    }
    row.append(details, outcomes);
    list.append(row);
  }
}

function svgNode(tag, attributes, text) {
  const node = document.createElementNS("http://www.w3.org/2000/svg", tag);
  for (const [key, value] of Object.entries(attributes || {})) node.setAttribute(key, String(value));
  if (text !== undefined) node.textContent = text;
  return node;
}

function formatCoefficient(value) {
  return value === null ? "—" : coefficientFormat.format(value);
}

function bindChartHover(svg, series, cursor, x, {left, right, top, bottom}) {
  const tooltip = $("#chart-tooltip");
  const samples = series[0].points.map(({timestamp}) => ({timestamp, position: x(timestamp)}));

  const hide = () => {
    tooltip.hidden = true;
    cursor.setAttribute("hidden", "");
  };

  const update = () => {
    if (!view.chartPointer) return hide();
    const rect = svg.getBoundingClientRect();
    const plotX = view.chartPointer.x - rect.left;
    const plotY = view.chartPointer.y - rect.top;
    const hitPadding = 8;
    if (plotX < left - hitPadding || plotX > right + hitPadding ||
        plotY < top - hitPadding || plotY > bottom + hitPadding) return hide();

    const nearest = samples.reduce((best, sample, index) =>
      Math.abs(sample.position - plotX) < Math.abs(samples[best].position - plotX) ? index : best, 0);
    const {timestamp, position} = samples[nearest];
    const neighbor = samples[nearest + (plotX < position ? -1 : 1)];
    // Snap to an actual minute without filling quiet gaps with invented readings.
    if (Math.abs(position - plotX) > hitPadding &&
        (!neighbor || Math.abs(neighbor.timestamp - timestamp) !== 60)) return hide();

    tooltip.replaceChildren(element("strong", "", utc(timestamp)), ...series.map(({name, points}) => {
      const row = element("div", "chart-tooltip-row");
      row.append(element("span", "", variantNames[name]),
        element("strong", "numeric", formatCoefficient(points[nearest].value)));
      return row;
    }));
    tooltip.toggleAttribute("data-right", plotX < rect.width / 2);
    tooltip.toggleAttribute("data-top", plotY > rect.height / 2);
    tooltip.hidden = false;
    cursor.setAttribute("x1", position);
    cursor.setAttribute("x2", position);
    cursor.removeAttribute("hidden");
  };

  svg.onpointermove = (event) => {
    if (event.pointerType === "touch") return;
    view.chartPointer = {x: event.clientX, y: event.clientY};
    update();
  };
  svg.onpointerleave = () => {
    view.chartPointer = null;
    hide();
  };
  update();
}

function renderChart() {
  const svg = $("#score-chart");
  if (!svg.closest("details").open) {
    view.chartPointer = null;
    return;
  }
  const width = Math.round(svg.parentElement.clientWidth);
  if (!width) return;
  svg.replaceChildren();
  const run = view.run;
  const timeline = run?.timeline ?? [];
  const caption = $("#chart-text-summary");
  const hasData = timeline.length > 0;
  svg.toggleAttribute("hidden", !hasData);
  $("#chart-empty").hidden = hasData;
  if (!hasData) {
    $("#chart-tooltip").hidden = true;
    svg.onpointermove = null;
    svg.onpointerleave = null;
    caption.textContent = "Aucune décision pour le moment.";
    let message = "Vérification de la disponibilité du rejeu…";
    if (run) {
      message = activeStates.has(run.state)
        ? "En attente du premier calcul sur les logs consommés."
        : "Ce rejeu n’a produit aucun score.";
    } else if (replayAvailable()) {
      message = "Choisissez un mode de test pour afficher les scores du rejeu.";
    } else if (!$("#health-error").hidden) {
      message = "Les scores seront disponibles lorsque le rejeu pourra démarrer.";
    }
    $("#chart-empty").textContent = message;
    return;
  }

  const left = 35;
  const right = width - 16;
  const top = 18;
  const bottom = 181;
  const first = timeline[0].timestamp;
  const last = timeline.at(-1);
  const padding = first === last.timestamp ? 60 : 0;
  const start = first - padding;
  const end = last.timestamp + padding;
  const inRange = (timestamp) => start <= timestamp && timestamp <= end;
  const references = (run.references ?? []).filter((reference) => inRange(reference.start));
  const ratio = (score, threshold) => {
    const value = score / threshold;
    return Number.isFinite(score) && Number.isFinite(threshold) && threshold > 0 && Number.isFinite(value)
      ? value : null;
  };
  const series = (run.mode === "monitor" ? ["rule"] : variants).map((name) => ({
    name,
    points: timeline.map((item) => ({
      timestamp: item.timestamp,
      value: ratio(item.scores[name], item.thresholds[name]),
    })),
  }));
  const warnings = view.warnings
    .filter((item) => inRange(item.timestamp))
    .map((item) => ({ ...item, value: ratio(item.score, item.threshold) }));
  const values = [...series.flatMap(({points}) => points), ...warnings].map(({value}) => value ?? 0);
  const ceiling = Math.max(2, Math.ceil(Math.max(...values)));
  const x = (timestamp) => left + (timestamp - start) / (end - start) * (right - left);
  const y = (value) => bottom - value / ceiling * (bottom - top);
  svg.setAttribute("viewBox", `0 0 ${width} 212`);

  for (const tick of [0, 1, ceiling]) {
    const position = y(tick);
    svg.append(svgNode("line", { x1: left, x2: right, y1: position, y2: position,
      class: tick === 1 ? "chart-threshold" : "chart-grid" }));
    svg.append(svgNode("text", { x: left - 6, y: position + 4, "text-anchor": "end",
      class: tick === 1 ? "chart-axis-label threshold" : "chart-axis-label" }, formatCoefficient(tick)));
  }
  const timeMarks = width < 600 ? [0, 1] : [0, 0.25, 0.5, 0.75, 1];
  for (const fraction of timeMarks) {
    const time = start + fraction * (end - start);
    svg.append(svgNode("text", { x: x(time), y: 202,
      "text-anchor": fraction === 0 ? "start" : fraction === 1 ? "end" : "middle",
      class: "chart-axis-label" }, (end - start >= 86400 ? chartDateFormat : timeFormat).format(new Date(time * 1000))));
  }

  for (const reference of references) {
    const position = x(reference.start);
    svg.append(svgNode("line", { x1: position, x2: position, y1: top, y2: bottom, class: "chart-reference" }));
  }
  for (const {name, points} of series) {
    const group = svgNode("g", { class: `series-${name}` });
    const commands = [];
    for (const point of points) {
      if (point.value === null) continue;
      const operation = commands.length ? "L" : "M";
      commands.push(`${operation} ${x(point.timestamp)} ${y(point.value)}`);
      group.append(svgNode("circle", { cx: x(point.timestamp), cy: y(point.value), r: 1.6, class: "chart-point" }));
    }
    group.prepend(svgNode("path", { d: commands.join(" "), class: "chart-path" }));
    svg.append(group);
  }
  for (const warning of warnings) {
    if (warning.value === null) continue;
    svg.append(svgNode("path", { d: `M ${x(warning.timestamp)} ${y(warning.value) - 6} l 5 10 h -10 z`,
      class: "chart-warning" }));
  }

  const cursor = svgNode("line", {y1: top, y2: bottom, class: "chart-cursor", hidden: ""});
  svg.append(cursor);
  bindChartHover(svg, series, cursor, x, {left, right, top, bottom});
  const latestRatios = series.map(({name, points}) =>
    `${variantNames[name]} ${formatCoefficient(points.at(-1).value)}`).join(" · ");
  caption.textContent = `Du ${utc(start)} au ${utc(end)}. Dernier calcul (score ÷ seuil, arrondi) : ${latestRatios}. ` +
    `Alertes BGL sur cette période : ${numberFormat.format(references.length)}.`;
}

function processEvent(event) {
  view.after = Math.max(view.after, event.seq);
  const data = event.data || {};
  if (event.type === "simulated_warning") {
    addWarning(data);
  } else if (event.type === "reference") {
    revealReference(data);
  } else if (event.type === "reference_outcome") {
    updateReferenceOutcome(data);
  }
}

async function syncEvents(runId, snapshot) {
  const path = `/api/runs/${encodeURIComponent(runId)}/events`;
  const previousWarning = view.warnings.at(-1);
  let resynced = false;
  while (view.runId === runId) {
    const page = await requestJson(`${path}?after=${view.after}&limit=200`);
    if (view.runId !== runId) return;
    if (page.resync_required) {
      clearRunView();
      updateRunSnapshot(snapshot);
      view.references = structuredClone(snapshot.references);
      view.after = page.oldest_seq - 1;
      resynced = true;
      continue;
    }
    for (const event of page.events) processEvent(event);
    if (!page.events.length || view.after >= page.latest_seq) break;
  }
  if (resynced) {
    // A newer outcome event may have arrived after the snapshot was taken.
    const references = new Map(snapshot.references.map((reference) => [reference.reference_id, reference]));
    for (const reference of view.references) references.set(reference.reference_id, reference);
    view.references = [...references.values()];
    renderReferences();
    setAnnouncement("Flux resynchronisé après expiration des événements anciens.");
  }
  if (view.warnings.at(-1) !== previousWarning) renderChart();
}

async function poll() {
  if (view.polling || !view.runId) return;
  window.clearTimeout(view.pollTimer);
  const runId = view.runId;
  let needsRetry = false;
  view.polling = true;
  try {
    const run = await requestJson(`/api/runs/${encodeURIComponent(runId)}`);
    if (view.runId === runId) {
      setHealthError("");
      updateRunSnapshot(run);
      await syncEvents(runId, run);
    }
  } catch (error) {
    if (view.runId !== runId) return;
    if (error.status === 404) {
      try {
        const {run} = await requestJson("/api/runs/current");
        if (view.runId !== runId) return;
        bindCurrentRun(run?.run_id === runId ? null : run);
        if (!view.run) setRunStatus("idle", "Le rejeu précédent n’est plus disponible. Choisissez un mode de test pour recommencer.");
      } catch (lookupError) {
        if (view.runId !== runId) return;
        bindCurrentRun(null);
        setHealthError(`État du rejeu indisponible : ${lookupError.message}`, true);
      }
    } else {
      setHealthError(`Connexion au rejeu interrompue : ${error.message}`);
      needsRetry = activeStates.has(view.run?.state) || view.run?.qwen_shadow?.busy;
    }
  } finally {
    view.polling = false;
    if (view.runId && (view.runId !== runId || activeStates.has(view.run?.state) ||
        view.run?.qwen_shadow?.busy || needsRetry)) {
      view.pollTimer = window.setTimeout(poll, 750);
    }
  }
}

function bindCurrentRun(run) {
  if (!run) {
    view.runId = null;
    view.run = null;
    clearRunView();
    renderChart();
    setRunStatus("idle", replayAvailable() ? stateCopy.idle : "Rejeu indisponible.");
    return;
  }
  if (view.runId !== run.run_id) {
    clearRunView();
    view.runId = run.run_id;
    $("#log-source").value = run.source ?? "bgl";
    if (run.source === "synthetic") $("#synthetic-scenario").value = run.scenario;
  }
  updateRunSnapshot(run);
}

async function boot() {
  setRunStatus("idle", "Vérification du broker, du modèle V1 et du scénario.");
  const [healthResult, benchmarkResult, currentResult, inventory] = await Promise.allSettled([
    refreshHealth(),
    loadBenchmark(),
    requestJson("/api/runs/current"),
    requestJson("/api/continuous"),
  ]);
  view.inventory=inventory.value || {error:"Inventaire BGL inaccessible."};
  if(!view.inventory.ready && !currentResult.value?.run) $("#log-source").value="bgl";
  if (currentResult.status === "fulfilled") bindCurrentRun(currentResult.value.run);
  else setHealthError(`État de la simulation indisponible : ${currentResult.reason.message}`);
  if (healthResult.status === "rejected") setHealthError(healthResult.reason.message);
  if (benchmarkResult.status === "rejected") renderBenchmarkError(benchmarkResult.reason.message);
  view.booting = false;
  updateControls();
  poll();
}

async function startReplay(mode) {
  setHealthError("");
  view.starting = true;
  updateControls();
  try {
    const source = $("#log-source").value;
    const payload = source === "bgl" ? {mode} : {mode, source};
    if(source==="bgl-continuous") payload.rate=Number($("#rate").value);
    if (source === "synthetic") payload.scenario = $("#synthetic-scenario").value;
    const run = await requestJson("/api/runs", {
      method: "POST",
      body: JSON.stringify(payload),
    });
    if(source==="bgl-continuous") view.runId=null;
    bindCurrentRun(run);
    setAnnouncement("Nouvelle simulation demandée.");
    poll();
  } catch (error) {
    setAnnouncement(`Impossible de démarrer : ${error.message}`);
    await refreshHealth();
    if (view.health?.broker.ready) setHealthError(error.message);
  } finally {
    view.starting = false;
    updateControls();
  }
}

$("#simulate-button").addEventListener("click", () => startReplay("models"));
$("#monitor-button").addEventListener("click", () => startReplay("monitor"));
$("#simulate-full-button").addEventListener("click", () => startReplay("full"));
$("#log-source").addEventListener("change", updateControls);
$("#rewind").addEventListener("click",async()=>{
  if(!window.confirm("Effacer le point de reprise historique et revenir au début ?")) return;
  try {
    await requestJson("/api/continuous/reset",{method:"POST",body:JSON.stringify({confirm:"rewind"})});
    if(view.run?.source==="bgl-continuous") bindCurrentRun(null);
    view.inventory=await requestJson("/api/continuous");
    updateControls();
  } catch(error) {setHealthError(error.message);}
});

$("#stop-button").addEventListener("click", async () => {
  const runId = view.runId;
  if (!runId) return;
  view.stopping = true;
  updateControls();
  try {
    await requestJson(`/api/runs/${encodeURIComponent(runId)}/stop`, {
      method: "POST",
      body: JSON.stringify({}),
    });
    if (view.runId === runId) {
      view.run.stop_requested = true;
      setAnnouncement("Arrêt demandé.");
    }
  } catch (error) {
    if (view.runId === runId && (activeStates.has(view.run?.state) || view.run?.qwen_shadow?.busy)) {
      setHealthError(`L’arrêt n’a pas abouti : ${error.message}`);
    }
  } finally {
    view.stopping = false;
    updateControls();
  }
});

$("#retry-health").addEventListener("click", async (event) => {
  const button = event.currentTarget;
  button.disabled = true;
  try {
    await refreshHealth();
    if (view.health?.can_simulate && !$("#simulate-button").disabled) $("#simulate-button").focus();
  } finally {
    button.disabled = false;
  }
});

new ResizeObserver(renderChart).observe($(".chart-region"));
$(".timeline-panel").addEventListener("toggle", renderChart);
clearRunView();
boot();

const lab = { summary: null, run: null, timer: null, generation: 0 };
const cases = {
  adverse: "Blocage observé",
  benign: "Charge sans blocage",
  positive: "Intervention précoce",
  scripted_available: "Test · réserve disponible",
  scripted_unavailable: "Test · réserve indisponible",
};
const dispositions = {
  observe: "Observation", request_reserve: "Demande de réserve",
  release_reserve: "Libération", escalate_review: "Vérification demandée",
  scheduled: "Démarrage prévu à +30 s", rejected: "Refus", released: "Réserve libérée",
  review: "Vérification", observation_only: "Refus : observation seule",
  no_pressure: "File sans pression", no_fresh_alert: "Aucune alerte valide",
  backlog_pressure: "File sous pression", lease_active: "Réserve active",
  two_empty_ticks: "File vide à deux reprises", still_pending: "Attente persistante",
  abstain: "Mesures insuffisantes", overlap: "Réserve déjà engagée",
  spacing: "Délai entre activations", limit: "Limite atteinte",
};

function labSource() {
  const scripted = $("#lab-case").value.startsWith("scripted_");
  setText("#lab-start", scripted ? "Lire le test enregistré" : "Simuler la paire");
  setText("#lab-source", scripted
    ? "Test scénarisé enregistré · alerte imposée. Illustration technique exclue de l’évaluation."
    : "Nouvelle simulation vérifiée contre la trace publiée, puis affichage accéléré. Avancez dans le temps après la lecture.");
}

function labPlot(arm, rows, peak, span) {
  const svg = $(`#lab-${arm}`);
  const current = rows.at(-1)[arm];
  const points = rows.map(r => `${500*r.t/span},${102-98*r[arm].pending/peak}`).join(" ");
  const line = document.createElementNS("http://www.w3.org/2000/svg", "polyline");
  line.setAttribute("points", points);
  line.setAttribute("fill", "none");
  line.setAttribute("stroke", "currentColor");
  line.setAttribute("stroke-width", "3");
  svg.replaceChildren(line);
  const text = `En attente : ${current.pending} · Terminées : ${current.completed} · Blocages confirmés : ${current.stalls}`;
  setText(`#lab-${arm}-text`, text);
  svg.setAttribute("aria-label", `${text}. Maximum en attente : ${Math.max(...rows.map(r => r[arm].pending))}.`);
}

function labFrame() {
  const run = lab.run;
  const rows = run.frames.slice(0, Number($("#lab-time").value)+1);
  const {t, feedback: f} = rows.at(-1);
  const span = run.source === "recomputed" ? 5400 : 1800;
  const peak = Math.max(1, ...rows.flatMap(r => [r.passive.pending, r.feedback.pending]));
  setText("#lab-minute", `${t/60} / ${span/60}`);
  for (const arm of ["passive", "feedback"]) labPlot(arm, rows, peak, span);
  setText("#lab-scale", `Échelle commune : 0 à ${peak} tâches en attente, de 0 à ${span/60} min.`);
  const blocked = run.source === "recomputed" && !lab.summary.efficacy_test;
  const score = blocked ? f.diagnostic : f.score;
  const trigger = blocked ? f.diagnostic_crossing : f.alert;
  setText("#lab-score", f.status !== "ready" ? "Mesures insuffisantes" :
    `${blocked ? "Diagnostic" : "Score"} : ${score == null ? "—" : scoreFormat.format(score)} · ${trigger ? "seuil atteint" : "sans signal"}`);
  setText("#lab-proposal", `${dispositions[f.proposal]} · ${dispositions[f.reason] ?? f.reason}${f.evidence === "missing" ? "" : ` (${f.evidence})`}`);
  setText("#lab-authority", blocked ? "Intervention refusée · détecteur non qualifié" :
    f.active != null ? `Active depuis ${f.active} s · fin au plus tard à ${f.active+300} s` : dispositions[f.decision] ?? f.decision);
  setText("#lab-cost", `${f.cost} s engagées`);
  const finished = run.state === "completed" && t === span;
  const outcomes = { both: "Blocage confirmé dans les deux files.", neither: "Aucun blocage confirmé dans les deux files.",
    early: "Activation avant le premier blocage de référence.", mitigated: "Blocage interrompu après son début.",
    induced: "Blocage apparu uniquement avec l’agent.", scripted_mechanics_only: "Résultat du test scénarisé uniquement." };
  setText("#lab-observer", finished ? outcomes[run.outcome] :
    run.state === "stopped" ? "Lecture arrêtée · résultat incomplet." : "Observation en cours à cette minute.");
  const events = run.events.filter(e => e.t <= t && ["activated", "released", "rejected", "scheduled", "review"].includes(e.event));
  $("#lab-events").replaceChildren(...events.map(e => {
    const label = e.event === "activated" ? `Réserve engagée · ${e.available ? "disponible" : "indisponible"}` :
      e.reason === "expired" ? "Fin de la réserve à échéance" : dispositions[e.event];
    return element("li", "", `${e.t} s · ${label}`);
  }));
}

function renderLab(run) {
  lab.run = run;
  const busy = activeStates.has(run?.state);
  const data = Boolean(run?.frames.length);
  $("#lab-start").disabled = busy || !$("#lab-case").value;
  $("#lab-case").disabled = busy;
  $("#lab-stop").disabled = !busy;
  $("#lab-data").hidden = !data;
  $("#lab-empty").hidden = data;
  setText("#lab-empty", busy ? "Préparation de la comparaison…" : "Choisissez une charge pour comparer les files d’attente.");
  setText("#lab-status", run?.state === "running" ? "LECTURE" : stateNames[run?.state ?? "idle"]);
  if (run) $("#lab-case").value = run.example;
  labSource();
  if (data) {
    const slider = $("#lab-time");
    slider.max = run.frames.length-1;
    slider.value = slider.max;
    slider.disabled = busy;
    labFrame();
  }
  if (run?.error) throw new Error(run.error);
}

async function syncLab(action = "poll") {
  const generation = ++lab.generation;
  clearTimeout(lab.timer);
  $("#lab-error").hidden = $("#lab-retry").hidden = true;
  try {
    if (action === "open") {
      setText("#lab-verdict", "Vérification des résultats…");
      const summary = await requestJson("/api/prevention/summary");
      if (generation !== lab.generation) return;
      lab.summary = summary;
      const d = summary.diagnostic;
      setText("#lab-verdict", summary.efficacy_test ? `Décision : ${summary.verdict}` : "Observation seule · efficacité non évaluée");
      setText("#lab-cohort", `${summary.runs} charges appariées · ${summary.groups.primary.runs} principales et ${summary.groups.shift.runs} à double pic · ${summary.groups.primary.reserve_s+summary.groups.shift.reserve_s} s de réserve pour l’agent.`);
      setText("#lab-method", d ? `Logistique : marge diagnostique au seuil ${scoreFormat.format(d.threshold)}. Sur le test à double pic, 1,07 notification non utile par jour dépasse le plafond de 1. Aucun détecteur autorisé.` : `Détecteur autorisé : ${summary.policy.method}.`);
      $("#lab-case").replaceChildren(...Object.keys(cases).filter(k => summary.examples[k]).map(k => new Option(cases[k], k)));
    }
    let run;
    if (action === "start" || action === "stop") {
      $("#lab-start").disabled = $("#lab-stop").disabled = $("#lab-case").disabled = true;
      const start = action === "start";
      run = await requestJson(`/api/prevention/runs${start ? "" : `/${lab.run.run_id}/stop`}`, {
        method:"POST", body:JSON.stringify(start ? {example:$("#lab-case").value} : {}),
      });
    } else {
      ({run} = await requestJson("/api/prevention/runs/current"));
    }
    if (generation !== lab.generation) return;
    renderLab(run);
    if (activeStates.has(run?.state)) lab.timer = setTimeout(() => syncLab(), 300);
  } catch (error) {
    if (generation !== lab.generation) return;
    setText("#lab-error", error.message);
    $("#lab-error").hidden = $("#lab-retry").hidden = false;
    $("#lab-start").disabled = $("#lab-case").disabled = true;
    $("#lab-data").hidden = true;
    if (action === "open") {
      setText("#lab-verdict", "Résultats indisponibles");
      setText("#lab-cohort", "");
      setText("#lab-method", "");
    }
    setText("#lab-status", "INDISPONIBLE");
  }
}

function routeLab() {
  const open = location.hash === "#prevention";
  $("main").classList.toggle("lab-open", open);
  $("#prevention").hidden = !open;
  if (open) {
    $("#lab-heading").focus();
    syncLab("open");
  } else {
    lab.generation++;
    clearTimeout(lab.timer);
    if (location.hash === "#main-content") $(".lab-link").focus();
    renderChart();
  }
}
$("#lab-case").addEventListener("change", () => renderLab(null));
$("#lab-time").addEventListener("input", labFrame);
$("#lab-start").addEventListener("click", () => syncLab("start"));
$("#lab-stop").addEventListener("click", () => syncLab("stop"));
$("#lab-retry").addEventListener("click", () => syncLab("open"));
window.addEventListener("hashchange", routeLab);
routeLab();
