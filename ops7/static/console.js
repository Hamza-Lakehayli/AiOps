"use strict";

const $ = id => document.getElementById(id);
const names = {
  fulfilment_delay: "Retards de traitement", checkout_errors: "Échecs de commande",
  checkout_latency: "Latence de commande", gateway: "Passerelle", orders: "Commandes",
  payments: "Paiements", fulfilment: "Traitement", reports: "Rapports",
  open: "Ouvert", acknowledged: "Pris en charge", investigating: "En analyse",
  monitoring: "Sous surveillance", resolved: "Résolu", confirmed: "Confirmé", recovered: "Rétabli",
  cold_start: "Préchauffage", ready: "Disponible", unavailable: "Indisponible", partial: "Partiel",
  stale: "Périmé", degraded: "Dégradation", recovering: "Rétablissement", healthy: "Sous le seuil",
  unknown: "Indéterminé", forecast: "Prévision", high: "Haute", medium: "Moyenne", advisory: "Conseil",
  initial: "Ouverture", reminder: "Rappel", expired: "Expiré", approved: "Approuvé",
  local_capacity: "Capacité locale insuffisante", dependency_slow: "Dépendance lente",
  change_related: "Changement récent, lien non établi", no_growth: "File stable",
  rising_queue: "Croissance de la file", payment_p95: "Paiement P95 (ms)", pool_usage: "Pool occupé",
  recent_change: "Changement récent (s)", disabled: "Désactivé", observation_only: "Observation seule",
  observe: "Observer", recommend: "Recommandation", automatic_lab: "Automatique en laboratoire",
  request_reserve: "Demander la réserve", escalate_review: "Vérification requise",
  foreign_target: "Service en lecture seule", not_qualified: "Détecteur non qualifié",
  no_authorized_forecast: "Aucune prévision autorisée", no_evidence: "Mesures absentes",
  no_backlog: "Aucune attente", dependency_veto: "Dépendances dégradées ou non mesurées",
  uncertain_cause: "Cause incertaine", standby_unavailable: "Réserve indisponible",
  missing_evidence: "Étude absente", invalid_evidence: "Étude non vérifiée",
  detection_failed: "Détection non qualifiée", forecast_failed: "Prévision non qualifiée",
  live_delay_unverified: "Délai réel non validé", integrity_or_coverage: "Couverture insuffisante",
  requested: "En attente d’approbation", scheduled: "Planifiée", active: "Active", closed: "Clôturée",
  improved: "Amélioration observée", worse: "Dégradation observée", inconclusive: "Non concluant",
  no_improvement: "Aucune amélioration", released: "Libérée", activated: "Activée", refused: "Refus",
  viewer: "Lecture", operator: "Opérateur", approver: "Approbateur", admin: "Administration",
  owner: "Responsable", ok: "Succès", timeout: "Délai dépassé", error: "Erreur", declined: "Refus métier",
  "on-call": "Astreinte", detector: "Détecteur", predictor: "Prédicteur", controller: "Contrôleur",
  verifier: "Vérificateur", standby: "Réserve", reject: "Refus", stop: "Arrêt",
  two_empty: "File vide", restart: "Redémarrage", lost_contact: "Liaison interrompue",
  safety_stop: "Arrêt de sécurité", post_check: "Contrôle indépendant",
};
const label = key => names[key] ?? key ?? "—";
const format = new Intl.NumberFormat("fr-FR", {maximumFractionDigits: 2});
const num = value => value == null ? "—" : format.format(value);
const stamp = time => time == null ? "—" : new Date(time * 1000).toISOString().slice(11, 19);
const text = (id, value) => { if ($(id).textContent !== value) $(id).textContent = value; };
const node = (tag, value, cls = "") => {
  const el = document.createElement(tag);
  el.className = cls;
  el.textContent = value;
  return el;
};
let key = "", current = "overview", selected = null, timer, generation = 0;
let auditCursor = 0, nextCursor = 0, inboxKey = "", controlsKey = "", pending = false;
let activeCase, session;
const clock = () => Date.now()/1000;
const age = t => t == null ? "Aucune donnée" : `il y a ${Math.max(0,Math.floor(clock()-t))} s`;

async function request(path, body) {
  const response = await fetch(path, {
    method: body ? "POST" : "GET", cache: "no-store", redirect: "error",
    headers: {"Authorization":`Bearer ${key}`, ...(body ? {"Content-Type":"application/json"} : {})},
    body: body ? JSON.stringify(body) : undefined, signal: AbortSignal.timeout(8000),
  });
  if (!response.ok) {
    const error = new Error(({401:"Clé non reconnue.",403:"Opération non autorisée.",
      409:"La décision a changé ou cette action est refusée. Actualisez avant de poursuivre.",
      503:"Stockage indisponible."})[response.status] ?? `Service indisponible (${response.status}).`);
    error.status = response.status;
    throw error;
  }
  return response.json();
}

function showError(error) {
  $("problem").hidden = false;
  $("problem").querySelector("span").textContent = error.status ? error.message :
    "Connexion interrompue. Les dernières données ne sont plus à jour.";
  text("connection", "Données périmées");
  $("transition").disabled = true;
  $("controls").querySelectorAll("button").forEach(b => { b.disabled = true; });
  controlsKey = "";
}

function renderChart(rows, snap) {
  const svg = $("chart");
  const points = rows.filter(r => r.depth != null);
  const peak = Math.max(1, ...points.map(r => r.depth));
  const path = document.createElementNS("http://www.w3.org/2000/svg","path");
  let previous;
  path.setAttribute("d",points.map(p => {
    const cmd = p.tick-previous === 5 ? "L" : "M";
    previous = p.tick;
    return `${cmd}${620*(p.tick-snap.tick+600)/600} ${120-p.depth/peak*116}`;
  }).join(" "));
  svg.replaceChildren(path);
  const caption = points.length ?
    `${stamp(points[0].tick)} – ${stamp(points.at(-1).tick)} UTC · Maximum : ${num(Math.max(...points.map(r => r.depth)))} en attente` :
    "Historique de la file indisponible.";
  text("range",caption);
  svg.setAttribute("aria-label",caption);
  text("queue",`${num(snap?.depth)} en attente`);
  const f = snap?.forecast;
  text("forecast",`Plus ancienne : ${num(snap?.age)} s · ` + (f ?
    `${f.diagnostic ? "Diagnostic seul" : f.warning ? "Avertissement" : "Prévision"} à 5–10 min · ${f.method} : ${num(f.value)} (seuil ${num(f.threshold)})` :
    "Prévision à 5–10 min indisponible."));
}

function renderHealth(info, health) {
  const s = info.snapshot;
  const stale = !s || clock()-s.tick > 10;
  text("connection", !s ? "Initialisation des mesures" : stale ? "Mesures périmées" : health.degraded ? "Collecte dégradée" : "Collecte active");
  text("clock",`Dernier calcul : ${stamp(s?.tick)} UTC`);
  text("context",info.context === "fixture" ? "Données de test" : "Laboratoire en direct");
  text("scope",`${info.scope} · ${label(info.role)}`);
  text("mode",info.disabled ? "Interventions bloquées" : info.mode === "observe" ? "Observation seule" : label(info.mode));
  $("disable").hidden = info.role !== "admin" || info.disabled;
  const definitions = [["checkout_errors","2 %","60 s"],["checkout_latency","1 000 ms","60 s"],["fulfilment_delay","5 %","5 min"]];
  $("objectives").replaceChildren(...definitions.map(([family,limit,width]) => {
    const d = s?.decisions.find(item => item.family === family);
    const unit = family === "checkout_latency" ? "ms" : "%";
    const article = node("article","");
    const value = d?.value == null ? "—" : num(d.value*(unit === "%" ? 100 : 1));
    const metric = node("div",value,"value");
    metric.append(node("small",` ${unit} / seuil ${limit}`));
    const service = family === "fulfilment_delay" ? "fulfilment" : "gateway";
    const status = !s ? "Initialisation" : stale ? "Périmé" : d?.value == null ?
      s.quality[service] === "cold_start" ? "Préchauffage" : "Données insuffisantes" : label(d.state);
    article.append(node("h3",label(family)),metric,node("p",`${status} · ${num(d?.count)} observations / ${width}`,
      d?.state === "confirmed" ? "hint critical" : "hint"));
    return article;
  }));
  renderChart(info.recent,s);
  $("services").replaceChildren(...info.services.map(service => {
    const item = node("li",label(service.service));
    const quality = service.last_received == null ? null :
      clock()-service.last_received > 10 ? "stale" : s?.quality[service.service];
    item.append(node("span", `${quality ? label(quality)+" · " : ""}${age(service.last_received)}`, "hint"));
    return item;
  }));
  text("delivery",`${health.pending} en attente · retard ${num(health.oldest_s)} s · ${health.rejected} rejets`);
  const change = info.last_change;
  text("last-change", change ?
    `Dernier changement : ${label(change.service)} ${change.version} · ${change.at.slice(0,19).replace("T"," ")} UTC` :
    "Aucun changement enregistré.");
  $("traces").replaceChildren(...info.traces.map(t => {
    const tr = node("tr","");
    const cells = [t.at.slice(11,19),label(t.service),t.operation,t.trace_id?.slice(0,12) ?? t.version,
      t.duration_ms == null ? "—" : `${num(t.duration_ms)} ms`,t.version ? "Déploiement" : label(t.result)];
    tr.append(...cells.map(value => node("td",value)));
    return tr;
  }));
  $("trace-empty").hidden = Boolean(info.traces.length);
  text("advisor",`Conseiller Qwen : ${!s || s.advisor === "disabled" ? "désactivé" : "consultatif · "+(s.advisor.valid || 0)+" avis validés"} · Aucun droit d’exécution.`);
}

function renderInbox(items) {
  text("count",String(items.filter(i => i.state !== "resolved").length));
  const filter = $("filter").value;
  const rows = items.filter(i => filter === "all" || (filter === "resolved") === (i.state === "resolved"));
  if (!rows.some(i => i.id === selected)) selected = rows[0]?.id ?? null;
  activeCase = rows.find(i => i.id === selected);
  const signature = JSON.stringify([selected,filter,rows.map(i => [i.id,i.revision])]);
  if (signature !== inboxKey) {
    inboxKey = signature;
    const focus = document.activeElement?.dataset.case;
    const buttons = rows.map(i => {
      const b = node("button",label(i.family));
      b.dataset.case = i.id;
      b.setAttribute("aria-pressed",String(i.id === selected));
      b.append(node("span",`${label(i.severity)} · ${label(i.state)} · ${stamp(i.opened)} UTC`, "hint"));
      b.addEventListener("click",() => { selected = i.id; sync(); });
      return b;
    });
    $("inbox").replaceChildren(...(buttons.length ? buttons : [node("p","Aucun incident dans cette vue.","hint")]));
    buttons.find(b => b.dataset.case === focus)?.focus({preventScroll:true});
  }
  $("detail").hidden = !activeCase;
  text("case-title",activeCase ? label(activeCase.family) : "Aucun incident sélectionné");
  text("case-meta",activeCase ? `${label(activeCase.service)} · ${label(activeCase.owner)} · ${age(activeCase.opened)} · révision ${activeCase.revision}` : "");
}

function eventLine(e) {
  return node("li",`${stamp(e.at)} · ${label(e.transition ?? e.event)} · ${label(e.actor)}${e.reason ? " · "+label(e.reason) : ""}`);
}

function renderCase(proposal, history) {
  const item = activeCase;
  const d = item.evidence.decision;
  const analysis = d.analysis;
  const next = {open:["acknowledged","Prendre en charge"],acknowledged:["investigating","Lancer l’analyse"],
    investigating:["monitoring","Mettre sous surveillance"]}[item.state];
  $("transition").hidden = session.role !== "operator" || !next;
  $("transition").disabled = false;
  if (next) {
    text("transition",next[1]);
    $("transition").onclick = () => mutate(`/v1/incidents/${item.id}/transition`,{state:next[0]},item.revision);
  }
  text("cause",`${label(analysis?.cause ?? "unknown")} · ${stamp(d.tick)} UTC · ${num(d.count)} observations`);
  $("evidence").replaceChildren(...(analysis?.evidence ?? []).map(e =>
    node("li",`${label(e.code)} : ${num(e.value)} · ${e.id} ${analysis.contradictions.includes(e.id) ? "· contradiction" : ""}`)));
  text("proposal",`${label(proposal.disposition)} · ${label(proposal.reason)}`+
    (proposal.denied ? ` · Refus : ${label(proposal.denied)}` : "")+
    (proposal.denied && proposal.gates.length ? ` · ${proposal.gates.map(label).join(", ")}` : ""));
  text("risk",item.service === "fulfilment" ?
    "Objectif : réduire l’attente. Réserve limitée à 300 s, même si elle échoue. Risque de charge supplémentaire en aval." :
    "Cette cible autorise uniquement l’investigation.");
  const latest = proposal.actions[0];
  const signature = JSON.stringify([item.id,item.revision,latest?.state,proposal.denied,session.role]);
  if (signature !== controlsKey) {
    controlsKey = signature;
    $("controls").replaceChildren();
    function command(title, path, reason, cls="") {
      const b = node("button",title,cls);
      b.onclick = () => mutate(path,{reason},item.revision);
      $("controls").append(b);
    }
    if (!proposal.denied && !latest && item.journey.startsWith("forecast-") && session.role === "operator")
      command("Demander une validation",`/v1/incidents/${item.id}/request`,"review");
    if (latest && latest.state !== "closed") {
      const url = `/v1/actions/${latest.id}/`;
      if (latest.state === "requested" && session.role === "approver") {
        if (!proposal.denied) command("Approuver",url+"approve","approved","primary");
        command("Refuser",url+"reject","declined");
      }
      if (["operator","admin","approver"].includes(session.role))
        command("Arrêter la réserve",url+"stop","operator_stop","danger");
    }
  }
  $("actions").replaceChildren(...proposal.actions.map(a => {
    const cost = a.started ? Math.max(0, (a.released ?? Math.min(a.expires,clock()))-a.started) : 0;
    const remaining = a.state==="active" ? ` · ${num(Math.max(0,a.expires-clock()))} s restantes` : "";
    return node("li",`${label(a.state)} · ${num(cost)} s engagées${remaining} · Vérification : ${label(a.outcome)}`);
  }));
  $("history").replaceChildren(...history.events.map(eventLine));
}

async function sync() {
  if (!key || pending) return;
  const epoch = ++generation;
  clearTimeout(timer);
  try {
    const [info,health,list] = await Promise.all(["/v1/services","/health/ready","/v1/incidents"].map(path=>request(path)));
    if (epoch !== generation) return;
    session = info;
    $("workspace").hidden = $("logout").hidden = false;
    $("access").hidden = true;
    renderHealth(info,health);
    renderInbox(list.incidents);
    if (current === "cases" && selected) {
      const base = `/v1/incidents/${selected}`;
      const [proposal,history] = await Promise.all([request(base+"/proposal"),request(base+"/timeline")]);
      if (epoch !== generation) return;
      renderCase(proposal,history);
    } else if (current === "journal") {
      const log = await request(`/v1/audit?after=${auditCursor}`);
      if (epoch !== generation) return;
      nextCursor = log.after;
      $("more").disabled = log.events.length < 100 && !auditCursor;
      text("more",log.events.length<100 ? "Retour au début" : "Page suivante");
      if (log.events.length<100) nextCursor = 0;
      const events = [...log.events,...(auditCursor ? [] : log.actions)].sort((a,b)=>b.at-a.at);
      $("audit").replaceChildren(...(events.length ? events.map(eventLine) : [node("li","Aucun événement à afficher.")]));
    }
    $("problem").hidden = true;
    timer = setTimeout(sync,2000);
  } catch (error) {
    if (epoch !== generation) return;
    showError(error);
    if (error.status === 401) {
      key = "";
      $("access").hidden = false;
      $("workspace").hidden = $("logout").hidden = true;
      $("retry").hidden = true;
    } else {
      $("retry").hidden = false;
      timer = setTimeout(sync,5000);
    }
  } finally {
    $("login").querySelector("button").disabled = false;
  }
}

async function mutate(path,fields,revision) {
  if (pending) return;
  pending = true;
  generation++;
  clearTimeout(timer);
  let error;
  try { await request(path,{revision,idempotency_key:crypto.randomUUID(),...fields}); }
  catch (caught) { error = caught; }
  pending = false;
  await sync();
  if (error) showError(error);
}

  $("login").onsubmit = event => {
  event.preventDefault();
  key = $("credential").value.trim();
  $("credential").value = "";
  $("login").querySelector("button").disabled = true;
  sync();
};
$("logout").onclick = () => { key = ""; location.reload(); };
$("retry").onclick = sync;
$("filter").onchange = sync;
$("more").onclick = () => { auditCursor = nextCursor; sync(); };
$("disable").onclick = () => mutate("/v1/control/disable",{reason:"emergency"},1);
for (const button of document.querySelectorAll("nav [data-view]")) {
  button.onclick = () => {
    current = button.dataset.view;
    document.querySelector("nav [aria-current]")?.removeAttribute("aria-current");
    button.setAttribute("aria-current","page");
    for (const view of ["overview","cases","journal"]) $(view).hidden = current !== view;
    sync();
  };
}
