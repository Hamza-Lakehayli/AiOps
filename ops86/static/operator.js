"use strict";

// Keep the operational queue separate from study results and synthetic runs.
function planLink(item) {
  return "prevention/"+item.app+"/"+item.id;
}
function eligible(item) {
  const review=item.review;
  return item.proposal?.state==="pending" && review?.eligible===true &&
    state.data.at-review.at+(Date.now()-state.received)/1000<=review.limit;
}
function countText(n,singular,plural=singular+"s") {
  return `${number(n)} ${n===1?singular:plural}`;
}
function summaryCard(title,symbol,value,detail,route,tone) {
  const a=link(null,route);
  a.className="card summaryCard "+tone;
  a.append(group("kpiHead",glyph(symbol),el("span",title)),el("strong",value,"value"),el("p",detail));
  return a;
}
function activity(items) {
  const events=[];
  for(const item of items) {
    const add=(kind,at,title,detail,href="incidents/"+item.app+"/"+item.id)=>{
      if(at!=null) events.push({kind,at,title,detail,href,item});
    };
    const event={ACQUISITION_TIMEOUT:"Délai d’acquisition dépassé",DB_ACQUIRE_TIMEOUT:"Délai d’acquisition dépassé",
      timeout:item.evidenceKind==="probe"?"Délai HTTP dépassé":"Délai dépassé",error_rate:"Taux d’erreur glissant dépassé",
      queue_depth:"Profondeur de file dépassée",oldest_age:"Âge de tête dépassé"};
    add("detection",item.opened,event[item.reason] || label(item.reason),item.reason);
    if(item.evidence_at) {
      const details=Object.entries(item.investigation.specialists || {}).filter(([,n])=>n)
        .map(([k,n])=>`${label(k)} : ${n}`).join(" · ");
      const count=Object.values(item.investigation.specialists || {}).reduce((a,b)=>a+b,0);
      add("evidence",item.evidence_at,count?countText(count,"élément analysé","éléments analysés"):"Analyse sans preuve",details);
    }
    if(item.advisor_at) {
      const r=item.investigation;
      const title=r.model_selected?`Contrôle priorisé par ${r.provider==="nvidia"?"Nemotron":label(r.provider)}`:
        r.status==="validated"?"Suggestion retenue pour examen":"Analyse locale utilisée";
      add("advisor",item.advisor_at,title,r.wording_status==="local"?"Formulation locale":
        r.status==="validated"?label(r.provider):"Vérification locale");
    }
    const p=item.proposal;
    if(p) {
      add("plan",p.created,"Plan proposé","Catalogue local",planLink(item));
      if(p.closed) add("plan",p.closed,({approved:"Plan approuvé · non exécuté",expired:"Plan expiré sans décision",
        declined:"Plan refusé"})[p.state] || label(p.state),"Prévention",planLink(item));
    }
    add("recovery",item.resolved,item.recovery?.consecutive?"Retour à la normale confirmé":"Dossier clôturé",
      item.recovery?.consecutive?countText(item.recovery.consecutive,"observation saine","observations saines"):"Relevés non conservés");
  }
  return events.sort((a,b)=>b.at-a.at);
}
function activityList(events,withLinks=true) {
  if(!events.length) return empty("Aucune activité enregistrée pour cette sélection.");
  const list=el("ol",null,"activityFeed");
  for(const e of events) {
    const row=el("li",null,"stage-"+e.kind),when=el("time",stamp(e.at));
    const eventDay=new Date(e.at*1000);
    if(eventDay.toDateString()!==new Date(state.data.at*1000).toDateString())
      when.prepend(el("small",eventDay.toLocaleDateString("fr-FR",{day:"numeric",month:"short"})));
    when.dateTime=new Date(e.at*1000).toISOString();
    when.title=instant(e.at);
    const source=[e.item.name,e.item.service,e.item.operation].filter(Boolean).join(" · ");
    const title=withLinks?link(e.title,e.href):el("strong",e.title);
    if(withLinks) title.setAttribute("aria-label",`${e.title} · ${source} · ${instant(e.at)}`);
    row.append(when,group("",title,el("small",source),el("p",e.detail)));
    list.append(row);
  }
  return list;
}
function overview(d) {
  const open=d.incidents.filter(c=>!c.resolved),waiting=proposals(d).filter(i=>i.proposal.state==="pending");
  const decisions=waiting.filter(eligible),healthy=d.apps.filter(a=>appStatus(a)==="ok").length;
  const stale=d.apps.filter(a=>appStatus(a)==="stale").length;
  const imminent=d.forecasts.filter(f=>f.band==="imminent").length;
  replace($("summary"),
    summaryCard("Applications","layers",`${healthy} / ${d.apps.length}`,stale?`${stale} sans signal`:"En ligne","apps",healthy===d.apps.length?"good":"caution"),
    summaryCard("Incidents","incident",open.length,countText(d.incidents.length-open.length,"résolu"),"incidents",open.length?"critical":"good"),
    summaryCard("Prévisions","trend",d.forecasts.length,countText(imminent,"risque imminent","risques imminents"),"predictions",imminent?"caution":""),
    summaryCard("Décisions","spark",decisions.length,waiting.length>decisions.length?`${waiting.length-decisions.length} en attente de signal`:"Plans à examiner","prevention",decisions.length?"caution":""));
  const tasks=group("taskList");
  const risk=d.forecasts.filter(f=>f.band==="imminent").sort((a,b)=>a.eta_s-b.eta_s)[0];
  if(risk) {
    const task=group("task",badge("Risque imminent","warn"),link(targetName(risk),"predictions/"+risk.app),
      el("p",`${label(risk.field)} · seuil projeté dans ${number(risk.eta_s)} s`));
    if(eligible(risk)) task.append(link("Examiner le plan",planLink(risk)));
    if(d.forecasts.length>1) task.append(link("Autres prévisions","predictions"));
    tasks.append(task);
  }
  const reminders=new Map();
  for(const i of decisions.filter(i=>i.id!==risk?.id).slice(0,2)) {
    const task=group("task",badge("Décision","warn"),link(targetName(i),planLink(i)),el("p",i.proposal.plan));
    if(i.operation_id) reminders.set(i.id,task);
    tasks.append(task);
  }
  const needsSignal=d.apps.filter(a=>["stale","waiting","partial"].includes(appStatus(a)));
  for(const c of open.slice(0,3)) {
    const href="incidents/"+c.app+"/"+c.id;
    if(reminders.has(c.id)) {
      reminders.get(c.id).append(link("Voir l’incident · "+label(c.reason),href));
    } else {
      tasks.append(group("task",status("open"),link([c.name,c.service,c.operation].filter(Boolean).join(" · "),href),
        el("p",c.investigation.finding || label(c.reason))));
    }
  }
  if (!open.length && !decisions.length) {
    for (const app of needsSignal.slice(0,3)) {
      tasks.append(group("task",status(appStatus(app)),link(app.name,"live/"+app.key),el("p","Vérifier la collecte et les dernières mesures.")));
    }
    for (const f of d.forecasts.filter(f=>!risk).slice(0,2)) {
      tasks.append(group("task",badge(label(f.band),"warn"),link(targetName(f),"predictions/"+f.app),
        el("p",`${label(f.field)} · seuil projeté dans ${number(f.eta_s)} s`)));
    }
  }
  if(!tasks.childElementCount) tasks.append(group("clearState",glyph("check"),el("strong","Aucune intervention en attente"),
    el("p","Aucun incident ouvert ni risque projeté sur les mesures disponibles.")));
  const latest=activity(d.incidents).slice(0,4);
  const feed=panel("Activité des agents",activityList(latest));
  feed.firstChild.append(link("Chronologie","activity"));
  const attention=panel("À votre attention",tasks);
  attention.firstChild.append(link("Incidents","incidents"));
  replace($("attention"),group("columns operatorPanels",attention,feed));
}

function pager(items,render,size=10) {
  const total=Math.max(1,Math.ceil(items.length/size));
  state.pageIndex=Math.max(0,Math.min(state.pageIndex,total-1));
  const start=state.pageIndex*size;
  const root=group("",render(items.slice(start,start+size)));
  if(total>1) {
    const move=dir=>{
      state.pageIndex+=dir;
      const y=root.getBoundingClientRect().top+window.scrollY;
      drawView();
      window.scrollTo(0,Math.max(0,y-145));
    };
    const prev=btn("Précédent",()=>move(-1)),next=btn("Suivant",()=>move(1));
    prev.disabled=!state.pageIndex;next.disabled=state.pageIndex+1>=total;
    root.append(group("pager",prev,el("span",`${state.pageIndex+1} / ${total}`),next));
  }
  return root;
}
function forecastPanel(history) {
  const counts={};
  for(const row of history) {
    const key=row.stable_at?"stable":row.outcome;
    counts[key]=(counts[key] || 0)+1;
  }
  const outcome=$("outcome").value;
  const filtered=history.filter(f=>!outcome || (f.stable_at?"stable":f.outcome)===outcome);
  const stats=group("forecastStats",badge(`${counts.crossed || 0} seuils atteints`,"error"),
    badge(`${counts.stable || 0} stabilisations`),badge(`${(counts.gap || 0)+(counts.restart || 0)} interruptions`,"neutral"));
  return panel("Historique des prévisions · "+filtered.length,stats,pager(filtered,items=>{
    if(!items.length) return empty("Aucune prévision terminée pour ce filtre.");
    const root=group("");
    const days=new Map();
    for(const f of items) {
      const day=new Date(f.ended*1000).toLocaleDateString("fr-FR",{dateStyle:"long"});
      if(!days.has(day)) days.set(day,[]);
      days.get(day).push(f);
    }
    for(const [day,grouped] of days) root.append(el("h3",day,"day"),forecastHistory(grouped));
    return root;
  },6));
}
function highlight(text,query) {
  const line=el("span",null,"logLine");
  const i=query?text.toLowerCase().indexOf(query):-1;
  if(i<0) line.textContent=text;
  else line.append(text.slice(0,i),el("mark",text.slice(i,i+query.length)),text.slice(i+query.length));
  return line;
}
function serviceMap(app) {
  const nodes=app.policy.nodes;
  const observations=app.topology?.links || [];
  const links=[...app.policy.edges,...observations.filter(e=>e.status==="observed_only").map(e=>({...e,relation:"calls"}))];
  const services=state.data.apps.find(a=>a.key===app.key)?.services || [];
  const node=name=>{
    const service=services.find(s=>s.name===name);
    const b=btn(null,()=>{
      const connected=links.filter(e=>e.source===name || e.target===name);
      const parts=[pair("Version",nodes[name].version || "Non documentée"),pair("Type",label(nodes[name].kind))];
      if(service) parts.push(pair("État",status(service.status)),pair("Dernière mesure",instant(service.at)),
        ...Object.entries(service.fields).map(([k,v])=>pair(label(k),measure(k,v))));
      for(const e of connected) {
        const source=app.policy.references[e.ref];
        parts.push(el("p",`${e.source} ${label(e.relation)} ${e.target}`));
        if(source) parts.push(el("small",`${source.file} · ${source.locator}`),el("pre",source.statement));
      }
      for(const c of state.data.incidents.filter(c=>c.app===app.key && c.service===name && !c.resolved))
        parts.push(btn(c.operation || "Consulter l’incident",()=>openCase(c.id)));
      if(service) parts.push(btn("Voir les logs",()=>{
        $("dialog").close();navigate("logs",app.key+"/"+name);
      },"primary"));
      modal(app.name+" · "+name,...parts);
    },"serviceNode");
    b.append(el("strong",name),service?status(service.status):el("small",label(nodes[name].kind)));
    return b;
  };
  const map=group("pad",el("p",`${app.topology?.retained || 0} segments · ${app.topology?.missing_parents || 0} parents manquants · sélectionner un composant pour ses preuves.`));
  const seen=new Set();
  for(const edge of links) {
    seen.add(edge.source);seen.add(edge.target);
    const match=edge.relation==="calls" && observations.find(e=>e.source===edge.source && e.target===edge.target);
    const tag=match?badge(`${match.status==="corroborated"?"Corroboré":"Non déclaré"} · ${countText(match.count,"trace")}`,match.status==="corroborated"?"":"warn"):badge("Déclaré uniquement","neutral");
    map.append(group("edge",node(edge.source),group("relation",el("small",label(edge.relation)),icon("right"),tag),node(edge.target)));
  }
  for(const name of Object.keys(nodes)) if(!seen.has(name)) map.append(node(name));
  for(const hint of app.policy.dependency_hints || []) map.append(el("p",`Démarrage : ${hint.node} dépend de ${hint.target}.`));
  return panel(app.name,map);
}
