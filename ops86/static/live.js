"use strict";

const $ = id => document.getElementById(id);
const fmt = new Intl.NumberFormat("fr-FR",{maximumFractionDigits:1});
const clock = new Intl.DateTimeFormat("fr-FR",{timeStyle:"medium"});
const date = new Intl.DateTimeFormat("fr-FR",{dateStyle:"short",timeStyle:"medium"});
const number = n => n == null ? "—" : fmt.format(n);
const stamp = t => t ? clock.format(t*1000) : "—";
const instant = t => t ? date.format(t*1000) : "—";
const percent = n => n == null ? "—" : `${number(n)} %`;
const pct = n => n == null ? "—" : percent(n*100);
const measure = (k,n) => ["cpu_ratio","error_rate","cpu"].includes(k) ? pct(n) :
  ["duration_ms","db_wait_ms","timeout","latency_p95","db_wait"].includes(k) ? duration(n) : number(n);
const duration = n => n == null ? "—" : `${number(n)} ms`;
const bytes = n => n == null ? "—" : n>=1048576 ? `${number(n/1048576)} Mo` : `${number(n/1024)} Ko`;
const GB = n => number(n/1073741824);
const range = t => t < 60 ? `${Math.floor(t)} s` : t < 3600 ? `${Math.floor(t/60)} min` :
  t<86400 ? `${Math.floor(t/3600)} h` : `${Math.floor(t/86400)} j`;
const labels = {
  ok:"En ligne",partial:"Données partielles",waiting:"En attente",stale:"Sans signal",error:"En alerte",
  resolved:"Résolu",open:"En cours",info:"INFO",warn:"ATTENTION",cpu:"Processeur",ram:"Mémoire",disk:"Disque",
  incoming:"Entrant",outgoing:"Sortant",status:"Code HTTP",duration_ms:"Durée (ms)",cpu_ratio:"Ratio CPU",
  oldest_age_s:"Âge de tête (s)",db_used:"Connexions occupées",db_wait_ms:"Attente SQL (ms)",
  queue_depth:"Profondeur de file",timeout:"Délai dépassé",error_rate:"Taux d’erreur",latency_p95:"Latence P95",
  pool_pressure:"Pression sur les connexions",cpu_pressure:"Pression CPU",backlog:"File engorgée",
  db_limit:"Limite de connexions",db_wait:"Attente SQL",oldest_age:"Âge de tête",calls:"appelle",
  writes:"écrit dans",reads:"lit dans",consumes:"consomme",produces:"alimente",stored_in:"stockée dans",
  service:"Service",worker:"Consommateur",database:"Base de données",queue:"File",external:"Externe",
  supported:"Étayée",opposed:"Contredite",incomplete:"Incomplète",suspected:"Mécanisme possible",
  pending:"À examiner",healthy:"Saine",excluded:"Exclue",reject:"Rejetée",incident:"Incident",reviewed:"Examinée",
  checkout_latency:"Latence de commande",checkout_errors:"Erreurs de commande",fulfilment_delay:"Retard de traitement",
  investigating:"En enquête",monitoring:"Sous surveillance",acknowledged:"Pris en charge",
  nvidia:"NVIDIA Nemotron",local:"Ollama · Qwen",off:"Règles locales",relation_lock:"Contention SQL",
  symptom:"Symptôme",unlinked:"Lien non vérifié",ambiguous:"Plusieurs pistes",insufficient:"Données insuffisantes",
  measurements:"Mesures",infrastructure:"Infrastructure",documents:"Documentation",dependencies:"Dépendances",
  logs:"Journaux",resolve:"Résolution",why:"Diagnostic",alternatives:"Hypothèses",contradictions:"Contre-indices",
  path:"Parcours",impact:"Impact",next:"Suite",timeline:"Chronologie",missing:"Lacunes",docs:"Sources",
  lock:"Verrou SQL",pool:"Pool de connexions",sql:"SQL",reference:"Preuve",signature:"Code documenté",http:"Échec HTTP",
  approved:"Approuvé",declined:"Refusé",expired:"Expiré",eased:"Risque en baisse",crossed:"Seuil atteint",
  withdrawn:"Projection retirée",gap:"Données insuffisantes",restart:"Collecte redémarrée",imminent:"Imminent",near:"Proche"
};
const label = key => labels[key] || key;
const pages = {
  home:["Vue d’ensemble","grid","Santé des applications, incidents et décisions en attente"],
  apps:["Applications","layers","Sondes locales et applications connectées par télémétrie"],
  live:["Suivi en direct","pulse","Latence mesurée et activité par application"],
  logs:["Logs en direct","logs","Événements récents, messages masqués et références de trace"],
  map:["Topologie","map","Architecture déclarée et appels observés sur les cinq dernières minutes"],
  incidents:["Incidents","incident","Dépliez une ligne pour suivre la détection, les prévisions et le rétablissement."],
  predictions:["Prévisions","trend","Projections en direct, scores par modèle et historique des résultats."],
  prevention:["Prévention","spark","Décisions humaines sur les plans proposés · aucune exécution automatique"],
  activity:["Activité des agents","activity","Étapes enregistrées pour chaque incident"],
  knowledge:["Connaissances","book","Services, objectifs documentés et signaux manquants"],
  learning:["Apprentissage","learn","Références locales et fenêtres en quarantaine · mode observation"],
  shop:["Boutique V7","box","Mesures et enquêtes du profil V7 · accès authentifié"],
  lab:["Laboratoire","server","Exercices isolés et qualification des stratégies de prévention"]
};
const state = {data:null, paused:false, page:"home", loading:false, selected:"", shopToken:"",
  modal:0, details:null, lastDetail:0, pageRevision:0, shop:null, detailsBusy:false,
  pageIndex:0, target:"", received:0, online:false, expanded:new Set(),replay:null,replayIndex:8};
const el = (tag,text,cls) => {
  const item = document.createElement(tag);
  if (text != null) item.textContent = text;
  if (cls) item.className = cls;
  return item;
};
function svgEl(tag, attributes={}) {
  const element = document.createElementNS("http://www.w3.org/2000/svg",tag);
  Object.entries(attributes).forEach(([k,v]) => element.setAttribute(k,v));
  return element;
}
function icon(id) {
  const s = svgEl("svg",{"aria-hidden":"true"});
  s.append(svgEl("use",{href:`#${id}`}));
  return s;
}
function glyph(name) {
  const root = el("span",null,"glyph");
  root.append(icon(name));
  return root;
}
function btn(text,fn,cls) {
  const b = el("button",text,cls);
  b.type = "button";
  b.onclick = fn;
  return b;
}
function link(text,hash) {
  const a = el("a",text);
  a.href = "#"+hash;
  return a;
}
function group(cls,...items) {
  const div = el("div",null,cls);
  div.append(...items);
  return div;
}
function pair(name,value) {
  return group("values",el("span",name),value instanceof Node ? value : el("strong",value));
}
function badge(text,cls="") {
  return el("span",text,`pill ${cls}`);
}
function status(key) {
  return badge(label(key),({error:"error",open:"error",partial:"warn",stale:"warn",waiting:"neutral",
    pending:"warn",excluded:"neutral",opposed:"error",incomplete:"warn"})[key]);
}
function panel(title,...children) {
  return group("panel",group("panelHead",el("h2",title)),...children);
}
function empty(message,action) {
  const box = group("empty",icon("layers"),el("p",message));
  if (action) box.append(action);
  return box;
}
function select(options) {
  const input = el("select");
  for (const [key,text] of options) input.add(new Option(text,key));
  return input;
}
function rows(title,heads,data) {
  const scroll = el("div",null,"scroll");
  scroll.tabIndex = 0;
  scroll.setAttribute("role","region");
  scroll.setAttribute("aria-label",title);
  const table = el("table");
  if (["Applications","Événements","Projections","Processus","Comparaison des trajectoires simulées",
    "Scores par modèle","Tendances suivies","Écarts appris","Couverture HTTP","Essais isolés"].includes(title)) table.className="responsiveRows";
  if(title==="Événements") table.classList.add("logRows");
  const tr = table.createTHead().insertRow();
  heads.forEach(text => {
    const th = el("th",text);
    th.scope = "col";
    tr.append(th);
  });
  const body = table.createTBody();
  for (const record of data) {
    const row = body.insertRow();
    for (const value of record) {
      const cell = row.insertCell();
      cell.dataset.label=heads[cell.cellIndex];
      cell.append(value instanceof Node ? value : document.createTextNode(value ?? "—"));
    }
  }
  scroll.append(table);
  return scroll;
}
function replace(root,...items) {
  const focus = root.contains(document.activeElement) ? document.activeElement : null;
  const selector = "button,a,select,input,.scroll,summary";
  const key = focus?.dataset.key;
  const index = focus ? [...root.querySelectorAll(selector)].indexOf(focus) : -1;
  const offset = [...root.querySelectorAll(".scroll")].map(x=>x.scrollLeft);
  const opened = [...root.querySelectorAll("details")].map(x=>x.open);
  root.replaceChildren(...items);
  root.querySelectorAll(".scroll").forEach((s,i)=>s.scrollLeft=offset[i]||0);
  root.querySelectorAll("details").forEach((s,i)=>s.open=!!opened[i]);
  if (index>=0) {
    const targets = [...root.querySelectorAll(selector)];
    (key ? targets.find(x=>x.dataset.key===key) : targets[index])?.focus({preventScroll:true});
  }
}
async function api(path, data, method, token) {
  const headers = {"X-AiOps":"live"};
  if (data) headers["Content-Type"] = "application/json";
  if (token) headers.Authorization = "Bearer "+token;
  const res = await fetch("/api/"+path,{method:method || (data ? "POST":"GET"),headers,cache:"no-store",
    body:data ? JSON.stringify(data) : undefined,signal:AbortSignal.timeout(
      path.endsWith("/ask") && data?.provider==="local"?85000:path.includes("ask") || path.startsWith("shop/") ? 30000 : 10000)});
  if(res.status===401 && !token && !path.startsWith("shop")) {
    location.replace("/");
    throw new Error("Session expirée.");
  }
  if (!res.ok) {
    const error = await res.json().catch(()=>({}));
    throw new Error(res.status===401 ? "Clé de lecture V7 requise." : error.detail || "Requête refusée.");
  }
  return res.json();
}
function errorText(err) {
  return err.name === "TimeoutError" ? "Délai dépassé. Réessayez." :
    err instanceof TypeError ? "Serveur inaccessible. Vérifiez la connexion locale." : err.message;
}
function modal(title,...content) {
  state.modal++;
  $("dialogTitle").textContent = title;
  $("body").replaceChildren(...content);
  $("dialogError").textContent = "";
  if (!$("dialog").open) $("dialog").showModal();
  $("dialog").scrollTop = 0;
  return state.modal;
}
async function guarded(control, callback) {
  const token = state.modal;
  control.disabled = true;
  $("dialogError").textContent = "";
  try { await callback(token); }
  catch(err) { if (token === state.modal) $("dialogError").textContent = errorText(err); }
  finally { control.disabled = false; }
}
function viewer() {
  return state.data?.account?.role==="viewer";
}
let sessionExpiry;
function sessionInfo(account) {
  const button=$("account");
  button.hidden=!account;
  if(!account) return;
  button.textContent=viewer()?"Lecture seule":"Opérateur";
  button.onclick=()=>{
    const logout=btn("Se déconnecter",()=>guarded(logout,async()=>{
      await api("logout",{});
      location.replace("/");
    }),"danger");
    modal("Compte Keycloak",pair("Accès",button.textContent),pair("Fin de session",instant(account.expires)),logout);
  };
  clearTimeout(sessionExpiry);
  sessionExpiry=setTimeout(()=>location.replace("/"),Math.max(1000,account.expires*1000-Date.now()));
}
function appName(key) {
  return state.data.apps.find(a=>a.key===key)?.name || (key === "host" ? "Machine locale":key);
}
function appStatus(app) {
  const states = app.services.map(s=>s.status);
  return ["error","stale","partial","waiting","ok"].find(k=>states.includes(k)) || "waiting";
}
function chosen() {
  return state.data.apps.filter(a=>!state.selected || a.key===state.selected);
}
function navigate(page,key="") {
  location.hash = page+(key ? "/"+encodeURIComponent(key) : "");
}
function route() {
  if(location.hash==="#main") { $("main").focus();return; }
  const [page,key,target] = location.hash.slice(1).split("/");
  state.page = page==="ai" ? "incidents" : Object.hasOwn(pages,page) ? page : "home";
  state.selected = key || "";
  state.target=target || "";
  state.pageIndex=0;
  state.focusTarget=true;
  const keepQueue=state.page==="incidents" && !!$("incidentQueue");
  if(!keepQueue) {
    state.caseCache=new Map();
    state.checked=new Set();
    state.agentGeneration=(state.agentGeneration || 0)+1;
    state.agentNotice="";
    state.chatProvider=null;
    state.citation=null;
    $("agentSheet")?.close();
    state.expanded.clear();
  }
  state.modal++;
  if ($("dialog").open) $("dialog").close();
  state.details = null;
  state.pageRevision++;
  $("search").value = $("level").value = $("activityType").value = $("outcome").value = $("incidentStatus").value = "";
  $("logTime").value="0";
  if(page==="logs" && target) $("search").value=target;
  $("title").textContent = $("page").textContent = pages[state.page][0];
  $("description").textContent = pages[state.page][2];
  const children=secondary[state.page] || [];
  $("related").replaceChildren(...children.map(k=>link(pages[k][0],k)));
  $("related").hidden=!children.length;
  if($("more").contains($("nav-"+state.page))) $("more").open=true;
  $("overview").hidden = $("view").hidden = $("filters").hidden = true;
  $("loading").hidden = false;
  if(!keepQueue) $("view").replaceChildren();
  $("period").hidden = !["home","live"].includes(state.page);
  if(state.page==="home") $("infrastructureTitle").append($("period"));
  else document.querySelector(".controls").prepend($("period"));
  if (page==="host") $("machineDetails").open=true;
  $("search").hidden = !["logs","knowledge"].includes(state.page);
  $("search").placeholder=state.page==="knowledge"?"Service, document ou règle…":"Message, trace ou service…";
  $("search").setAttribute("aria-label",state.page==="knowledge"?"Rechercher dans les connaissances":"Rechercher dans les logs");
  $("level").hidden = $("logTime").hidden = state.page!=="logs";
  $("activityType").hidden=state.page!=="activity";
  $("incidentStatus").hidden=state.page!=="incidents";
  $("predictionSources").hidden=state.page!=="predictions";
  for(const entry of $("predictionSources").children) {
    if((entry.hash.split("/")[2] || "")===state.target) entry.setAttribute("aria-current","page");
    else entry.removeAttribute("aria-current");
  }
  $("outcome").hidden=state.page!=="predictions";
  menu(false);
  window.scrollTo(0,0);
  if (state.data) render();
}
const secondary={apps:["live","logs","map","knowledge","learning"],incidents:["activity"],
  prevention:["predictions"],tools:["shop","lab"]};
let railPreference;
function updateRail() {
  const compact=innerWidth>860 && (railPreference??innerWidth<1200);
  document.documentElement.classList.toggle("compact",compact);
  const toggle=$("railToggle");
  toggle.title=compact?"Développer la navigation":"Réduire la navigation";
  toggle.setAttribute("aria-label",toggle.title);
  toggle.setAttribute("aria-expanded",String(!compact));
}
function navigation() {
  function entry(key) {
    const [name,id]=pages[key],a=link(null,key);
    a.id = "nav-"+key;
    a.setAttribute("aria-label",name);
    a.append(icon(id),el("span",name,"navName"));
    return a;
  }
  const more=el("details"),summary=el("summary");
  more.id="more";
  summary.append(icon("plus"),el("span","Plus","navName"));
  summary.setAttribute("aria-label","Plus");
  more.append(summary);
  for(const [parent,keys] of Object.entries(secondary))
    more.append(el("h2",pages[parent]?.[0] || "Outils"),...keys.map(entry));
  $("navigation").append(...["home","apps","incidents","prevention"].map(entry),more);
  try {
    const stored=localStorage.getItem("aiops-rail");
    if(stored) railPreference=stored==="compact";
  } catch {}
  $("railToggle").onclick=()=>{
    railPreference=!document.documentElement.classList.contains("compact");
    try {localStorage.setItem("aiops-rail",railPreference?"compact":"wide");} catch {}
    updateRail();
    layoutAgent();
    if(state.data && state.page==="home") hostCharts();
  };
  updateRail();
}
function menu(open) {
  const wasOpen=$("rail").classList.contains("open");
  $("rail").classList.toggle("open",open);
  $("scrim").hidden = !open;
  $("menuButton").setAttribute("aria-expanded",String(open));
  if (open) $("hideNav").focus();
  document.querySelector(".work").inert=open;
  if (!open && wasOpen) $("menuButton").focus();
}
function recent(points) {
  return points.filter(p => p.at > state.data.at-Number($("period").value));
}
function spark(points,key,cls) {
  const svg = svgEl("svg",{viewBox:"0 0 96 42",class:`sparkline ${cls}`,"aria-hidden":"true",preserveAspectRatio:"none"});
  const series = points.filter(p=>p[key]!=null).slice(-45);
  if (series.length<2) return svg;
  const values = series.map(p=>p[key]);
  const min = Math.min(...values), max = Math.max(...values);
  const line = values.map((v,i)=>`${i?"L":"M"}${i*94/(values.length-1)+1},${max===min ? 23:37-(v-min)*31/(max-min)}`).join(" ");
  svg.append(svgEl("path",{d:line}));
  return svg;
}
function cards() {
  const history = state.data.points, p = history.at(-1);
  if (!p) return;
  const values = [
    ["cpu","cpu","Processeur",number(p.cpu),"%",`${state.data.host.cores} processeurs logiques`],
    ["ram","memory","Mémoire",number(p.ram),"%",`${GB(p.used_ram)} / ${GB(p.total_ram)} Go`],
    ["disk","disk","Disque",number(p.disk),"%",`${GB(p.total_disk-p.used_disk)} Go disponibles`],
    ["rx","network","Réseau entrant",p.incoming==null ? "—" : number(p.incoming/(p.incoming>=1048576 ? 1048576:1024)),
      p.incoming>=1048576?"Mo/s":"Ko/s",`Sortant : ${bytes(p.outgoing)}/s`]
  ];
  $("cards").replaceChildren(...values.map(([cls,symbol,title,value,unit,sub])=>{
    const n = el("div",value,"value");
    n.append(el("small",unit));
    return group("card "+cls,group("kpiHead",glyph(symbol),el("span",title)),n,el("p",sub),
      spark(history,cls==="rx"?"incoming":cls,cls));
  }));
}
function plot(root, points, fields, unit, floor=0, markers=[]) {
  const data = recent(points).filter(p=>fields.some(([key])=>p[key]!=null));
  if (!data.length) return root.replaceChildren(empty("En attente des premières mesures."));
  const w = Math.max(220,root.clientWidth), h = root.clientHeight || 220;
  const left=unit==="%"?37:56, right=w-10, top=14, bottom=h-30;
  const max = Math.max(floor,...data.flatMap(p=>fields.map(([key])=>p[key]||0)));
  const scale = unit==="%" ? 100 : Math.max(1,Math.ceil(max*1.1));
  const end = state.data.at;
  const begin = end-Number($("period").value);
  const x = t=>left+(right-left)*(t-begin)/(end-begin);
  const y = n=>bottom-(bottom-top)*n/scale;
  const svg = svgEl("svg",{viewBox:`0 0 ${w} ${h}`,role:"img","aria-label":fields.map(([k])=>`${label(k)} : ${number(data.at(-1)[k])} ${unit}`).join(", ")});
  function text(px,py,value,anchor) {
    const t = svgEl("text",{x:px,y:py,"text-anchor":anchor});
    t.textContent=value;
    svg.append(t);
  }
  for(let i=0;i<=4;i++) {
    const n=scale*i/4;
    svg.append(svgEl("line",{x1:left,y1:y(n),x2:right,y2:y(n),class:"guide"}));
    text(left-8,y(n)+4,number(n)+(unit==="%"?"%":""),"end");
  }
  const steps=w>470?4:2;
  for(let i=0;i<=steps;i++){
    const t=begin+(end-begin)*i/steps;
    text(x(t),h-5,stamp(t),i===0?"start":i===steps?"end":"middle");
  }
  for (const [key,cls] of fields) {
    const valid = data.filter(p=>p[key]!=null);
    if(!valid.length) continue;
    const gradient = svgEl("linearGradient",{id:root.id+"-"+key,x1:0,x2:0,y1:0,y2:1});
    const color = getComputedStyle(document.documentElement).getPropertyValue("--"+cls);
    gradient.append(svgEl("stop",{offset:"0%","stop-color":color,"stop-opacity":.16}),
                    svgEl("stop",{offset:"100%","stop-color":color,"stop-opacity":.01}));
    svg.append(gradient);
    const segments = [];
    for (const p of valid) {
      if (!segments.length || p.at-segments.at(-1).at(-1).at>10) segments.push([]);
      segments.at(-1).push(p);
    }
    for(const segment of segments) {
      const line=segment.map((p,i)=>`${i?"L":"M"}${x(p.at)},${y(p[key])}`).join(" ");
      svg.append(svgEl("path",{d:`${line} L${x(segment.at(-1).at)},${bottom} L${x(segment[0].at)},${bottom}Z`,
        fill:`url(#${root.id}-${key})`}),svgEl("path",{d:line,class:`line ${cls}`}));
      const last = segment.at(-1);
      svg.append(svgEl("circle",{cx:x(last.at),cy:y(last[key]),r:3.5,class:`dot ${cls}`}));
    }
  }
  for (const c of markers) {
    if(c.opened<begin || c.opened>end) continue;
    const line=svgEl("line",{x1:x(c.opened),x2:x(c.opened),y1:top,y2:bottom,class:"incidentMark"});
    const title=svgEl("title");title.textContent=`${stamp(c.opened)} · ${label(c.reason)}`;
    line.append(title);svg.append(line);
  }
  const tip = el("div",null,"tip");
  tip.hidden=true;
  root.replaceChildren(svg,tip);
  root.onpointermove = e=>{
    const px=e.clientX-root.getBoundingClientRect().left;
    const nearest=data.reduce((a,p)=>Math.abs(x(p.at)-px)<Math.abs(x(a.at)-px)?p:a);
    tip.textContent=stamp(nearest.at)+"\n"+fields.map(([k])=>`${label(k)} : ${number(nearest[k])} ${unit}`).join("\n");
    tip.hidden=false;
    tip.style.left=Math.max(0,Math.min(w-tip.offsetWidth,px+8))+"px";
  };
  root.onpointerleave=()=>tip.hidden=true;
}
function hostCharts() {
  plot($("hostChart"),state.data.points,[["cpu","cpu"],["ram","ram"]],"%");
  const points = state.data.points.map(v=>({...v,incoming:v.incoming==null?null:v.incoming/1024,
                                            outgoing:v.outgoing==null?null:v.outgoing/1024}));
  const peak = Math.max(...recent(points).map(p=>Math.max(p.incoming,p.outgoing)),0);
  const unit = peak>=1024 ? "Mo/s":"Ko/s";
  if (peak>=1024) for(const p of points) {
    if (p.incoming!=null) p.incoming/=1024;
    if (p.outgoing!=null) p.outgoing/=1024;
  }
  $("netChart").previousElementSibling.querySelector("h2").textContent = `Trafic réseau · ${unit}`;
  plot($("netChart"),points,[["incoming","rx"],["outgoing","tx"]],unit);
}
function appsTable(apps) {
  return rows("Applications",["Application","État","Mesures / min","P95 · 1 min","Échecs · 1 min","Dernier signal",""],
    apps.map(a=>{
      const title=btn(null,()=>openApp(a.key),"identity");
      title.dataset.key=a.key;
      const text=el("span",a.name);
      text.append(el("small",a.url || a.namespace));
      if(a.health) text.append(el("small",`Sonde locale : ${label(a.health.state)} · ${stamp(a.health.at)}`));
      title.append(glyph(a.url?"pulse":"box"),text);
      const errors=el("span",a.url?`Échecs sonde : ${ratio(a.probe_failures,a.probe_count)}`:`5xx : ${ratio(a.server_errors,a.responses)}`);
      if(a.url) errors.append(el("small",`HTTP 5xx : ${ratio(a.server_errors,a.responses)} · Transport : ${a.transports}`));
      return [title,status(appStatus(a)),a.count,duration(a.p95),errors,stamp(a.at),
        group("actions",btn("Détails",()=>openApp(a.key)),coverageButton(a))];
    }));
}
function ratio(count,total) {
  return total?`${count}/${total} (${pct(count/total)})`:"—";
}
function logTable(logs,query="") {
  if (!logs.length) return empty("Aucun événement correspondant. Vérifiez les filtres ou la collecte.");
  return rows("Événements",["Heure","Niveau","Application","Service","Message","Durée",""],
    logs.map(r=>{
      const b=btn("Ouvrir",()=>openLog(r));
      b.dataset.key=r.id;
      return [el("span",stamp(r.at),"mono"),el("span",r.level==="error"?"ERREUR":label(r.level),"level "+r.level),
         appName(r.app),"operation" in r?`${r.service} · ${r.operation || "Non attribuée"}`:r.service,
         highlight(r.message,query),duration(r.fields?.duration_ms),b];
    }));
}
function openLog(r) {
  const links = [];
  if (r.incident) links.push(btn("Examiner l’incident",()=>openCase(r.incident),"primary"));
  if (r.trace) links.push(btn("Suivre la trace",()=>{
    $("dialog").close();
    const target="logs/"+r.app;
    history.replaceState(null,"","#"+target);
    route();
    $("search").value=r.trace;
    render();
  }));
  modal("Détail de l’événement",el("p",r.message),pair("Application",appName(r.app)),pair("Service",r.service),
    pair("Heure",instant(r.at)),pair("Niveau",r.level==="error"?"Erreur":label(r.level)),
    ...Object.entries(r.fields || {}).map(([k,v])=>pair(label(k),measure(k,v))),
    ...(r.trace?[pair("Trace locale",r.trace)]:[]),el("pre",r.event || r.id),group("actions",...links));
}
function contractView(p) {
  const items = [pair("Périmètre",p.namespace),pair("Composants",Object.keys(p.nodes).length),
    pair("Contrôles",p.checks.length),pair("Codes documentés",p.signatures.length)];
  if (p.api_document) {
    const spec=p.api_document;
    items.push(pair("Document OpenAPI",`${spec.title} · ${spec.document_version}`),
      pair("Version de l’API",spec.api_version || "Non précisée"),
      pair("Service déployé",spec.release?`${spec.service} · ${spec.release}`:"Association à compléter"));
    if(!spec.service) {
      const list=el("details");
      list.append(el("summary",`Opérations à associer · ${spec.operations.length}`));
      for(const op of spec.operations) list.append(el("p",op));
      items.push(list);
    }
  }
  if(p.health_probe) items.push(pair("Sonde indépendante",`${p.health_probe.url} · ${p.health_probe.threshold} ms`));
  if(p.transformations?.length) {
    const d=el("details");
    d.append(el("summary",`Interprétations à vérifier · ${p.transformations.length}`));
    for (const change of p.transformations) {
      const source=p.references[change.ref];
      d.append(group("sourceLine",el("small",`${source.file} · ${source.locator}`),
        el("p",source.statement),el("code","→ "+change.normalized)));
    }
    items.push(d);
  }
  for (const [name,check] of Object.entries(p.lock_checks || {})) {
    const doc=p.references[check.ref];
    items.push(group("sourceLine",el("strong",`${name} · Attente de verrou ≥ ${duration(check.threshold_ms)}`),
      el("small",`${doc.file} · ${doc.locator}`),el("p",doc.statement)));
  }
  if (p.endpoints?.length) {
    const d=el("details");
    const endpoints=new Map(p.endpoints.map(e=>[e.ref,e]));
    d.append(el("summary",`Opérations OpenAPI · ${endpoints.size}`));
    for (const endpoint of endpoints.values()) d.append(pair(endpoint.node,endpoint.operation));
    items.push(d);
  }
  for(const c of p.checks) {
    const d = el("details");
    d.append(el("summary",`${c.service} · ${label(c.metric)} ${c.breach} ${measure(c.metric,c.threshold)}`),
      el("p",`${c.field} · minimum ${c.minimum} mesure(s) sur ${c.window_s} s`));
    for (const ref of c.refs) {
      const doc = p.references[ref];
      d.append(el("p",`${doc.file} · ${doc.locator}`),el("pre",doc.statement));
    }
    items.push(d);
  }
  for(const c of p.signatures) items.push(pair(`${c.node} · ${c.code}`,c.description));
  for(const c of p.instructions) items.push(pair(c.node,c.instruction));
  if (p.gaps.length) {
    const d=el("details",null,"notice");
    d.append(el("summary",`${p.gaps.length} point(s) à vérifier`));
    const explanations={unknown_dependency:"Dépendance non déclarée",undocumented_version:"Version manquante",
      no_documented_checks:"Aucun contrôle",unparsed:"Passage non interprété",missing_service:"Service non identifié",
      mapping_required:"Associez le service OpenAPI et sa version déployée.",
      probe_only_coverage:"Seule la disponibilité de la sonde est contrôlée.",
      invalid_unit_or_value:"Valeur ou unité non reconnue",no_runnable_checks:"Aucun contrôle utilisable",
      pool_needs_occupancy_and_wait:"Occupation et attente nécessaires"};
    for (const g of p.gaps) {
      const source=p.references[g.ref] || g;
      d.append(el("p",[g.node,source.file,source.locator,explanations[g.reason] || g.reason].filter(Boolean).join(" · ")));
    }
    items.push(d);
  }
  return items;
}
function appMap(p,topology) {
  const items = [];
  const observed=topology?.links || [];
  if (topology?.retained) {
    items.push(pair("Segments récents",topology.retained),pair("Parents manquants",topology.missing_parents));
  }
  for (const [name,data] of Object.entries(p.nodes)) {
    items.push(pair(name,`${label(data.kind)} · ${data.version || "version inconnue"}`));
  }
  const extra=observed.filter(e=>e.status==="observed_only").map(e=>({...e,relation:"calls"}));
  for (const e of [...p.edges,...extra]) {
    const hit=e.relation==="calls" && observed.find(o=>o.source===e.source && o.target===e.target);
    const row=group("pathRow",group(hit?"flow observed":"flow",el("span",e.source),el("small",label(e.relation)),icon("right"),el("span",e.target)));
    if (hit) row.append(badge(`${hit.status==="corroborated"?"Corroboré":"Observé, non déclaré"} · ${hit.count} trace(s)`,
      hit.status==="corroborated"?"":"warn"));
    else row.append(badge("Déclaré uniquement","neutral"));
    items.push(row);
  }
  for (const h of p.dependency_hints || []) items.push(el("p",`Indice de démarrage : ${h.node} dépend de ${h.target}.`));
  if (!p.edges.length && !observed.length) items.push(el("p","Aucune dépendance déclarée ou observée."));
  return items;
}
function readFile(file) {
  return new Promise((resolve,reject)=>{
    const reader=new FileReader();
    reader.onload=()=>resolve(reader.result.split(",")[1]);
    reader.onerror=()=>reject(new Error("Lecture du fichier impossible."));
    reader.readAsDataURL(file);
  });
}
function telemetryFields(p,key) {
  const items=[el("h3","Mesures à fournir"),el("p","Envoyez chaque mesure avec le nom et la version du service.")];
  for (const [name,fields] of Object.entries(p.required)) {
    if (!fields.length || !p.nodes[name].version) continue;
    items.push(pair(`${name} · ${p.nodes[name].version}`,fields.join(", ")));
    if (p.lock_checks?.[name]) items.push(el("p",`Pour vérifier une contention sur ${name}, ajoutez aiops.db.lock_wait_ms au segment de la requête.`));
  }
  items.push(el("h3","OpenTelemetry · HTTP JSON"),el("p","En-tête X-AiOps: live · ajouter /v1/traces, /v1/logs ou /v1/metrics à cette base."),
    el("pre",`${location.origin}/api/apps/${key}`));
  return items;
}
function register(draft=null) {
  modal(draft?"Reprendre le brouillon":"Ajouter une application",$("register").content.cloneNode(true));
  const form=$("newApp"),fields=form.elements,submit=$("submitApp");
  const save=$("saveDraft");
  let reviewed=null, revision=0,ready=false;
  fields.name.oninput=()=>{
    if (fields.key.dataset.manual) return;
    fields.key.value=fields.name.value.normalize("NFD").replace(/[\u0300-\u036f]/g,"").toLowerCase()
       .replace(/[^a-z0-9]+/g,"-").replace(/^[^a-z]+/,"").slice(0,40);
  };
  fields.key.oninput=()=>fields.key.dataset.manual="yes";
  fields.type.onchange=()=>{
    const docs=fields.type.value!=="http";
    $("httpFields").hidden=$("httpFields").disabled=fields.type.value==="docs";
    $("docFields").hidden=$("docFields").disabled=!docs;
    if(docs && !fields.namespace.value && fields.key.value) fields.namespace.value=`local/live/service/${fields.key.value}`;
  };
  form.oninput=()=>{
    revision++;
    reviewed=null;
    save.hidden=true;
    ready=false;
    $("preview").replaceChildren();
    submit.textContent="Vérifier les règles";
  };
  if(draft) {
    fields.type.value=draft.url?"combined":"docs";
    fields.type.options[0].disabled=true;
    for(const key of ["name","key","namespace","url","threshold","service","release","api_version","timeout_ms"])
      fields[key].value=draft[key]??"";
    fields.key.readOnly=true;
    fields.key.dataset.manual="yes";
    fields.discover.checked=draft.discover;
    fields.files.required=false;
    $("fileHint").textContent="Sans nouvel import, les éléments extraits sont conservés. Sélectionner des fichiers remplace tous les documents.";
    $("binding").open=!!draft.service;
    fields.type.onchange();
  }
  save.onclick=()=>guarded(save,async token=>{
    if(!reviewed) return;
    submit.disabled=true;
    try {
      await api("drafts",reviewed);
      if(state.modal!==token) return;
      $("dialog").close();navigate("apps");await refresh();
    } finally {submit.disabled=false;}
  });
  form.onsubmit=e=>{
    e.preventDefault();
    guarded(submit,async token=>{
      if (reviewed && ready) {
        save.hidden=true;
        const config=await api("apps",reviewed);
        if (state.modal!==token) return;
        $("dialog").close();
        state.paused=false;
        await refresh();
        navigate("apps");
        openApp(config.key);
        return;
      }
      const startRevision=revision,data={name:fields.name.value,key:fields.key.value};
      if(draft) data.revision=draft.revision;
      if (fields.type.value!=="docs") {
        data.url=fields.url.value;
        data.threshold=Number(fields.threshold.value);
      }
      if (fields.type.value!=="http") {
        for(const key of ["service","release","api_version"])
          if(fields[key].value.trim()) data[key]=fields[key].value.trim();
        if(fields.timeout_ms.value) data.timeout_ms=Number(fields.timeout_ms.value);
        data.namespace=fields.namespace.value;
        data.discover=fields.discover.checked;
        data.documents={};
        const files=[...fields.files.files];
        if (files.length>12 || files.reduce((n,f)=>n+f.size,0)>8*1024*1024) throw new Error("Limite : 12 fichiers et 8 Mio au total.");
        for (const file of files) {
          if (Object.hasOwn(data.documents,file.name)) throw new Error("Deux documents portent le même nom.");
          data.documents[file.name]=await readFile(file);
        }
      }
      const policy=await api("preview",data);
      if (token!==state.modal || startRevision!==revision) return;
      $("preview").replaceChildren(el("h3","Contrat généré"),...contractView(policy),el("h3","Services reconnus"),...appMap(policy));
      ready=!policy.gaps.some(g=>g.reason==="no_runnable_checks");
      save.hidden=!data.documents;
      if (!ready) {
        if(policy.api_document) $("binding").open=true;
        $("preview").append(el("p",policy.api_document?
          "Complétez la correspondance OpenAPI et ajoutez un délai ou une sonde. Vous pouvez aussi enregistrer un brouillon sans collecte.":
          "Ajoutez un service versionné et une limite ou un code d’erreur. Le brouillon reste hors supervision.","notice"));
      } else if (data.documents) $("preview").append(...telemetryFields(policy,data.key));
      reviewed=data;
      submit.textContent=ready?"Démarrer la surveillance":"Vérifier à nouveau";
      submit.scrollIntoView({block:"nearest"});
    });
  };
}
function coverageButton(app) {
  const control=btn("Couverture",()=>openCoverage(app.key));
  control.setAttribute("aria-label","Couverture · "+app.name);
  return control;
}
const coverageLabels={
  unbound:["Version inconnue","Vérifier la version déployée dans le profil."],
  missing:["Sans mesure","Vérifier la méthode HTTP et le modèle de route envoyé."],
  stale:["Mesure périmée","Vérifier le dernier envoi et l’horloge de la source."],
  partial:["Mesure incomplète","Vérifier la présence du statut et de la durée si un délai est défini."],
  sparse:["Peu de mesures","Attendre une seconde observation complète sur cette opération."],
  observed:["Observée","Comparer la dernière réponse aux limites du service."]
};
const scenarioNames={normal:"Trafic normal",transient:"Erreur isolée",outage:"Erreurs persistantes",
  gap:"Collecte interrompue",missing:"Aucune mesure",timeout:"Délai dépassé",unassigned:"Succès non attribués"};

function simulationButton(key,row,result) {
  const run=btn("Simuler hors ligne",()=>guarded(run,async token=>{
    result.textContent="Vérification dans un espace temporaire…";
    try {
      const data=await api(`apps/${key}/simulate`,{operation_id:row.operation_id});
      if(token!==state.modal) return;
      const count=data.results.filter(r=>r.passed).length;
      const table=rows("Essais isolés",["Scénario","Attendu","Obtenu","Bilan"],data.results.map(r=>[
        scenarioNames[r.scenario],el("code",r.expected),el("code",r.actual),
        badge(r.passed?"Conforme":"Écart",r.passed?"":"error")]));
      result.replaceChildren(el("h3",`Simulation · ${data.service} · ${data.operation} · ${count}/${data.results.length} conformes`),
        el("p","Une position par étape : - aucun dossier, O ouvert, R résolu, ! doublon. Un silence compte pour une étape."),table);
      result.scrollIntoView({block:"nearest"});
    } catch(err) {
      result.textContent="Simulation interrompue.";
      throw err;
    }
  }));
  run.disabled=viewer() || !row.version;
  run.setAttribute("aria-label",`Simuler hors ligne · ${row.service} · ${row.operation}`);
  return run;
}

async function openCoverage(key) {
  const token=modal("Couverture · "+appName(key),el("p","Lecture des observations…"));
  try {
    const data=await api(`apps/${key}/coverage`);
    if(token!==state.modal) return;
    const ops=data.operations;
    const seen=ops.filter(r=>r.state==="observed").length;
    const probe=data.probe;
    const box=group("coverage",
      group("toolbar",el("strong",`Observations au ${instant(data.at)}`),btn("Actualiser",()=>openCoverage(key))),
      pair("Sonde indépendante",probe?`${label(probe.state)} · ${stamp(probe.at)}`:"Non configurée"),
      el("p","Une sonde disponible ne prouve pas le bon fonctionnement des opérations."));
    if(!ops.length) {
      box.append(empty("Aucune opération déclarée. Pour suivre les routes, associez une spécification OpenAPI à un service versionné."),
        btn("Voir le profil",()=>openApp(key)));
    } else {
      box.append(pair("Au moins deux mesures complètes récentes",`${seen} / ${ops.length}`),
        el("p",`Fenêtre de 60 s · ${data.unattributed} réponses non attribuées · ${data.excluded} observations exclues. Une opération observée peut être en échec.`),
        el("p","Contrôle : deux erreurs 5xx ou deux dépassements consécutifs. Le délai individuel vient du service. La simulation utilise uniquement des données synthétiques, sans requête à la cible."));
      if(data.buffer_full) box.append(el("p","Mémoire pleine : les comptages peuvent être incomplets.","notice"));
      const list=el("div");
      const result=el("div",null,"simulation");
      result.setAttribute("role","status");
      function show(page) {
        result.replaceChildren();
        const chunk=ops.slice(page*8,page*8+8);
        const table=rows("Couverture HTTP",["Opération et objectif","Mesures · 60 s","Vérification"],chunk.map(r=>{
          const [stateText,next]=coverageLabels[r.state];
          const name=group("",el("strong",r.operation),el("small",`${r.service} · ${r.version || "—"}`),
            el("small",r.timeout_ms==null?"5xx · délai non défini":`5xx · durée < ${duration(r.timeout_ms)}`));
          if(r.critical) name.prepend(badge("Critique","warn"));
          const samples=group("",badge(stateText,r.state==="observed"?"neutral":"warn"),
            el("small",`${r.complete} complètes / ${r.count}`),el("small",stamp(r.at)));
          if(r.at!=null) samples.append(el("small",`HTTP ${r.status??"—"} · ${duration(r.duration_ms)}`));
          const checks=group("",el("p",next));
          if(r.incident) checks.prepend(btn("Incident ouvert",()=>{
            $("dialog").close();navigate("incidents",key+"/"+r.incident);
          },"danger"));
          checks.append(simulationButton(key,r,result));
          return [name,samples,checks];
        }));
        list.replaceChildren(table);
        if(ops.length>8) {
          const prev=btn("Précédent",()=>show(page-1)),next=btn("Suivant",()=>show(page+1));
          prev.disabled=page===0;next.disabled=(page+1)*8>=ops.length;
          list.append(group("pager",prev,el("span",`${page+1} / ${Math.ceil(ops.length/8)}`),next));
          table.focus();
        }
      }
      box.append(list,result);
      show(0);
    }
    $("body").replaceChildren(box);
  } catch(err) {
    if(token===state.modal) {
      $("dialogError").textContent=errorText(err);
      $("body").replaceChildren(btn("Réessayer",()=>openCoverage(key)));
    }
  }
}
async function openApp(key) {
  const token=modal(appName(key),el("p","Chargement…"));
  try {
    const data=await api(`apps/${key}`);
    if (token!==state.modal) return;
    const children=[pair("Source",data.url || (data.policy.health_probe?
      "Télémétrie et sonde locale":"Télémétrie applicative"))];
    if (!data.url) {
      const p=data.policy;
      const service=Object.keys(p.required).find(k=>p.nodes[k].version && p.required[k].length)
        || Object.keys(p.required).find(k=>p.nodes[k].version);
      if(p.health_probe) {
        const health=state.data.apps.find(a=>a.key===key)?.health;
        children.push(pair("Dernière sonde",health?.at?`${label(health.state)} · ${health.error || "HTTP "+health.status} · ${duration(health.duration_ms)} · ${stamp(health.at)}`:"En attente"),
          el("p","La sonde est indépendante du trafic et ne clôt pas les incidents applicatifs."));
      }
      const sample={namespace:p.namespace,service,version:p.nodes[service].version,id:"id-unique",at:"ISO-8601 UTC"};
      children.push(el("h3","Connecter les mesures"),el("p","Ajouter une ligne JSON par événement dans ce fichier local :"),
        el("pre","artifacts/live/"+data.inbox),el("p",`Ou POST /api/apps/${key}/events · en-têtes X-AiOps: live et Content-Type: application/json.`),
        el("pre",JSON.stringify(sample,null,2)),...telemetryFields(p,key),
        el("p","Attributs de ressource à fournir pour chaque service :"),
        el("pre",`service.namespace = ${p.namespace}\nservice.name = ${service}\nservice.version = ${p.nodes[service].version}`),
        el("h3","Suivre un fichier texte sur ce poste"),el("p","Remplacez le chemin et le service. Seules les nouvelles lignes sont lues."),
        el("pre",`python -m ops86.forward ${key} ${service} --port ${location.port} --follow "C:\\Logs\\service.log"`));
    }
    const actions=group("actions",btn("Couverture",()=>openCoverage(key)));
    for (const v of ["live","logs","learning"]) actions.append(btn(pages[v][0],()=>{
      $("dialog").close();navigate(v,key);
    }));
    children.push(actions,el("h3","Documentation et limites"),...contractView(data.policy));
    if (key!=="aiops" && !viewer()) {
      const remove=btn("Retirer de la supervision",()=>{
        const confirm=btn("Confirmer le retrait",()=>guarded(confirm,async()=>{
          await api("apps/"+key,null,"DELETE");
          $("dialog").close();navigate("apps");await refresh();
        }),"danger");
        modal("Retirer "+data.name,el("p","Supprime le suivi et l’historique des incidents de cette application. Les fichiers de collecte et le journal d’apprentissage restent locaux."),group("actions",confirm));
      },"danger");
      children.push(group("actions",remove));
    }
    $("body").replaceChildren(...children);
  } catch(err) { if (token===state.modal) $("dialogError").textContent=errorText(err); }
}
const forecastMeasure=(f,v)=>v==null?"—":f.app==="host"?percent(v):measure(f.field,v);
const targetName=item=>[appName(item.app),item.service==="machine"?label(item.field):item.service,item.operation].filter(Boolean).join(" · ");
function forecastHistory(items) {
  if (!items.length) return empty("Les prévisions terminées apparaîtront ici avec leur motif de clôture.");
  return group("",...items.map(f=>{
    const style=f.outcome==="crossed"?"error":"neutral";
    const end=f.final==null?"aucune mesure finale fiable":`à la clôture : ${forecastMeasure(f,f.final)}`;
    return group("reportRow",group("toolbar",el("strong",targetName(f)),group("toolbar",
      badge(label(f.initial_band),"warn"),icon("right"),badge(label(f.outcome),style),
      ...(f.stable_at?[icon("right"),badge("Stabilisé")]:[]))),
      el("p",`${label(f.field)} : ${forecastMeasure(f,f.initial)} · seuil : ${forecastMeasure(f,f.threshold)} · ${end}`),
      ...(f.stable_at?[el("p",`Trois relevés sous le seuil · ${forecastMeasure(f,f.stable_value)} à ${stamp(f.stable_at)}`)]:[]),
      el("small",`${instant(f.started)} → ${instant(f.ended)} · horizon initial : ${number(f.initial_eta)} s`));
  }));
}
function proposals(data) {
  return [...data.incidents,...data.forecasts,...data.forecast_history].filter(f=>f.proposal)
    .sort((a,b)=>(b.proposal.closed || b.proposal.created)-(a.proposal.closed || a.proposal.created));
}
const labNames={
  pressure:"File sous pression",stall:"Réserve sans progression",benign:"Charge bénigne",
  pending:"Décision attendue",preparing:"Préparation",active:"Réserve active",verifying:"Vérification",
  declined:"Refusé",abstained:"Abstention",expired:"Expiré",verified:"Gain vérifié",rolled_back:"Réserve retirée",failed:"Non vérifié",
  deadline_risk:"Risque de retard",no_benefit:"Le traitement normal suffit",human_approval:"Accord de l’opérateur",
  human_refusal:"Aucun démarrage",approval_timeout:"Délai d’accord dépassé",standby_started:"Un consommateur temporaire",
  no_progress:"Aucun progrès de la réserve",degradation:"Dégradation observée",operator_stop:"Arrêt demandé",
  drained:"File vidée sur trois relevés",lease_expired:"Budget épuisé",shutdown:"Fermeture du laboratoire",
  baseline_restored:"Retour à la capacité initiale",worker_error:"Erreur du consommateur",
  receipt_mismatch:"Reçus incomplets ou incohérents",fewer_late_jobs:"Moins de tâches en retard"
};
function labButton(text,body,uid,style="") {
  const b=btn(text,async()=>{
    if (state.labBusy) return;
    state.labBusy=true;
    b.disabled=true;
    try {
      const lab=await api("lab/queue"+(uid?"/"+uid:""),body);
      state.data.sandbox=lab;
      if(state.paused) {
        state.paused=false;
        $("pauseButton").replaceChildren(icon("pause"));
        $("pauseButton").title="Suspendre l’affichage";
        $("pauseButton").setAttribute("aria-label","Suspendre l’affichage");
      }
      render();
    } catch(err) {modal("Essai interrompu",el("p",errorText(err)));}
    finally {state.labBusy=false;b.disabled=false;}
  },style);
  b.dataset.key=(uid || "new")+text;
  return b;
}
function labView(lab) {
  const item=lab.current;
  const box=group("pad",el("p","Lots fixes · deux files locales identiques et un renfort temporaire. Cet essai isolé est distinct de la simulation FIFO-1 sur télémétrie."));
  if(item) {
    const pending=item.state==="pending",running=["preparing","active"].includes(item.state);
    const title=labNames[item.scenario];
    box.append(group("trialHead",el("strong",title),badge(labNames[item.state],item.state==="verified"?"":pending?"warn":"neutral")),
      group("trialBlock",el("p",`${item.target} · ${item.owner} · ${item.count} tâches · échéance ${item.deadline_s} s`),
        el("p",`Estimation avant essai : ${item.projected_passive} retard(s) sans renfort, ${item.projected_trial} avec renfort.`),
        el("p",`Préparation ${number(item.setup_s)} s · un consommateur pendant ${item.lease_s} s au maximum. Arrêt sur vidage, absence de progrès, dégradation ou expiration.`)));
    if(pending) {
      box.append(el("p",`Accord valable jusqu’à ${stamp(item.expires)}. Les deux files démarrent à la validation.`),
        group("actions labButtons",labButton("Approuver et lancer l’essai",{decision:"approved"},item.id,"primary"),
          labButton("Refuser",{decision:"declined"},item.id)));
    }
    if(item.decision==="approved") {
      const lanes=group("trialCompare");
      for(const [key,title] of [["passive","Témoin sans renfort"],["trial","File expérimentale"]]) {
        const bar=el("progress");
        bar.max=item.count;bar.value=item.progress[key];bar.setAttribute("aria-label",title);
        const outcome=item.outcome?.[key];
        lanes.append(group("trialLane",el("strong",title),bar,el("small",`${bar.value} / ${bar.max} reçus`+
          (outcome?` · ${outcome.late} retard(s) · ${number(outcome.finish_s)} s`:""))));
      }
      box.append(lanes,el("p",`Réserve : ${item.reserve_done} tâche(s) terminée(s) · coût ${number(item.cost_s)} s-consommateur.`));
      if(running) box.append(group("actions labButtons",labButton("Arrêter la réserve",{decision:"stop"},item.id,"danger")));
      if(item.outcome?.verified) box.append(el("strong",`Reçus rapprochés · écart de retards (témoin − essai) : ${item.outcome.saved}.`));
      if(item.rollback) box.append(el("p",`Réserve retirée : ${labNames[item.rollback] || item.rollback}. `+
        (item.outcome?.verified && item.outcome.saved>0?"Moins de retards sur ce lot.":"Aucune amélioration vérifiée.")));
    }
    box.append(el("h3","Chronologie de l’essai"));
    for(const event of item.timeline) box.append(group("trialEvent",el("time",stamp(event.at)),el("strong",labNames[event.state]),el("span",labNames[event.reason])));
  }
  if(!item || !["pending","preparing","active","verifying"].includes(item.state)) {
    box.append(el("h3",item?"Nouvel essai":"Préparer un essai"),
      group("actions labButtons",...["pressure","stall","benign"].map(k=>labButton(labNames[k],{scenario:k},null,k==="pressure"?"primary":""))));
  }
  if(lab.history.length) {
    const d=el("details");
    d.append(el("summary",`Essais précédents · ${lab.history.length}`));
    for(const h of lab.history) d.append(pair(`${stamp(h.created)} · ${labNames[h.scenario]}`,
      labNames[h.state]+(h.outcome?.verified?` · écart ${h.outcome.saved} · coût ${number(h.cost_s)} s`:"")));
    box.append(d);
  }
  return panel("Laboratoire V9 · réserve FIFO",box);
}
function reserveView(items) {
  const box=group("pad",el("p","Projection à débits constants · simulation sans permission d’exécution."));
  for(const p of items) {
    box.append(group("trialBlock",el("strong",targetName(p)),
      el("p",p.strategy==="contain"?"Limiter la croissance · vidage non garanti":"Résorber la file · estimation"),
      el("p",`${p.depth} tâches · âge ${number(p.age)} s · seuil ${number(p.deadline_s)} s · franchissement projeté dans ${number(p.eta)} s`),
      el("p",`Entrées ${number(p.arrivals)}/s · sorties ${number(p.throughput)}/s · capacité de réserve déclarée ${number(p.capacity)}/s`),
      el("p",`Après ${p.setup} s de préparation et ${p.worker_seconds} s de renfort : ${number(p.assisted_depth)} tâches estimées contre ${number(p.passive_depth)} sans renfort.`),
      ...(p.strategy==="contain"?[el("p",`Délai de service projeté en fin de bail : ${number(p.assisted_wait_s)} s avec renfort, ${number(p.passive_wait_s)} s sans renfort.`)]:[]),
      el("p","Responsable : exploitant de la file. Vérifier les reçus, puis retirer le renfort en cas de dégradation ou à expiration.")));
  }
  return panel("Scénarios de capacité · observation",box);
}
function labEntry() {
  const anchor=el("a","Ouvrir le laboratoire local");
  anchor.href="http://127.0.0.1:8793/#prevention";
  anchor.target="_blank";
  anchor.rel="noopener";
  return panel("Laboratoire de prévention",group("pad",
    el("p","Tester le renfort d’une file synthétique et comparer les retards à un témoin indépendant."),
    el("pre","python -m lab9.demo"),anchor));
}
function studyView(study) {
  const titles={progressive:"Progressif",progressive_impaired:"Progressif dégradé",shock:"Brusque",shock_impaired:"Brusque dégradé",
    moderate:"Modérée",growing:"Croissante",severe:"Forte",fixed:"Fixe · 300 s",delayed:"Départ différé",
    staged:"Deux paliers",feedback:"Retrait sur mesure",passive:"Sans renfort",
    recovery:"Gain de durée inférieur à 30 %",additional_episodes:"Épisodes supplémentaires",late_jobs:"Trop de tâches en retard",
    net_prevention:"Gain net incertain",support:"Échantillon insuffisant"};
  const detail=el("details",null,"studyDetails");
  detail.append(el("summary","Résultats par régime et stratégies apprises"));
  const records=Object.entries(study.regimes);
  const worse=records.filter(([,r])=>r.late>r.feedback_late).length;
  detail.append(rows("Comparaison des trajectoires simulées",["Régime","Épisodes témoins","Évités","Ajoutés","Gain de durée","Retards avant → après"],
    records.map(([key,r])=>[titles[key],r.episodes,r.prevented,r.extra,pct(r.gain),`${number(r.passive_late)} → ${number(r.late)}`])));
  for(const [key,r] of records) {
    const ci=r.net_95?` · gain net à 95 % : ${pct(r.net_95[0])} à ${pct(r.net_95[1])}`:"";
    detail.append(el("p",`${titles[key]} · ${r.pairs} paires${ci} · ${number(r.cost)} s-consommateur`),
      el("p",`${r.control_starts} démarrages simulés sur ${r.controls} témoins sans incident. Retards avec retrait sur mesure seul : ${number(r.feedback_late)}.`));
    if(r.failures.length) detail.append(el("p",r.failures.map(k=>titles[k]).join(" · "),"notice"));
  }
  detail.append(el("h3","Sélection sur les paires de développement"));
  for(const [key,r] of Object.entries(study.model)) detail.append(pair(`Pression ${titles[key].toLowerCase()} · ${r.pairs} paires`,titles[r.choice]));
  return panel("Qualification simulée V9 · étude reserve01",group("pad",
    badge(study.decision==="hold"?"Critères non atteints":"Revue indépendante requise","warn"),
    el("p",`Simulations appariées · observation seule. Le gain de durée inclut les épisodes évités. La stratégie apprise entraîne plus de retards que le retrait sur mesure seul dans ${worse} régime(s) sur ${records.length}.`),detail));
}
function preventionList(items,pending) {
  if (!items.length) return empty(pending?"Aucun plan en attente de décision.":"Aucune décision enregistrée.");
  return group("",...items.map(item=>{
    const p=item.proposal;
    const basis=p.basis || item.investigation?.summary || `Projection : ${label(item.field)} à ${forecastMeasure(item,item.value)} · seuil ${forecastMeasure(item,item.threshold)}.`;
    const available=eligible(item) && state.online && !state.paused;
    const row=group("reportRow",group("toolbar",el("strong",targetName(item)),badge(pending&&!available?"Suspendu":label(p.state),pending?"warn":"neutral")),
      el("small",`${item.field?"Prévision":"Incident"} · ${instant(p.created)}`),el("h3","Prévention à étudier"),sourceTag("catalogue"),el("p",p.plan,"focus"));
    if(item.id===state.target) {
      row.classList.add("selectedPlan");
      row.tabIndex=-1;
      row.setAttribute("aria-label","Plan sélectionné : "+targetName(item));
    }
    if (!pending) {
      row.append(el("small",`${p.state==="expired"?"Plan expiré sans décision":"Décision enregistrée · non exécutée"} · ${instant(p.closed)}`));
      return row;
    }
    const freshness=item.review?.at?`Dernier signal concordant : ${instant(item.review.at)}`:"Aucun signal concordant récent.";
    row.append(el("p",available?freshness:freshness+" Approbation suspendue jusqu’à confirmation en direct.",available?"":"notice"),
      sourceTag("rules"),el("p",basis),group("decision",pair("Objectif envisagé",p.benefit),pair("Risque possible",p.risk),pair("Vérification",p.verification)));
    const actions=group("actions");
    if(item.investigation) actions.append(btn("Voir les preuves",()=>openCase(item.id),"link"));
    for (const [decision,text] of [["approved","Approuver le plan"],["declined","Refuser"]]) {
      const control=btn(text,()=>{
        const confirm=btn("Confirmer",()=>guarded(confirm,async token=>{
          const result=await api("prevention/"+item.id,{decision});
          if(token!==state.modal) return;
          $("dialog").close();
          const latest=proposals(state.data).find(i=>i.id===item.id);
          if(latest) latest.proposal=result;
          render();
          await refresh();
        }),"primary");
        modal(text,el("strong",targetName(item)),el("p",p.plan),el("p",freshness),el("p","La décision sera enregistrée sur ce poste. Le service ne sera pas modifié."),
          group("actions",confirm,btn("Annuler",()=>$("dialog").close())));
        if (decision==="approved") confirm.dataset.approval=item.id;
      },decision==="approved"?"primary":"");
      control.disabled=viewer() || decision==="approved" && !available;
      if(decision==="approved") control.classList.add("approval");
      control.dataset.key=item.id+decision;
      actions.append(control);
    }
    row.append(actions);
    return row;
  }));
}
function evidenceLine(inquiry,ref,caption="") {
  const entry=inquiry.entries[ref];
  return group("sourceLine",el("small",`${caption} [${ref}] · ${entry.service}`),el("div",entry.text));
}
function caseFindings(c) {
  const inquiry=c.inquiry;
  const box=group("findings",el("h3","Hypothèses et contre-indices"));
  for (const h of inquiry.candidates) {
    const panel=el("details");
    const title=el("summary",`${h.title} · ${h.service} `);
    title.append(badge(label(h.state),h.state==="supported"?"":h.state==="opposed"?"warn":"neutral"));
    panel.append(title);
    for (const [key,caption] of [["path","Appel vérifié"],["support","Indice favorable"],["against","Contre-indice"]]) {
      for (const ref of h[key]) panel.append(evidenceLine(inquiry,ref,caption));
    }
    if(h.missing.length) panel.append(el("p","À mesurer : "+h.missing.map(label).join(", ")));
    if(h.state==="unlinked") panel.append(el("p","Lien parent-enfant non établi pour cette requête."));
    box.append(panel);
  }
  if (!inquiry.candidates.length) box.append(el("p","Aucune hypothèse vérifiable."));
  const agents=el("details");
  agents.append(el("summary",`Sources de l’enquête · ${Object.keys(inquiry.entries).length} éléments`));
  for (const [agent,refs] of Object.entries(inquiry.agents)) {
    const probe=agent==="documents" && c.provenance?.measurement==="probe";
    agents.append(el("h3",`${probe?"Configuration de la sonde":label(agent)} · ${refs.length}`));
    if (!refs.length) agents.append(el("p","Aucun élément attribuable à la confirmation."));
    for (const ref of refs) {
      const entry=inquiry.entries[ref];
      const row=evidenceLine(inquiry,ref);
      if (agent==="documents") row.append(el("pre",c.evidence.citations[entry.source]?.statement || "Passage non vérifiable."));
      agents.append(row);
    }
  }
  box.append(agents);
  return box;
}
function evidenceChat(c,ids=[c.id]) {
  if(viewer()) return el("p","Accès en lecture seule. Les questions sont réservées aux opérateurs.");
  const uid=c.id;
  const multiple=ids.length>1;
  const elapsed=ms=>ms>=1000?`${number(ms/1000)} s`:duration(ms);
  const engine=select(["nvidia","local","off"].map(k=>[k,label(k)]));
  if(c.nvidia_configured===false) {
    engine.options[0].disabled=true;
    engine.options[0].textContent="NVIDIA · clé absente";
  }
  engine.value=state.chatProvider || c.chat_provider || "off";
  if(state.data.offline) {
    engine.value="off";
    engine.disabled=true;
  }
  if(engine.selectedOptions[0]?.disabled) engine.value="off";
  engine.onchange=()=>{state.chatProvider=engine.value;};
  engine.setAttribute("aria-label","Conseiller");
  const chat=el("div"),form=el("form",null,"askForm"),input=el("input"),send=el("button","Envoyer","primary");
  chat.setAttribute("role","log");
  chat.setAttribute("aria-label","Échanges sur la sélection");
  input.placeholder=multiple?"Comparer les incidents…":"Votre question sur cet incident…";
  input.setAttribute("aria-label","Question sur les mesures");
  input.required=true;input.maxLength=400;input.autocomplete="off";
  form.append(input,send);
  const history=el("details"),turns=c.conversation || [];
  const clear=btn("Effacer la conversation",()=>guarded(clear,async ()=>{
    const generation=++state.agentGeneration;
    try {
      if(!multiple) {
        await api(`incidents/${uid}/conversation`,null,"DELETE");
        c.conversation=[];
        state.caseCache.delete(uid);
      }
      if(generation!==state.agentGeneration) return;
      chat.replaceChildren();history.remove();clear.hidden=true;
    } catch(err) {chat.append(el("p",errorText(err),"notice"));}
  }),"link");
  clear.hidden=!turns.length;
  history.append(el("summary",`Échanges précédents · ${turns.length}`));
  for(const turn of turns) {
    const row=group("reply",el("strong",`${label(turn.topic)} · ${instant(turn.at)}`),
      sourceTag(turn.origins?.facts || "legacy"),el("div",turn.text));
    for(const key of ["steps","interpretation","verification","recovery"]) {
      if(turn[key]) row.append(sourceTag(turn.origins[key],turn.provider),
        el("div",key==="steps"?turn.steps.join("\n"):turn[key]));
    }
    if(turn.origins && !["validated","local"].includes(turn.status))
      row.append(el("small",`${label(turn.provider)} · repli local.`));
    if(turn.elapsed_ms!=null) row.append(el("small","Délai du conseiller : "+elapsed(turn.elapsed_ms)));
    history.append(row);
  }
  const prompts=multiple?["Ces incidents sont-ils liés ?","Lequel vérifier en premier ?","Comparer les impacts"]:
    ["Pourquoi cette alerte ?","Autres hypothèses ?","Contre-indices ?","Comment résoudre ?","Quel impact ?"];
  const examples=group("actions",...prompts.map(q=>
    btn(q,()=>ask(q))));
  function ask(question) {
    if (send.disabled || !question.trim()) return;
    const provider=engine.value;
    const generation=state.agentGeneration;
    const pending=el("div",null,"reply");
    if (c.impact_preview && /\b(impacts?|conséquences?)\b/i.test(question))
      pending.append(el("strong","Impact mesuré"),el("div",c.impact_preview));
    const progress=el("small",provider==="off"?"Lecture des preuves…":`Analyse des preuves avec ${label(provider)}…`);
    pending.append(progress);
    const started=performance.now();
    const timer=provider==="off"?null:setInterval(()=>{
      progress.textContent=`${label(provider)} · analyse en cours depuis ${Math.floor((performance.now()-started)/1000)} s`;
    },5000);
    chat.append(el("div",question,"reply mine"),pending);
    input.value="";clear.disabled=true;
    pending.scrollIntoView({block:"nearest"});
    guarded(send,async ()=>{
      try {
        const a=await api(`incidents/${multiple?"compare":uid}/ask`,multiple?{ids,question,provider}:{question,provider});
        if(generation!==state.agentGeneration || !chat.isConnected) return;
        clear.hidden=false;
        if(multiple) {
          const response=groupReply(a);
          pending.replaceWith(response);
          response.scrollIntoView({block:"nearest"});
          return;
        }
        state.caseCache.delete(uid);
        const response=group("reply",el("strong",a.topic==="impact"?"Impact mesuré":"Constat local"),el("div",a.facts || a.text));
        const generated=a.origins?.steps==="model" || a.origins?.interpretation==="model";
        if(a.model_selected) response.append(el("small",`Priorité : ${label(a.provider)} · ${elapsed(a.elapsed_ms)} · formulation locale`));
        for(const p of a.procedures || []) response.append(procedureView(c,p));
        if (a.interpretation && generated) {
          response.append(el("strong",`Impact possible · ${label(a.provider)} · ${elapsed(a.elapsed_ms)}`),
            el("div",a.interpretation),el("strong","Vérification proposée · "+label(a.provider)),el("div",a.verification));
        }
        if (!generated && !a.model_selected && a.status!=="local") {
          const reason=({missing_key:"clé absente",timeout:"délai dépassé",rejected:"réponse non conforme",
            rate_limited:"limite atteinte",unauthorized:"accès refusé"})[a.status] || "indisponible";
          response.append(el("small",`${label(a.provider)} : ${reason}. Réponse locale uniquement.`));
        } else if(a.topic==="impact" && !generated) response.append(el("small","Règles locales · sans inférence"));
        if (a.steps.length) {
          const source=generated ? label(a.provider)+(a.elapsed_ms!=null?` · ${elapsed(a.elapsed_ms)}`:"") : origins[a.origins?.steps] || "Règles locales";
          response.append(el("strong","Vérifications · "+source));
          if(a.anchor) response.append(evidenceLine(c.inquiry,a.anchor,"Point de départ"));
          const list=el("ol");
          for (const step of a.steps) list.append(el("li",step));
          response.append(list);
        }
        if (a.recovery) response.append(el("strong","Suivi du rétablissement · règles locales"),el("div",a.recovery));
        if(a.references?.length) {
          const refs=el("details");
          refs.append(el("summary","Preuves · "+a.references.join(", ")));
          for (const ref of a.references) refs.append(evidenceLine(c.inquiry,ref));
          response.append(refs);
        }
        for (const doc of a.sources) {
          if(a.procedures?.some(p=>p.key===doc.ref)) continue;
          const d=el("details");
          d.append(el("summary",`${origins[a.origins?.sources] || "Source"} · ${doc.file} · ${doc.locator}`),el("pre",doc.statement));
          response.append(d);
        }
        pending.replaceWith(response);
        input.focus({preventScroll:true});
        response.scrollIntoView({block:"nearest"});
      } catch(err) {
        if(generation!==state.agentGeneration) return;
        progress.textContent=errorText(err);
        pending.append(btn("Réessayer",()=>ask(question)));
        if (!input.value) input.value=question;
      } finally {
        clearInterval(timer);
        clear.disabled=false;
        for (const b of examples.children) b.disabled=false;
      }
    });
    for (const b of examples.children) b.disabled=true;
  }
  form.onsubmit=ev=>{ev.preventDefault();ask(input.value.trim());};
  return group("evidenceChat",engine,group("chatScroll",
    el("p",multiple?"Comparaison temporaire · aucun historique individuel modifié.":"Huit échanges conservés dans ce dossier. Le conseiller reçoit des catégories anonymisées."),
    ...(turns.length?[history]:[]),examples,chat,clear),form);
}
function openCase(uid) {
  const item=state.data.incidents.find(c=>c.id===uid);
  if (!item) return modal("Incident",el("p","Ce dossier n’est plus disponible."));
  location.hash=`incidents/${item.app}/${uid}`;
}
function caseDetail(item) {
  const uid=item.id,version=[item.resolved,item.investigation.status,item.proposal?.state,item.current_signal?.category,
    item.followup?.at,item.review_revision,state.data.incidents.filter(c=>c.app===item.app && c.review_revision)
      .map(c=>`${c.id}.${c.review_revision}`).join(",")].join(":");
  const old=state.caseCache.get(uid);
  if(old?.version===version) return old;
  const entry={version};
  state.caseCache.set(uid,entry);
  api(`incidents/${uid}`).then(data=>{entry.data=data;},err=>{entry.error=errorText(err);}).finally(()=>{
    if(state.page==="incidents" && state.caseCache.get(uid)===entry) drawView();
  });
  return entry;
}
function inlineEvidence(item,entry) {
    const uid=item.id,c=entry.data;
    if(!c) return entry.error?empty(entry.error,btn("Réessayer",()=>{state.caseCache.delete(uid);drawView();})):
      el("p","Lecture des preuves…");
    const e=c.evidence;
    const detail=el("details"),parts=[el("summary","Preuves et chronologie")];
    if (c.trace) parts.push(pair("Trace locale",c.trace));
    if (e.declared_path?.length) parts.push(pair("Chemin déclaré",e.declared_path.join(" → ")));
    parts.push(caseFindings(c));
    const raw=el("details");
    raw.append(el("summary","Observations à la confirmation"));
    if (e.database) {
      const db=e.database;
      raw.append(pair("Attente de verrou SQL",db.lock_wait_ms==null?"Non mesurée":duration(db.lock_wait_ms)),
        pair("Limite documentaire",duration(db.limit_ms)), el("p",db.mechanism ?
          "Contention étayée par une attente mesurée pendant la requête lente. Déclencheur non confirmé." :
          "La latence seule ne prouve pas une contention SQL.","notice"));
    }
    for(const edge of e.observed_links || []) raw.append(pair(`${edge.source} → ${edge.target}`,`${edge.count} trace(s) · contexte sur 5 min`));
    if (c.app==="host") raw.append(pair("Utilisation",percent(e.observed)),pair("Limite",percent(e.threshold)));
    for(const [k,v] of Object.entries(e.latest_fields || {})) {
      if(k==="status" && item.detection?.probe_error) raw.append(pair("Erreur de la sonde",item.detection.probe_error));
      else raw.append(pair(label(k),measure(k,v)));
    }
    parts.push(raw);
    if (c.trace) {
      for (const related of state.data.incidents.filter(i=>i.id!==uid && i.app===c.app && i.trace===c.trace)) {
        parts.push(btn(`Même trace : ${related.service} · ${label(related.reason)}`,()=>openCase(related.id),"link"));
      }
    }
    for(const v of Object.values(e.evidence || {})) {
      raw.append(pair(`${v.service} · ${label(v.metric)}`,`${measure(v.metric,v.observed)} ${v.breach&&v.comparator?v.comparator:"· limite"} ${measure(v.metric,v.threshold)}`));
    }
    if (Object.keys(e.missing || {}).length) raw.append(el("p","Données manquantes : "+Object.values(e.missing).flat().join(", ")));
    const logs=state.data.logs.filter(l=>l.app===c.app && l.incident===uid).slice(0,4);
    parts.push(el("h3","Journaux associés"),...logs.map(l=>el("p",`${stamp(l.at)} · ${l.message}`)));
    if(!logs.length) parts.push(el("p","Aucun journal associé dans la fenêtre récente."));
    parts.push(el("h3","Chronologie"),activityList(activity([item]),false));
    if(item.proposal?.state==="pending" && !item.contradicted) parts.push(preventionList([item],true));
    detail.append(...parts);
    return detail;
}
function changeSelection(id) {
  state.citation=null;
  if(!id) state.checked.clear();
  else if(state.checked.has(id)) state.checked.delete(id);
  else if(state.checked.size<5) state.checked.add(id);
  state.agentGeneration++;
  state.agentNotice="";
  drawView();
}
function selectionView(agent,all) {
  const ids=[...state.checked],size=ids.length;
  const hidden=ids.filter(id=>!all.some(c=>c.id===id)).length;
  const items=ids.map(id=>state.data.incidents.find(c=>c.id===id));
  const key=ids.join(":");
  if(!agent.querySelector(".agentScope")) {
    const notice=el("p",null,"selectionNotice");
    notice.setAttribute("role","status");
    agent.append(el("h2","Agent"),group("agentScope"),notice,group("agentBody"));
  }
  const scope=agent.querySelector(".agentScope"),body=agent.querySelector(".agentBody");
  if(agent.dataset.scope!==key) {
    agent.dataset.scope=key;
    scope.replaceChildren(...items.map((c,i)=>{
      const text=["ABCDE"[i],c.service,c.operation,instant(c.opened)].filter(Boolean).join(" · ");
      const b=btn(text+" ×",()=>changeSelection(c.id),"caseChip");
      b.setAttribute("aria-label","Retirer "+text);
      return b;
    }));
    if(size) scope.append(btn("Tout désélectionner",()=>changeSelection(),"link"));
  }
  agent.querySelector(".selectionNotice").textContent=[state.agentNotice,hidden?`${hidden} hors filtre`:"",
    size===5?"Limite de 5 incidents atteinte. Décochez un dossier pour en ajouter un.":""].filter(Boolean).join(" · ");
  const single=size===1?caseDetail(items[0]):null;
  if(body.dataset.selection===key && body.querySelector(".evidenceChat")) return;
  body.dataset.selection=key;
  const version=[key,single?.data?.id,single?.error].join("|");
  if(body.dataset.version===version) return;
  body.dataset.version=version;
  if(size>1) body.replaceChildren(evidenceChat(state.data,ids));
  else if(single?.data) body.replaceChildren(evidenceChat(single.data));
  else if(single) body.replaceChildren(inlineEvidence(items[0],single));
  else {
    const disabled=btn("Envoyer",()=>{},"primary");
    disabled.disabled=true;
    body.replaceChildren(el("p",size?`${size} incidents sélectionnés`:"Cochez un incident pour poser une question"),disabled);
  }
}
function layoutAgent() {
  const sheet=$("agentSheet"),agent=$("caseAgent");
  if(!sheet || !agent) return;
  const narrow=$("view").clientWidth<936;
  if(narrow && agent.parentNode!==sheet) sheet.append(agent);
  if(!narrow && agent.parentNode===sheet) {
    sheet.close();
    $("incidentQueue").parentNode.append(agent);
  }
  $("openAgent").hidden=!narrow;
  $("openAgent").textContent=`Agent (${state.checked.size})`;
  if(narrow) agent.style.removeProperty("max-height");
  else {
    const top=Math.max(78,$("incidentQueue").getBoundingClientRect().top);
    agent.style.maxHeight=`${Math.max(300,innerHeight-top-16)}px`;
  }
}
function workspace(all) {
  if(!$("incidentQueue")) {
    const queue=el("div"),agent=el("aside",null,"panel chatPane");
    queue.id="incidentQueue";
    agent.id="caseAgent";
    agent.setAttribute("aria-label","Agent");
    agent.tabIndex=-1;
    const sheet=el("dialog");
    sheet.id="agentSheet";
    sheet.setAttribute("aria-label","Agent d’investigation");
    const jump=btn("Agent",()=>sheet.showModal(),"agentJump primary");
    jump.id="openAgent";
    jump.setAttribute("aria-haspopup","dialog");
    sheet.append(btn("Fermer l’agent",()=>sheet.close(),"link"));
    sheet.onclose=()=>{if(!jump.hidden && jump.isConnected) jump.focus({preventScroll:true});};
    $("view").replaceChildren(jump,group("caseWorkspace",queue,agent),sheet);
  }
  const queue=$("incidentQueue"),agent=$("caseAgent");
  const target=state.focusTarget && state.target;
  if(target) {
    const index=all.findIndex(c=>c.id===target);
    state.targetMissing=index<0;
    if(index>=0) {
      state.pageIndex=Math.floor(index/10);
      state.expanded.add("live-"+target);
    }
  }
  state.focusTarget=false;
  for(const id of state.checked) {
    if(!state.data.incidents.some(i=>i.id===id)) {
      state.checked.delete(id);
      state.agentNotice="Un dossier supprimé a été retiré de la sélection.";
      state.agentGeneration++;
    }
  }
  for(const uid of state.caseCache.keys()) {
    if((!state.expanded.has("live-"+uid) && !state.checked.has(uid)) ||
       !state.data.incidents.some(i=>i.id===uid)) state.caseCache.delete(uid);
  }
  const open=all.filter(c=>!c.resolved).length;
  const list=panel("Incidents · "+all.length,pager(all,items=>incidentTable(items),10));
  list.firstChild.append(group("toolbar",badge(`${open} en cours`,open?"error":"neutral"),badge(countText(all.length-open,"résolu"))));
  const message=state.targetMissing?[empty("Ce dossier n’est plus disponible.",btn("Fermer",()=>{state.targetMissing=false;drawView();}))]:[];
  const expanded=new Set([...queue.querySelectorAll("details[open]")].map(d=>d.dataset.key));
  for(const body of list.querySelectorAll("tbody")) {
    const id=body.querySelector(".incidentTrigger").dataset.key;
    body.querySelectorAll("summary,button,a,.scroll").forEach((e,i)=>e.dataset.key??=`${id}-${i}`);
    body.querySelectorAll("details").forEach(d=>d.dataset.key=id+"-"+d.querySelector("summary").textContent);
  }
  replace(queue,...message,list);
  for(const d of queue.querySelectorAll("details")) d.open=expanded.has(d.dataset.key);
  if(target && !state.targetMissing) {
    const trigger=document.getElementById("detail-live-"+target).closest("tbody").querySelector(".incidentTrigger");
    trigger.focus({preventScroll:true});trigger.scrollIntoView({block:"nearest"});
  }
  selectionView(agent,all);
  layoutAgent();
}
function liveCharts(details) {
  const charts=[];
  for(const app of details) {
    for (const name of Object.keys(app.policy.required)) {
      const samples=app.samples.filter(s=>s.service===name);
      const summary=state.data.apps.find(a=>a.key===app.key);
      const service=summary?.services.find(s=>s.name===name);
      const values=Object.entries(service?.fields || {}).map(([k,v])=>pair(label(k),measure(k,v)));
      const box=group("pad",group("toolbar",status(service?.status || "waiting"),
        el("small",service?.at?`Dernier signal : ${instant(service.at)}`:"Aucun signal reçu")),...values);
      if(summary?.url) {
        const rule=app.policy.checks.find(r=>r.metric==="error_rate");
        box.append(pair("Échecs sonde · 1 min",ratio(summary.probe_failures,summary.probe_count)),
          pair("HTTP 5xx reçus",ratio(summary.server_errors,summary.responses)),
          pair("Échecs de transport",summary.transports));
        if(rule) box.append(pair("Taux glissant du contrat",ratio(summary.contract_errors,summary.contract_count)),
          el("p",`Seuil : ${pct(rule.threshold)} sur au moins ${rule.minimum} contrôles. Le contrat compte les erreurs de transport comme des échecs. Deux fenêtres en dépassement peuvent confirmer une alerte même après un HTTP 200.`));
      }
      const keys=["duration_ms","queue_depth","cpu_ratio","db_wait_ms","db_used","oldest_age_s","status"].filter(k=>samples.some(s=>s[k]!=null));
      const markers=recent(state.data.incidents.filter(c=>c.app===app.key && c.service===name).map(c=>({...c,at:c.opened})));
      for (const key of keys) {
        const plotEl=el("div",null,"plot");plotEl.id=`plot-${app.key}-${name}-${key}`;
        const series=key==="cpu_ratio"?samples.map(s=>s[key]==null?s:{...s,[key]:100*s[key]}):samples;
        const unit=key.endsWith("_ms")?"ms":key==="cpu_ratio"?"%":key==="oldest_age_s"?"s":"";
        box.append(el("h3",key==="cpu_ratio"?"CPU (%)":label(key)),plotEl);
        requestAnimationFrame(()=>{if (plotEl.isConnected) plot(plotEl,series,[[key,"cpu"]],unit,0,markers);});
      }
      if(!keys.length) box.append(empty("En attente de valeurs mesurées."));
      for(const c of markers) box.append(btn(`${stamp(c.opened)} · ${label(c.reason)}`,()=>openCase(c.id),"link"));
      box.append(btn("Explorer les logs",()=>navigate("logs",app.key)));
      charts.push(panel(app.name+" · "+name,box));
    }
  }
  return group("grid",...charts);
}
function learning(items) {
  return group("grid",...items.map(({key,details})=>{
    const box=group("pad",pair("Révision",details.revision),pair("Minutes saines conservées",details.counts.healthy || 0),
      pair("Exclues",details.counts.excluded || 0),pair("Propositions",details.feedback.length));
    if (!details.recent.length) box.append(empty("Première fenêtre à la prochaine minute complète."));
    for(const item of details.recent.slice(0,6)) {
      const w=item.window,comparison=item.comparison;
      const waiting=details.review_queue.find(x=>x.ref===item.ref);
      const title=`${w.service} · ${stamp(w.start)} · ${comparison.support<8?`${comparison.support}/8 références`:countText(comparison.support,"référence")}`;
      const control=btn(title,()=>{
        const content=[pair("Service",w.service),pair("Mesures",w.count),pair("Régime",w.group),
          pair("Révision observée",item.revision),pair("Support",comparison.support),
          pair("Indice comportemental",comparison.advisory?"Oui":"Non"),
          pair("Écart persistant",item.persistence?.persistent.map(label).join(", ") || "Aucun"),
          pair("Nouveauté de motif",item.persistence?.novelty?"Oui · observation seule":"Non"),
          pair("Suggestion vérifiée antérieure",item.shadow.cause || "Aucune"),
          el("p","Les indices restent en observation. Une minute ne doit être déclarée saine qu’après vérification indépendante.")];
        if (w.exclusions.length) content.push(el("p","Exclusions : "+w.exclusions.join(", "),"notice"));
        for (const [k,v] of Object.entries(w.values)) {
          const band=comparison.bands[k];
          const field=k==="status"?"error_rate":k;
          content.push(pair(label(field),measure(field,v)+(band?` · médiane ${measure(field,band.median)} · limite ${measure(field,band.upper)}`:"")));
        }
        content.push(el("h3","Motifs masqués et nouveautés"),el("pre",JSON.stringify({motifs:w.templates,nouveautés:comparison.novelty},null,2)));
        if(waiting?.phase==="pending" && !viewer()){
          const actions=group("actions");
          for (const [decision,text] of [["healthy","Valider comme saine"],["reject","Écarter"]]) {
            const b=btn(text,()=>guarded(b,async()=>{
              await api(`apps/${key}/review`,{ref:item.ref,decision});
              $("dialog").close();state.lastDetail=0;render();
            }),decision==="healthy"?"primary":"");
            actions.append(b);
          }
          content.push(actions);
        }
        modal("Revue de la minute",...content);
      },"link");
      control.dataset.key=item.ref;
      box.append(pair("",group("actions",control,status(waiting?.phase || "reviewed"))));
    }
    return panel(appName(key),box);
  }));
}
function shopView() {
  if (!state.data.shop_enabled) return panel("Connecteur V7",group("pad",el("p","Redémarrez le serveur avec --shop pour activer la lecture authentifiée du profil V7.")));
  if (!state.shopToken) {
    const form=el("form",null,"pad"),key=el("input"),login=el("button","Ouvrir la boutique","primary");
    const field=el("label","Clé de lecture V7");
    key.type="password";key.required=true;key.autocomplete="off";field.append(key);
    form.append(field,login,el("p","La clé locale reste en mémoire jusqu’au rechargement ou à la déconnexion."));
    form.onsubmit=async e=>{
      e.preventDefault();login.disabled=true;
      try {
        const token=key.value.trim();
        const info=await api("shop",null,"GET",token);
        state.shopToken=token;state.shop=info;state.lastDetail=Date.now();
        render();
      } catch(err) {login.disabled=false;key.value="";form.querySelector("p").textContent=errorText(err);}
    };
    return panel("Profil V7 · accès local",form);
  }
  const info=state.shop;
  const latest=info.latest;
  const box=group("pad",btn("Déconnexion V7",()=>{state.shopToken="";state.shop=null;$("view").replaceChildren();render();}));
  if(latest) {
    box.append(pair("Dernière décision",instant(latest.tick)),status(latest.stale?"stale":"ok"),
      pair("Profondeur de file",number(latest.depth)),pair("Âge de tête",number(latest.age)+" s"),
      pair("P95 paiements",duration(latest.payment_p95)),pair("Erreurs",pct(latest.checkout_errors)),
      pair("Prévision V7",latest.stale?"Périmée":latest.forecast?.warning?"Avertissement":latest.forecast?.value!=null?
        `Score ${number(latest.forecast.value)}`:"Indisponible"));
    for(const [k,v] of Object.entries(latest.quality)) box.append(pair(k,v));
  } else box.append(empty("Pas de décision V7. Démarrez la boutique avec python -m lab7.stack up."));
  const shadow=info.shadow;
  const forecast=group("pad");
  if(shadow?.status==="ready") {
    const levels={unknown:"Données insuffisantes",healthy:"Normal",watch:"Surveillance",warning:"Avertissement",critical:"Imminent",confirmed:"Confirmé"};
    const s=shadow.short;
    forecast.append(pair("Décision",stamp(shadow.tick)),pair("File",levels[s.level] || s.level),
      pair("Délai FIFO",s.eta_s==null?"Indisponible":number(s.eta_s)+" s"),
      pair("Résorption spontanée",pct(s.clear_rate)),pair("Support historique",s.support),
      pair("Prévision 5–10 min",shadow.early?.value==null?"Indisponible":
        (shadow.early.warning?"Avertissement":"Score")+" · "+pct(shadow.early.value)));
  } else {
    forecast.append(el("p",shadow?.status==="loading"?"Chargement des modèles scellés…":
      shadow?.status==="unavailable"?"Modèles V7.5.4 indisponibles. Vérifiez les études locales.":"En attente de mesures récentes de la boutique."));
  }
  forecast.append(link("Voir les scores par modèle","predictions//shop"));
  return group("",group("columns",panel("Mesures de la boutique",box),panel("Prévisions V7.5.4 · observation",forecast)),
    panel("Dossiers enregistrés",pager(info.cases,items=>incidentTable(items,true),10)));
}
async function loadDetails() {
  const page=state.page,revision=state.pageRevision;
  if (state.detailsBusy || Date.now()-state.lastDetail<4000 && state.details) return;
  state.detailsBusy=true;
  try {
    if(page==="shop" || (page==="predictions" && state.target==="shop")) {
      const key=state.shopToken;
      const info=await api("shop",null,"GET",key);
        if (key===state.shopToken && revision===state.pageRevision) state.shop=info;
    } else {
      const items=await Promise.all(chosen().map(async a=>page==="learning" ?
        {key:a.key,details:await api(`apps/${a.key}/learning`)} : api("apps/"+a.key)));
      if (revision===state.pageRevision) state.details=items;
    }
    if(revision===state.pageRevision) {state.lastDetail=Date.now();drawView();}
  } catch(err) {
    if (revision===state.pageRevision) replace($("view"),empty(errorText(err),btn("Réessayer",()=>loadDetails())));
  } finally {state.detailsBusy=false;}
}
function drawView() {
  const d=state.data,page=state.page,out=$("view");
  if (page==="home") {
    cards();hostCharts();
    overview(d);
    $("appCount").textContent=d.apps.length;
    const order=["error","stale","partial","waiting","ok"];
    replace($("appTable"),appsTable([...d.apps].sort((a,b)=>order.indexOf(appStatus(a))-order.indexOf(appStatus(b))).slice(0,5)));
    replace($("logPreview"),logTable(d.logs.slice(0,6)));
    replace($("machineReport"),group("columns",panel("Machine locale",group("pad",pair("Système",d.host.system),pair("Machine",d.host.name),
        pair("Depuis le démarrage",range(d.at-d.host.boot)),pair("Collecte active depuis",range(d.at-d.started)))),
        panel("Processus par mémoire résidente",rows("Processus",["Processus","PID","Mémoire"],
          d.processes.map(p=>[p.name,p.pid,bytes(p.ram)])))));
  } else if (page==="apps") {
    const drafts=(viewer()?[]:d.drafts||[]).map(item=>{
      const discard=btn("Supprimer",()=>{
        const confirm=btn("Confirmer",()=>guarded(confirm,async()=>{
          await api(`drafts/${item.key}?revision=${item.revision}`,null,"DELETE");
          $("dialog").close();await refresh();
        }),"danger");
        modal("Supprimer le brouillon ?",el("p",item.name),confirm);
      });
      return group("reportRow",el("strong",item.name),el("p",item.namespace),
        group("actions",btn("Reprendre",()=>register(item)),discard));
    });
    replace(out,panel("Applications · "+d.apps.length,appsTable(d.apps)),
      ...(drafts.length?[panel("Brouillons · aucune collecte",...drafts)]:[]),
      panel("Connecter une source",group("pad",el("p","Associez les documents et les mesures internes à une sonde de disponibilité locale, ou activez chaque source séparément."),
        group("actions",...(viewer()?[]:[btn("Ajouter une application",()=>register())]),link("Voir la carte","map")))));
  } else if (page==="logs") {
    const q=$("search").value.toLowerCase();
    const seconds=Number($("logTime").value);
    const filtered=d.logs.filter(r=>(!seconds || d.at-r.at<=seconds) && (!state.selected || state.selected===r.app) && (!$("level").value || $("level").value===r.level)
      && `${r.service} ${r.operation || ""} ${r.message} ${r.trace || ""} ${appName(r.app)}`.toLowerCase().includes(q));
    const list=panel(`Événements · ${filtered.length}`,pager(filtered,items=>logTable(items,q),innerWidth<=860?10:25));
    replace(out,list);
  } else if (page==="predictions") {
    if(state.target==="models") return replayPanel(out);
    if(state.target==="shop") return replace(out,shopPredictions());
    const risks=d.forecasts.filter(f=>!state.selected || state.selected===f.app);
    const history=d.forecast_history.filter(f=>!state.selected || state.selected===f.app);
    replace(out,risks.length?panel("Franchissements possibles",rows("Projections",["Application","Indicateur","Actuel","Seuil","Horizon","Estimation"],
      risks.map(f=>[targetName(f),label(f.field),forecastMeasure(f,f.value),forecastMeasure(f,f.threshold),badge(label(f.band),"warn"),number(f.eta_s)+" s"]))):
      group("attention",el("span","Aucun franchissement projeté avec les mesures disponibles."),link("Examiner les courbes","live")),
      liveModels(d),forecastPanel(history));
  } else if (page==="activity") {
    const events=activity(d.incidents.filter(c=>!state.selected || c.app===state.selected))
      .filter(e=>!$("activityType").value || e.kind===$("activityType").value);
    replace(out,panel(`Chronologie · ${events.length}`,pager(events,items=>activityList(items),15)));
  } else if(page==="lab") {
    const results=d.qualification?[studyView(d.qualification)]:[empty("Aucun résultat de qualification disponible.")];
    replace(out,d.sandbox?labView(d.sandbox):labEntry(),...results);
  } else if (page==="prevention") {
    const all=proposals(d).filter(i=>!state.selected||i.app===state.selected);
    const plans=(d.reserve_estimates || []).filter(i=>!state.selected||i.app===state.selected);
    const pending=all.filter(i=>i.proposal.state==="pending"),history=all.filter(i=>i.proposal.state!=="pending");
    if(d.sandbox) {
      replace(out,labView(d.sandbox));
    } else {
      const selected=state.target && all.find(i=>i.id===state.target);
      const archive=history.filter(i=>i!==selected);
      const focused=state.target?[panel("Plan sélectionné",selected?preventionList([selected],selected.proposal.state==="pending"):
        empty("Ce plan n’est plus disponible."),group("pad",link("Toutes les décisions","prevention/"+state.selected)))]:[];
      const active=pending.filter(i=>i!==selected && eligible(i));
      const suspended=pending.filter(i=>i!==selected && !eligible(i));
      replace(out,...focused,...(plans.length?[reserveView(plans)]:[]),
        ...(!state.target || active.length?[panel("Décisions attendues · "+active.length,preventionList(active,true))]:[]),
        ...(suspended.length?[panel("Approbations suspendues · "+suspended.length,preventionList(suspended,true))]:[]),
        panel("Historique des décisions · "+archive.length,pager(archive,items=>preventionList(items,false),6)),
      );
      if(state.focusTarget && selected) {
        state.focusTarget=false;
        out.querySelector(".selectedPlan").focus({preventScroll:true});
        out.querySelector(".selectedPlan").scrollIntoView({block:"nearest"});
      }
    }
  } else if (page==="incidents") {
    const mode=$("incidentStatus").value;
    const all=d.incidents.filter(c=>(!state.selected||c.app===state.selected) &&
      (!mode || mode===(c.resolved?"resolved":"open"))).sort((a,b)=>Number(!!a.resolved)-Number(!!b.resolved)||b.opened-a.opened);
    workspace(all);
  } else if(page==="shop") {
    if (!state.shopToken && $("view").querySelector("form")) return;
    replace(out,shopView());
  } else if(!state.details) {
    replace(out,empty("Lecture des données locales…"));
  } else if(page==="live") {
    replace(out,liveCharts(state.details));
  } else if(page==="map") {
    replace(out,group("grid topology",...state.details.map(serviceMap)));
  } else if(page==="learning"){
    replace(out,group("notice","Référence après 8 minutes saines validées par régime. Deux minutes consécutives sur la même mesure sont nécessaires pour un écart persistant. Aucune alerte automatique."),
      learning(state.details));
  } else {
    const q=$("search").value.trim().toLocaleLowerCase("fr");
    const documents=state.details.flatMap(a=>{
      const entries=contractView(a.policy);
      const matches=a.name.toLocaleLowerCase("fr").includes(q)?entries:entries.filter(node=>node.textContent.toLocaleLowerCase("fr").includes(q));
      return matches.length?[panel(a.name,group("pad",...matches,group("actions",btn("Fiche de l’application",()=>openApp(a.key)))))]:[];
    });
    replace(out,documents.length?group("grid",...documents):empty("Aucun document ou contrôle correspondant."));
  }
}
function render() {
  const d=state.data,page=state.page;
  $("loading").hidden=true;
  $("hostname").textContent=d.host.name;
  $("os").textContent=d.host.system;
  $("clock").textContent=stamp(d.at);
  const count=d.incidents.filter(c=>!c.resolved).length;
  for (const k of Object.keys(pages)) {
    if (k===page) $("nav-"+k).setAttribute("aria-current","page");
    else $("nav-"+k).removeAttribute("aria-current");
  }
  const decisionCount=d.sandbox?Number(d.sandbox.current?.state==="pending"):proposals(d).filter(eligible).length;
  for(const [name,total] of [["incidents",count],["prevention",decisionCount]]) {
    const marker=$("nav-"+name);
    marker.querySelector(".badge")?.remove();
    if(total) marker.append(el("span",total,"badge"));
  }
  $("overview").hidden=page!=="home";
  $("view").hidden=page==="home";
  $("filters").hidden=["home","apps","shop","lab"].includes(page) || page==="predictions" && Boolean(state.target);
  if(d.sandbox && page==="prevention") {
    $("filters").hidden=true;
    $("description").textContent="Essais isolés sur des tâches synthétiques · accord humain obligatoire";
  }
  $("add").hidden=viewer() || !["home","apps"].includes(page);
  const filter=$("appFilter");
  const options=[["","Toutes les applications"],...d.apps.map(a=>[a.key,a.name])];
  if (["logs","incidents","prevention","predictions","activity"].includes(page)) options.push(["host","Machine locale"]);
  if (!options.some(([k])=>k===state.selected)) state.selected="";
  if (filter.dataset.options!==JSON.stringify(options)){
    filter.replaceChildren(...options.map(([k,n])=>new Option(n,k)));
    filter.dataset.options=JSON.stringify(options);
  }
  filter.value=state.selected;
  const confirm=$("dialog").querySelector("[data-approval]");
  if(confirm) {
    const item=proposals(d).find(i=>i.id===confirm.dataset.approval);
    if(!item || !eligible(item) || state.paused || !state.online) {
      confirm.disabled=true;
      $("dialogError").textContent="La situation a changé. Fermez cette fenêtre et vérifiez les dernières mesures.";
    }
  }
  drawView();
  if (["map","knowledge","live","learning"].includes(page) ||
      (page==="shop" || page==="predictions" && state.target==="shop") && state.shopToken && Date.now()-state.lastDetail>=5000) loadDetails();
}
async function refresh() {
  if (state.loading || state.paused) return;
  state.loading=true;
  let received=false;
  try {
    const data=await api("live");
    if(state.paused) return;
    received=true;
    if (typeof overview!=="function" || !data || !["apps","incidents","points","forecasts","forecast_history","logs"].every(key=>Array.isArray(data[key]))) {
      throw new Error("Version du serveur incompatible. Redémarrez le serveur puis actualisez la page.");
    }
    state.online=true;
    state.received=Date.now();
    state.data=data;
    sessionInfo(data.account);
    const fresh=data.at-data.points.at(-1)?.at < 8;
    $("live").textContent=fresh?"En direct":"En attente";
    $("live").className="pill"+(fresh?"":" warn");
    $("agent").textContent=fresh?"Agent connecté":"Collecte en attente";
    $("agent").classList.toggle("offline",!fresh);
    const warnings=Object.entries(data.warnings).map(([k,v])=>appName(k)+" : "+v);
    if(!Array.isArray(data.reserve_estimates)) warnings.push("Serveur antérieur à V9 : fonctions de prévention limitées. Redémarrez la console.");
    $("error").hidden=!warnings.length;
    $("error").textContent=warnings.join(" · ");
    render();
  } catch(err) {
    state.online=false;
    const network=!received && (err instanceof TypeError || err.name==="TimeoutError");
    $("live").textContent=network?"Hors ligne":"Vue indisponible";
    $("live").className="pill error";
    $("agent").textContent=network?"Connexion interrompue":"Données incompatibles";
    $("agent").classList.add("offline");
    $("error").hidden=false;
    const msg=received && err instanceof TypeError?"Erreur d’affichage. Vérifiez la version de la console.":errorText(err);
    $("error").replaceChildren(el("span",msg),btn("Réessayer",refresh,"link"));
    document.querySelectorAll("[data-approval],.approval").forEach(b=>b.disabled=true);
    $("loading").hidden=true;
    if (received) console.error(err);
  } finally {state.loading=false;}
}
$("appFilter").onchange=e=>navigate(state.page,e.target.value);
$("search").oninput=$("level").onchange=$("logTime").onchange=()=>{state.pageIndex=0;if(state.data) drawView();};
$("outcome").onchange=$("incidentStatus").onchange=$("activityType").onchange=()=>{state.pageIndex=0;if(state.data) drawView();};
$("period").onchange=()=>{if(state.data) drawView();};
$("add").onclick=()=>register();
$("closeDialog").onclick=()=>$("dialog").close();
$("dialog").onclose=()=>{state.modal++;$("body").replaceChildren();};
$("menuButton").onclick=()=>menu(true);
$("hideNav").onclick=$("scrim").onclick=()=>{menu(false);$("menuButton").focus();};
document.addEventListener("keydown",e=>{if(e.key==="Escape" && !$("dialog").open) menu(false);});
$("navigation").onclick=e=>{if(e.target.closest("a")) menu(false);};
$("pauseButton").onclick=()=>{
  state.paused=!state.paused;
  const b=$("pauseButton");
  b.replaceChildren(icon(state.paused?"play":"pause"));
  b.title=state.paused?"Reprendre l’affichage":"Suspendre l’affichage";
  b.setAttribute("aria-label",b.title);
  if(state.paused) {
    $("live").textContent="En pause";
    $("live").className="pill warn";
    if(state.data) render();
  } else refresh();
};
function theme(dark) {
  document.documentElement.dataset.theme=dark?"dark":"light";
  const b=$("themeButton");
  b.title=dark?"Activer le mode clair":"Activer le mode sombre";
  b.setAttribute("aria-label",b.title);
  b.replaceChildren(icon(dark?"sun":"moon"));
}
try {theme(localStorage.getItem("aiops-theme")==="dark");} catch {theme(false);}
$("themeButton").onclick=()=>{
  theme(document.documentElement.dataset.theme!=="dark");
  try {localStorage.setItem("aiops-theme",document.documentElement.dataset.theme);} catch {}
  if(state.data) drawView();
};
window.addEventListener("hashchange",route);
window.addEventListener("scroll",()=>{if(state.page==="incidents") layoutAgent();},{passive:true});
window.addEventListener("resize",()=>{
  updateRail();
  layoutAgent();
  if(innerWidth>860 && $("rail").classList.contains("open")) menu(false);
  if(!state.data) return;
  if(state.page==="home") hostCharts();
  if(["live","logs"].includes(state.page)) drawView();
});
navigation();
route();
refresh();
setInterval(refresh,2000);
