"use strict";

const $ = id => document.getElementById(id);
const fmt = new Intl.NumberFormat("fr-FR", {maximumFractionDigits: 1});
const date = new Intl.DateTimeFormat("fr-FR", {dateStyle:"short", timeStyle:"short"});
const names = {
  gateway:"Passerelle", orders:"Commandes", payments:"Paiements", fulfilment:"Traitement", unknown:"Indéterminé",
  db_pool:"Pool SQL", cpu_ratio:"Utilisation CPU", current_worker:"File actuelle", baseline_worker:"File de référence",
  paths:"Traces des requêtes", baseline_paths:"Traces de référence", quality:"Visibilité", baseline_quality:"Visibilité de référence",
  checkout_latency:"Latence P95", checkout_errors:"Taux d’erreur", fulfilment_delay:"Taux de retard",
  log_counts:"Journaux", linked_spans:"Segments liés", recent_changes:"Changements", http_concurrency:"Concurrence HTTP",
  net_jobs:"Variation de la file", queue_depth:"Profondeur de file", p95_ms:"P95 des paiements", failed_spans:"Segments en échec",
  counts:"Effectifs", median_shares:"Parts médianes", requests:"Requêtes", count:"Échantillon", value:"Mesure",
  errors:"Erreurs", order_errors:"Erreurs de commande", payment_errors:"Erreurs de paiement", paired_success:"Succès liés",
  matched_slow:"Requêtes lentes appariées", slow:"Requêtes lentes", samples:"Mesures", utilization:"Occupation",
  wait_ms:"Attente médiane (ms)", blocked:"Saturation avec attente", depth:"Tâches", arrivals:"Entrées / s",
  completions:"Fins / s", oldest_s:"Âge de tête (s)", linked_orders:"Commandes liées",
  successful_payment_paths:"Paiements liés réussis", payment_p95_ms:"P95 paiement (ms)", ready:"Disponible",
  unavailable:"Indisponible", stale:"Périmé", partial:"Partiel", cold_start:"Amorçage",
  supported:"Étayée", opposed:"Contredite", insufficient:"Incomplète", support:"Pour", contradiction:"Contre",
  missing:"Manque", change:"Changement", onset:"Début du dépassement", confirmation:"Confirmation",
  declared_only:"Déclaré", corroborated:"Observé", observed_only:"Non déclaré", calls:"appelle",
  produces:"alimente", consumes:"consomme", stored_in:"stockée dans", writes:"écrit dans", reads:"lit dans",
  "orders-db":"Base commandes", "payments-db":"Base paiements", jobs:"File FIFO",
  projection:"Projection", supplement:"Mesures complémentaires", unmeasured:"Non mesuré",
  resolved:"Résolu", open:"Ouvert", acknowledged:"Pris en charge", investigating:"En enquête", monitoring:"Surveillé",
  nvidia:"NVIDIA Nemotron", local:"Ollama", off:"Règles locales", rejected:"réponse rejetée",
  missing_key:"clé absente", timeout:"délai dépassé", invalid_response:"réponse invalide", rate_limited:"limite atteinte",
  unauthorized:"accès refusé", forbidden:"accès interdit", pending:"en attente"
};
const label = key => names[key] || key;
const state = {token:"", inbox:null, selected:null, data:null, previous:null, busy:false, generation:0};
const node = (tag, text, cls) => {
  const el = document.createElement(tag);
  if (text != null) el.textContent = text;
  if (cls) el.className = cls;
  return el;
};
function icon(id) {
  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  const use = document.createElementNS(svg.namespaceURI, "use");
  use.setAttribute("href", `#${id}`);
  svg.setAttribute("aria-hidden","true");
  svg.append(use);
  return svg;
}
function button(text, callback, cls) {
  const el = node("button", text, cls);
  el.type = "button";
  el.addEventListener("click", callback);
  return el;
}
const tag = (text, cls="") => node("span", text, `tag ${cls}`);
const fact = code => state.data.report.observations.find(f => f.code === code);
const pct = n => n == null ? "—" : `${fmt.format(100*n)} %`;
const ms = n => n == null ? "—" : `${fmt.format(n)} ms`;
const num = n => n == null ? "—" : fmt.format(n);
const titles = k => state.inbox.titles[k] || k;
function urlState(changes) {
  const url = new URL(location.href);
  for (const [key, value] of Object.entries(changes)) {
    if (value) url.searchParams.set(key, value);
    else url.searchParams.delete(key);
  }
  history.replaceState(null, "", url);
}
async function request(endpoint, body) {
  const headers = {"Content-Type":"application/json"};
  if (state.token) headers.Authorization = "Bearer "+state.token;
  const res = await fetch("/api/"+endpoint, {headers, method:body ? "POST" : "GET",
    body:body ? JSON.stringify(body) : undefined, cache:"no-store"});
  if (res.status === 401) throw new Error("auth");
  if (res.status === 403) throw new Error("Accès refusé pour cette identité.");
  if (!res.ok) throw new Error((await res.json()).detail);
  return res.json();
}
function fail(err, retry) {
  $("error").hidden = false;
  $("error").querySelector("span").textContent = err instanceof TypeError ? "Serveur indisponible." : err.message;
  $("retry").onclick = retry;
}
function detail(title, ...els) {
  $("detailTitle").textContent = title;
  $("detailBody").replaceChildren(...els);
  $("detail").showModal();
}
function values(value) {
  const dl = node("dl");
  function add(item, key) {
    if (item && typeof item === "object") {
      for (const [name, child] of Object.entries(item)) add(child, key ? `${key} · ${label(name)}` : label(name));
    } else {
      const text = item == null ? "Non mesuré" : typeof item === "number" ? num(item) : label(item);
      dl.append(node("dt",key || "Valeur"),node("dd",text));
    }
  }
  add(value, "");
  return dl.children.length ? dl : node("p","Aucune entrée observée.");
}
function reference(id) {
  const r = state.data.report;
  const f = r.observations.find(x => x.id === id);
  if (f) {
    const value = f.code === "cpu_ratio" || f.code === "http_concurrency" ? pct(f.value) : f.value;
    const name = ["net_jobs","failed_spans"].includes(f.code) ?
      `${label(f.code)} · ${f.code === "net_jobs" ? (f.until_s-f.from_s)+" s" : label(f.service)}` : label(f.code);
    return {title:name, open:() => detail(name,
      node("p",`${label(f.source || "projection")} · ${f.from_s-r.cutoff} à ${f.until_s-r.cutoff} s avant confirmation`),
      values(value),node("code",id))};
  }
  const doc = r.documentation.hits?.find(h => h.citation === id);
  if (doc) return {title:doc.file, open:() => detail(doc.file,node("p",doc.locator),
    node("p",doc.text), node("code",doc.citation))};
  const guide = r.knowledge.runbooks?.find(h => h.ref === id);
  if (guide) return {title:guide.title, open:() => detail(guide.title,node("p",guide.check),
    node("p",`Révision ${guide.revision}`),node("code",id))};
  const prior = r.knowledge.incidents?.find(h => h.ref === id);
  if (prior) return {title:"Incident résolu", open:() => detail("Rétablissement observé",
    node("p",`${num(prior.seconds_to_recovery)} secondes · ${date.format(prior.resolved_at*1000)}`),node("code",id))};
}
function refs(ids) {
  const group = node("div",null,"refs");
  for (const id of new Set(ids)) {
    const ref = reference(id);
    if (!ref) continue;
    const b = button(ref.title,ref.open,"ref");
    b.prepend(icon("file"));
    group.append(b);
  }
  return group;
}
function entry(title, secondary, callback) {
  const b = button(null,callback,"entry");
  const text = node("span",title);
  if (secondary) text.append(node("small",secondary));
  b.append(text,icon("chevron"));
  return b;
}
function panel(title, symbol) {
  const section = node("section",null,"panel");
  const h = node("h2",title);
  h.prepend(icon(symbol));
  section.append(h);
  return section;
}
function summary(r) {
  const s = panel(fact("current_worker") ? "Parcours de traitement" : "Parcours de la requête","branch");
  const flow = node("div",null,"flow");
  const paths = fact("paths")?.value;
  const counts = paths?.counts || {};
  const worker = fact("current_worker")?.value;
  const impact = r.impact.value;
  const latency = r.impact.code === "checkout_latency";
  const nodes = worker ? ["jobs","fulfilment","orders-db"] : ["gateway","orders","payments"];
  for (const name of nodes) {
    if (flow.children.length) flow.append(icon("chevron"));
    const el = node("div",label(name), "node"+(r.location === name ? " active" : ""));
    if (latency) el.append(node("small",pct(paths.median_shares[name])));
    flow.append(el);
  }
  const note = worker ? "Traitement asynchrone · schéma de la boutique, sans trace SQL." :
    latency ? `${counts.matched_slow || 0} / ${counts.slow || 0} requêtes lentes appariées · parts médianes de la durée.` :
    `${counts.errors || 0} erreurs sur ${counts.requests || 0} requêtes. Les appels manquants restent à vérifier.`;
  s.append(flow,node("p",note,"muted"));
  const metrics = node("div",null,"metrics");
  const specs = worker ? [["En attente",num(worker.depth),"current_worker"],["Entrées / s",num(worker.arrivals),"current_worker"],
      ["Fins / s",num(worker.completions),"current_worker"]] :
    latency ? [["P95 actuel",ms(impact.value),"checkout_latency"],["P95 de référence",ms(fact("baseline_paths").value.p95_ms),"baseline_paths"],
      ["Paiements",pct(paths.median_shares.payments),"paths"]] :
    [["Taux d’erreur",pct(impact.value),"checkout_errors"],["Requêtes",num(counts.requests),"paths"],["Échecs",num(counts.errors || 0),"paths"]];
  for (const [title, value, code] of specs) {
    const b = button(null,reference(fact(code).id).open,"metric");
    b.append(node("small",title),node("strong",value));
    metrics.append(b);
  }
  s.append(metrics);
  const hypotheses = panel("Hypothèses examinées","search");
  const ordered = [...r.ranking, ...r.alternatives.map(h => h.code).filter(k => !r.ranking.includes(k))];
  for (const code of ordered) {
    const item = r.alternatives.find(h => h.code === code);
    const box = node("details");
    const title = node("summary",titles(code));
    title.append(tag(label(item.status),{supported:"good",opposed:"bad",insufficient:"warn"}[item.status]));
    box.append(title);
    for (const test of item.tests) {
      const text = state.inbox.predicates[test.predicate] || test.predicate;
      box.append(entry(text,label(test.result)+" · "+reference(test.reference).title,reference(test.reference).open));
    }
    box.append(node("p",item.next_check));
    hypotheses.append(box);
  }
  const topology = panel("Dépendances","branch");
  for (const edge of r.topology.edges || []) {
    const line = `${label(edge.source)} ${label(edge.relation)} ${label(edge.target)}`;
    topology.append(entry(line,label(edge.status),() => detail(line,node("p",`${label(edge.status)} · ${edge.trace_count} traces liées.`),
      node("p","Une relation déclarée ne prouve pas la présence d’une panne."),node("code",edge.ref))));
  }
  if (!r.topology.edges?.length) topology.append(node("p","Aucun graphe approuvé compatible à cette date.","muted"));
  return [s,hypotheses,topology];
}
function view(name) {
  const r = state.data.report;
  const views = {summary:"Analyse",evidence:"Preuves du dossier",events:"Chronologie",docs:"Documents et précédents"};
  if (!Object.hasOwn(views,name)) name = "summary";
  urlState({view:name});
  document.querySelectorAll("[data-view]").forEach(b => b.setAttribute("aria-pressed",String(b.dataset.view === name)));
  if (name === "summary") return $("content").replaceChildren(...summary(r));
  const s = panel(views[name],name === "events" ? "clock" : "file");
  if (name === "evidence") {
    for (const f of r.observations) {
      s.append(entry(reference(f.id).title,`${label(f.source || "projection")} · ${f.until_s-f.from_s} s`,reference(f.id).open));
    }
  } else if (name === "events") {
    for (const t of r.timeline) {
      s.append(entry(`${label(t.event)} ${label(t.service || "")}`,`${num(t.at-r.cutoff)} s · relatif à la confirmation`,reference(t.reference).open));
    }
  } else {
    const sources = [...r.documentation.hits || [], ...r.knowledge.runbooks || [], ...r.knowledge.incidents || []];
    for (const h of sources) {
      const ref = reference(h.citation || h.ref);
      s.append(entry(ref.title,h.locator || `Révision ${h.revision}`,ref.open));
    }
    if (!sources.length) s.append(node("p","Aucune source compatible. Vérifiez les versions et la date d’approbation des guides.","muted"));
  }
  $("content").replaceChildren(s);
}
function bubble(text, ids=[], mine=false) {
  const el = node("div",null,mine ? "bubble mine" : "bubble");
  if (!mine) {
    const speaker = node("div","AiOps","speaker");
    speaker.prepend(icon("spark"));
    el.append(speaker);
  }
  el.append(document.createTextNode(text),refs(ids));
  $("thread").append(el);
  $("thread").scrollTop = $("thread").scrollHeight;
}
async function ask(text) {
  const generation = state.generation;
  if (!text.trim() || !state.data || state.busy) return;
  state.busy = true;
  $("send").disabled = true;
  $("message").value = "";
  bubble(text,[],true);
  try {
    const res = await request("question",{ref:state.data.ref,text,previous:state.previous});
    if (state.generation !== generation) return;
    state.previous = res.topic;
    bubble(res.text,res.references);
  } catch (err) {
    if (generation === state.generation) bubble(err.message+" Actualisez le dossier.");
  } finally {
    if (state.generation === generation) {
      state.busy = false;
      $("send").disabled = false;
      $("message").focus();
    }
  }
}
function reviewCount() {
  const n = state.data.reviews.length;
  $("reviews").hidden = !n;
  $("reviews").textContent = `Voir les revues (${n})`;
}
function showReport() {
  const {report:r} = state.data;
  const c = state.selected;
  $("identifier").textContent = state.inbox.demo ? `Simulation · ${c.service}` : `INC · ${c.uid.slice(0,8)}`;
  $("stamp").textContent = c.opened ? date.format(c.opened*1000) : "Boutique · checkout";
  $("title").textContent = c.name;
  $("subtitle").replaceChildren(tag(c.state ? label(c.state) : "Cas synthétique", "warn"),
    node("span",`Service : ${label(r.location)}`),node("span",`${num(r.impact.value.count)} observations`));
  $("certainty").textContent = {mechanism_supported:"Cause probable",location_only:"Localisation probable",abstain:"Diagnostic incertain"}[r.confidence];
  $("cause").textContent = titles(r.immediate);
  const pool = fact("db_pool")?.value;
  const cpu = fact("cpu_ratio")?.value;
  const reason = r.immediate === "payment_pool" && pool ?
    `Occupation médiane de ${pct(pool.utilization)} avec ${ms(pool.wait_ms)} d’attente. Le déclencheur reste à vérifier.` :
    r.immediate === "payment_cpu" ? `Utilisation médiane du CPU : ${pct(cpu)}. Le déclencheur reste à vérifier.` :
    r.reason === "competing_signals" ? "Plusieurs mécanismes sont étayés. Les mesures ne permettent pas de les départager." :
    r.immediate === "unknown" ? "Les preuves disponibles ne permettent pas de conclure." : r.follow_up.next_check;
  $("explanation").textContent = reason;
  const tests = r.alternatives.find(h => h.code === r.immediate)?.tests || [];
  const ids = [...new Set(tests.map(t => t.reference))].slice(-2);
  if (!ids.length) ids.push(r.impact.id);
  $("primaryRefs").replaceChildren(...refs([...ids,r.passage]).children);
  $("correct").hidden = !state.inbox.writable;
  reviewCount();
  view(new URL(location.href).searchParams.get("view"));
  const model = r.advisor;
  $("providerStatus").textContent = model.provider === "off" ? "Analyse locale · avis IA sur demande" :
    model.status === "validated" ? `${label(model.provider)} · réponse validée` :
    `${label(model.status)} · repli sur les règles locales`;
  $("thread").replaceChildren();
  const tool = r.follow_up;
  const finding = tool.tool === "resource_overlap" ?
    (tool.measured_wait ? `Attente SQL mesurée · ${tool.simultaneous_samples} relevés couplés avec le CPU.` :
    "Aucune mesure d’attente SQL. Le niveau de concurrence HTTP ne suffit pas à lui seul.") :
    tool.tool === "trace_coverage" ? `${tool.unmatched_slow} requête(s) lente(s) sans chemin complet.` :
    tool.tool === "recent_change" ? `${tool.count} changement(s) récent(s). Le lien causal reste à établir.` :
    `Débit de sortie par rapport à la référence : ${pct(tool.completions_ratio)}.`;
  bubble(`${finding}\n\nProchaine vérification\n${tool.next_check}`,tool.references);
  const questions = ["Pourquoi ce diagnostic ?", "Quel impact client ?", "Que manque-t-il ?", "Voir les sources"];
  $("suggestions").replaceChildren(...questions.map(q => button(q,() => ask(q))));
  $("report").hidden = false;
}
function list() {
  const q = $("filter").value.toLowerCase().trim();
  const matches = state.inbox.cases.filter(c => `${c.name} ${c.service} ${c.uid}`.toLowerCase().includes(q));
  $("count").textContent = matches.length;
  const items = matches.map(c => {
    const b = button(null,() => loadCase(c),"case");
    const glyph = node("span",null,"icon");
    glyph.append(icon({checkout_latency:"clock",checkout_errors:"alert",fulfilment_delay:"queue"}[c.family]));
    const text = node("span");
    text.append(node("strong",c.name),node("small",c.opened ? date.format(c.opened*1000) : c.service));
    b.append(glyph,text);
    b.setAttribute("aria-current",String(c.uid === state.selected?.uid));
    return b;
  });
  if (!items.length) items.push(node("p",q ? "Aucun résultat." : "Aucun dossier.","muted"));
  $("cases").replaceChildren(...items);
}
async function loadCase(c, provider="off") {
  const current = ++state.generation;
  state.selected = c;
  state.data = state.previous = null;
  state.busy = false;
  $("message").value = "";
  $("thread").replaceChildren();
  $("suggestions").replaceChildren();
  $("report").hidden = $("error").hidden = $("empty").hidden = true;
  $("loading").hidden = false;
  $("analyze").disabled = $("export").disabled = $("send").disabled = true;
  $("providerStatus").textContent = provider === "off" ? "Lecture des observations…" : `Consultation de ${label(provider)}…`;
  urlState({incident:c.uid});
  list();
  const active = $("cases").querySelector('[aria-current="true"]');
  if (active && matchMedia("(max-width:1120px)").matches) $("cases").scrollLeft = active.offsetLeft-$("cases").offsetLeft;
  $("main").scrollTop = 0;
  try {
    const data = await request("report",{uid:c.uid,provider,mode:$("current").checked ? "current":"initial"});
    if (current !== state.generation) return;
    state.data = data;
    showReport();
    $("analyze").disabled = $("export").disabled = $("send").disabled = false;
  } catch (err) {
    if (current === state.generation) {
      $("providerStatus").textContent = "Dossier indisponible.";
      fail(err, () => loadCase(c,provider));
    }
  } finally {
    if (current === state.generation) $("loading").hidden = true;
  }
}
async function init() {
  $("error").hidden = true;
  try {
    const data = await request("cases");
    state.inbox = data;
    $("mode").textContent = data.demo ? "Démonstration" : data.user;
    $("retro").hidden = $("logout").hidden = data.demo;
    $("workspace").hidden = false;
    $("login").hidden = true;
    const uid = new URL(location.href).searchParams.get("incident");
    if (data.cases.length) return loadCase(data.cases.find(c => c.uid === uid) || data.cases[0]);
    state.generation++;
    state.data = state.selected = null;
    list();
    $("loading").hidden = $("report").hidden = true;
    $("empty").hidden = false;
    $("analyze").disabled = $("send").disabled = $("export").disabled = true;
    $("thread").replaceChildren();
    $("suggestions").replaceChildren();
  } catch (err) {
    if (err.message !== "auth") return fail(err,init);
    $("workspace").hidden = true;
    $("login").hidden = false;
    if (state.token) fail(new Error("Clé non reconnue."),() => $("token").focus());
    state.token = "";
    $("token").focus();
  }
}
document.querySelectorAll(".dismiss").forEach(b => b.onclick = () => b.closest("dialog").close());
document.querySelectorAll("[data-view]").forEach(b => b.onclick = () => view(b.dataset.view));
$("login").onsubmit = e => {
  e.preventDefault();
  state.token = $("token").value.trim();
  $("token").value = "";
  init();
};
$("logout").onclick = () => location.replace("/");
$("filter").oninput = list;
$("reload").onclick = init;
$("analyze").onclick = () => loadCase(state.selected,$("provider").value);
$("current").onchange = () => { if (state.selected) loadCase(state.selected); };
$("ask").onsubmit = e => {e.preventDefault(); ask($("message").value);};
$("message").onkeydown = e => {
  if (e.key === "Enter" && !e.shiftKey && !e.isComposing) {
    e.preventDefault();
    ask(e.currentTarget.value);
  }
};
$("correct").onclick = () => {
  const r = state.data.report;
  $("conclusion").replaceChildren(...[...r.alternatives.map(h => h.code),"unknown"].map(k => new Option(titles(k),k)));
  $("conclusion").value = r.immediate;
  $("note").value = $("reviewError").textContent = "";
  $("review").showModal();
};
$("correction").onsubmit = async e => {
  e.preventDefault();
  const data = state.data;
  $("save").disabled = true;
  try {
    const res = await request("review",{ref:data.ref,revision:data.reviews[0]?.revision || 0,
      note:$("note").value,conclusion:$("conclusion").value});
    if (state.data !== data) return;
    data.reviews = res.reviews;
    reviewCount();
    $("review").close();
    $("reviews").focus();
  } catch (err) {
    $("reviewError").textContent = err.message;
  } finally { $("save").disabled = false; }
};
$("reviews").onclick = () => detail("Journal des revues",...state.data.reviews.flatMap(v => [
  node("h3",`#${v.revision} · ${v.actor} · ${date.format(v.at*1000)}`),
  node("p",`${titles(v.original)} → ${titles(v.conclusion)}`),node("p",v.note),node("code",v.report)]));
$("export").onclick = () => {
  const link = node("a");
  link.download = `enquete-${state.selected.uid.slice(0,12)}.md`;
  link.href = URL.createObjectURL(new Blob([state.data.markdown],{type:"text/markdown;charset=utf-8"}));
  link.click();
  URL.revokeObjectURL(link.href);
};
init();
