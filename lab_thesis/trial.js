"use strict";
const $=id=>document.getElementById(id);
const format=new Intl.NumberFormat("fr-FR",{maximumFractionDigits:1});
const num=n=>n==null?"—":format.format(n);
const names={control:"Témoin",protected:"Protégé"};
const stages={starting:"Création des boutiques…",running:"En direct",stopping:"Arrêt en cours…",
  stopped:"Essai arrêté",invalid:"Essai non concluant",completed:"Essai terminé"};
const events={watch:"Première projection",confirmed:"Risque confirmé",vanished:"Arrêt du travailleur constaté",
  stalled:"Progression interrompue",requested:"Intervention demandée",acknowledged:"Changement observé",
  relief:"Pression réduite",restored:"Configuration initiale rétablie",queue:"Réserve envisageable",setup:"Préparation",
  incident:"Limite de file dépassée"};
const outcomes={prevented:"Panne évitée sur cette paire",unproven:"Prévention non démontrée",failed:"Échec de la protection",
  inconclusive:"Aucune panne témoin démontrée",no_benefit:"Aucun gain attribuable",
  fewer_late:"Moins de retards avec renfort",control:"Contrôle terminé"};
let current=null,generation=0,loading=false,changing=false;
function el(tag,text,cls=""){
  const node=document.createElement(tag);
  node.className=cls;
  node.textContent=text;
  return node;
}
async function request(path,body){
  const response=await fetch("/api/trial"+path,{method:body?"POST":"GET",cache:"no-store",
    signal:AbortSignal.timeout(7000),headers:{"X-AiOps":"live","Content-Type":"application/json"},
    body:body?JSON.stringify(body):undefined});
  const data=await response.json();
  if(!response.ok) throw Error(data.detail || "Requête refusée.");
  return data;
}
function card(key,lane,active){
  const box=el("article","","panel pad");
  box.append(el("h2",names[key]));
  if(!lane){box.append(el("p","En attente de la première mesure…"));return box;}
  const lost=lane.failure || lane.age>5;
  box.append(el("p",`PID initial ${lane.pid} · démarrage ${lane.started}`),
    el("p",lane.failure?`${lane.failure} · sortie ${lane.exit_code} · dernier relevé à ${num(lane.measured)} s`:
      `${active?"Dernier relevé":"Dernière mesure de l’essai"} : ${num(lane.elapsed)} s · ${lost?"signal périmé":"âge "+num(lane.age)+" s"}`,lost?"lost":""),
    el("h3","Commandes"),el("p",`${lane.accepted_orders} acceptées · ${lane.completed} terminées`,"counts"),
    el("p",lane.receipt?`Dernier reçu contrôlé : ${lane.receipt}`:"Aucun reçu de fin vérifié"),
    el("p",`${num(lane.accepted_orders-lane.completed)} en attente ou en cours · âge de tête : ${num(lane.oldest)} s`),el("h3","Ressources du travailleur"));
  for(const [field,title] of [["memory","Mémoire"],["scratch","Stockage temporaire"]]){
    const limit=lane[field+"_limit"],v=lane[field];
    const bar=el("progress","");
    bar.max=limit;bar.value=v;bar.setAttribute("aria-label",title+" · "+names[key]);
    box.append(el("p",`${title} : ${num(v/1048576)} / ${num(limit/1048576)} Mio · ${num(100*v/limit)} %`),bar);
  }
  box.append(el("p",lane.failure?"Dernier état avant perte du signal":lane.streaming?"Rendu en flux · rétention suspendue":
    lane.reserve?`Renfort actif · ${lane.reserve_done} tâches terminées`:"Configuration initiale"));
  return box;
}
function render(trial){
  current=trial;
  const active=trial && ["starting","running","stopping"].includes(trial.state);
  $("start").disabled=$("seed").disabled=$("family").disabled=!!active;
  $("stop").disabled=!active || trial.state==="stopping";
  $("status").textContent=trial?stages[trial.state]:"Prêt";
  if(!trial)return;
  if(active){$("seed").value=trial.seed;$("family").value=trial.family;}
  const family=[...$("family").options].find(o=>o.value===trial.family)?.textContent;
  $("identity").textContent=`${family} · ${trial.uid?"Essai":"Tentative"} ${trial.uid || trial.attempt} · ${trial.utc || trial.created} · graine ${trial.seed} · ${trial.offered || 0} offres par copie`;
  $("identity").title=`Dossier local : artifacts/demo/thesis/${trial.attempt}/`;
  const live=trial.state==="running";
  if(live && Object.values(trial.lanes).some(l=>!l.failure && l.age>5)) $("status").textContent="Données périmées";
  $("pair").replaceChildren(...Object.keys(names).map(k=>card(k,trial.lanes[k],live)));
  $("timeline").hidden=false;
  $("timeline").querySelector("ol").replaceChildren(...trial.events.map(e=>{
    const field=e.field==="memory_pct"?" · mémoire":e.field==="scratch_pct"?" · stockage":
      e.reason==="oldest_age"?" · âge":e.reason==="queue_depth"?" · profondeur":e.strategy==="contain"?" · limiter la croissance":"";
    const row=el("li",`${names[e.lane]} · ${events[e.kind] || e.kind}${field}${e.eta!=null?` · seuil projeté dans ${num(e.eta)} s`:""}`);
    row.prepend(el("time",`${num(e.at)} s`));return row;
  }));
  const r=trial.result;
  $("outcome").hidden=!r;
  if(r){
    const title=trial.state==="stopped"?"Arrêt demandé · aucun crédit":outcomes[r.score?.result] || "Résultat non vérifiable";
    $("outcome").replaceChildren(el("h2",title));
    if(r.score){
      for(const [key,name] of Object.entries(names)){
        const arm=r.score[key];
        $("outcome").append(el("p",`${name} : ${arm.completed}/${arm.offered} terminées · ${arm.failed+arm.rejected} erreurs finales · ${arm.retries || 0} nouvelles tentatives · ${arm.late} retards · P95 ${num(arm.p95_ms)} ms`));
      }
      if(r.score.lead!=null) $("outcome").append(el("p",`Préavis avant l’arrêt témoin : ${num(r.score.lead)} s · délai d’intervention : ${num(r.score.latency)} s`));
      else if(!r.score.action) $("outcome").append(el("p","Aucune intervention déclenchée."));
    }else $("outcome").append(el("p","Consulter le rapport local de cette tentative. Aucun succès attribué."));
  }
}
async function refresh(){
  if(loading || changing)return;
  const version=generation;
  loading=true;
  try{
    const data=await request("");
    if(generation===version)render(data.trial);
  }catch{
    $("status").textContent="Flux perdu · données figées";
    $("start").disabled=true;
  }finally{loading=false;}
}
async function change(path,payload){
  if(changing)return;
  changing=true;generation++;$("issue").textContent="";
  $("start").disabled=$("stop").disabled=true;
  try{await request(path,payload);}
  catch(e){$("issue").textContent=e.message;}
  finally{changing=false;generation++;refresh();}
}
$("controls").onsubmit=e=>{
  e.preventDefault();
  change("/start",{family:$("family").value,seed:Number($("seed").value)});
};
$("stop").onclick=()=>change("/stop",{attempt:current.attempt});
refresh();
setInterval(refresh,1000);
