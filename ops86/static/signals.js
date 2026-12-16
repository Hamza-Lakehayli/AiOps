"use strict";

// Model values are scoped to their source. A raw margin, ETA and probability
// are deliberately displayed in separate units.
const scoreTitles={
  v7_logistic:"Régression logistique · V7",v7_boosting:"Gradient boosting · V7",
  v7_drain:"Temps de vidage · V7",v7_isolation:"Isolation Forest · V7",
  v7_mad:"Écart médian robuste · V7",v75_boosting:"Gradient boosting · V7.5",
  v75_trend:"Âge de tête projeté · V7.5"
};
const scoreNumber=new Intl.NumberFormat("fr-FR",{maximumFractionDigits:3});
const precise=v=>v==null?"—":scoreNumber.format(v);
const probability=v=>v==null?"—":v>0 && v<.001?"< 0,1 %":v<1 && v>.999?"> 99,9 %":pct(v);
const forecastSeries=[["v7_logistic","cpu"],["v7_boosting","ram"],["v75_boosting","rx"]];
const elapsedTime=seconds=>{
  const t=Math.max(0,Math.round(seconds));
  return [t>=3600?`${Math.floor(t/3600)} h`:"",t>=60?`${Math.floor(t/60)%60} min`:"",`${t%60} s`].filter(Boolean).join(" ");
};
function scoreTable(models) {
  const items=models.map(m=>{
    const unit={index:"indice",margin:"marge",seconds:"s"}[m.unit];
    const score=m.value==null?"Indisponible":`${precise(m.value)} ${unit}`;
    const threshold=m.threshold==null?"—":m.probability_threshold?pct(m.threshold):`${precise(m.threshold)} ${unit}`;
    const value=m.probability_threshold?m.probability:m.value;
    const result=value==null?badge("Sans estimation","neutral"):m.threshold==null?badge("Diagnostic","neutral"):
      value>=m.threshold?badge("Seuil atteint","warn"):badge("Sous le seuil","neutral");
    return [el("strong",scoreTitles[m.model] || m.model),score,probability(m.probability),threshold,result];
  });
  return group("",rows("Scores par modèle",["Modèle","Sortie brute","Probabilité calibrée","Seuil de comparaison","Lecture"],items),
    group("pad",el("p","Cible : début d’un retard de traitement dans 5 à 10 minutes. Les marges et indices ne sont pas des probabilités. Les seuils sont indicatifs : un dépassement isolé ne vaut pas alerte.")));
}

function replayPanel(out) {
  if(out.querySelector(".replayView")) return;
  if(!state.replay) {
    if(state.loadingReplay) return;
    state.loadingReplay=true;
    replace(out,empty("Chargement des scores du rejeu…"));
    fetch("/static/forecast-example.json",{cache:"no-store"}).then(res=>{
      if(!res.ok) throw new Error();
      return res.json();
    }).then(data=>{
      if(data.synthetic!==true || !data.observations?.length) throw new Error();
      state.replay=data;
      if(state.page==="predictions" && state.target==="models") replayPanel(out);
    }).catch(()=>{
      if(state.page==="predictions" && state.target==="models") replace(out,empty("Comparaison indisponible.",btn("Réessayer",()=>replayPanel(out))));
    }).finally(()=>{state.loadingReplay=false;});
    return;
  }
  const {observations,outcome}=state.replay;
  const selector=select(observations.map((r,i)=>[String(i),`Minute ${r.tick/60} · ${countText(r.depth,"tâche")}`]));
  selector.value=String(state.replayIndex);
  selector.setAttribute("aria-label","Minute du rejeu");
  const body=group(""),subtitle=el("p"),step=el("div",null,"scorePlot");
  const legend=group("legend forecastLegend",...forecastSeries.map(([k,color])=>el("span",scoreTitles[k],color)));
  function centerMinute() {
    const tick=step.children[state.replayIndex];
    if(tick && step.scrollWidth>step.clientWidth)
      step.scrollLeft+=tick.getBoundingClientRect().left-step.getBoundingClientRect().left-(step.clientWidth-tick.clientWidth)/2;
  }
  const choose=i=>{
    state.replayIndex=i;
    selector.value=String(i);
    const sample=observations[i],delta=outcome.onset-sample.tick;
    subtitle.textContent=`Début du retard observé ${elapsedTime(delta)} plus tard · ${delta>=300 && delta<=600?"dans":"hors de"} la fenêtre cible.`;
    body.replaceChildren(scoreTable(sample.models));
    [...step.children].forEach((b,n)=>b.setAttribute("aria-pressed",String(n===i)));
    requestAnimationFrame(centerMinute);
  };
  observations.forEach((sample,i)=>{
    const b=btn(null,()=>choose(i),"scoreTick");
    b.title=`Minute ${sample.tick/60} · ${countText(sample.depth,"tâche")}`;
    const bars=group("scoreBars");
    for(const [model,color] of forecastSeries){
      const value=sample.models.find(m=>m.model===model)?.probability;
      const bar=svgEl("svg",{viewBox:"0 0 10 100","aria-hidden":"true",class:color,preserveAspectRatio:"none"});
      if(value!=null) bar.append(svgEl("rect",{x:0,y:100-100*value,width:10,height:100*value,rx:2}));
      bars.append(bar);
      b.title+=`\n${scoreTitles[model]} : ${probability(value)}`;
    }
    b.setAttribute("aria-label",b.title);
    b.append(bars,el("small",sample.tick/60));
    step.append(b);
  });
  selector.onchange=()=>choose(Number(selector.value));
  const top=group("pad",group("toolbar",badge("Rejeu synthétique","warn"),selector),
    el("p","Même file, même minute pour tous les modèles. Résultats de laboratoire, sans lien avec vos incidents en direct."),
    el("h3","Risque de retard à 5–10 minutes · de 0 à 100 %"),legend,step,subtitle);
  const root=group("replayView",panel("Comparer les modèles · hausse de la demande",top,body));
  root.append(panel("Origine des résultats",group("pad",
    el("p","Modèles figés pilot02 et reliability01. Les probabilités sont calibrées sur les charges de la boutique. Chaque colonne du graphique représente une minute."),
    el("p",`Confirmation du témoin : ${elapsedTime(outcome.confirmed)} · retour à la normale : ${elapsedTime(outcome.recovered)} après le début du rejeu.`),
    el("p","Les forêts BGL utilisent d’autres journaux et une autre cible. Leur comparaison reste dans le tableau de bord BGL."))));
  const bgl=el("a","Tester les modèles BGL · port 8765");
  bgl.href="http://127.0.0.1:8765/";bgl.target="_blank";bgl.rel="noopener";
  root.lastElementChild.lastElementChild.append(bgl);
  choose(state.replayIndex);
  replace(out,root);
}

function liveModels(d) {
  const visible=x=>!state.selected || x.app===state.selected;
  const current=(d.outlooks || []).filter(visible);
  const states={waiting:"En attente",stale:"Mesure périmée",reached:"Seuil déjà atteint",insufficient:"Série incomplète",
    no_crossing:"Aucune projection",imminent:"Imminent",near:"Proche",quiet:"Répétition filtrée"};
  const box=group("pad",el("p","La projection linéaire estime un délai jusqu’au seuil sur 3 minutes. Elle exige 6 points sur au moins 10 s, sans lacune de plus de 10 s. Elle ne donne pas de probabilité."));
  if(current.some(r=>r.state==="quiet")) box.append(el("p","Après un retrait, une projection proche sur la même règle est filtrée pendant 60 s au plus. Une aggravation, une rupture de collecte ou un franchissement réarme la veille. L’historique reste consultable."));
  const items=current.map(r=>[r.app==="host"?appName(r.app):targetName(r),label(r.field),forecastMeasure(r,r.value),forecastMeasure(r,r.threshold),
    r.eta_s==null?states[r.state]:`${number(r.eta_s)} s`,stamp(r.at)]);
  const content=panel("Modèles en direct",box,items.length?rows("Tendances suivies",
    ["Composant","Indicateur","Mesure","Seuil","Projection linéaire","Relevé"],items):
    empty("Aucune mesure instantanée compatible avec cette projection."));
  const reasons={invalid:"Valeurs invalides",ambiguous:"Valeurs contradictoires",stale:"Aucune mesure fraîche",
    gap:"Collecte interrompue",insufficient:"Fenêtres incomplètes",reached:"Seuil atteint",
    reversal:"Hausse non soutenue",change:"Rupture de pente",noise:"Variation trop faible",
    outside:"Hors horizon",margin:"Marge positive",late:"Préparation trop longue"};
  const comparisons=current.filter(r=>r.shadow).map(r=>{
    const s=r.shadow;
    const margin=s.margin_s==null?"—":`${number(s.margin_s)} s`;
    return [r.app==="host"?appName(r.app):targetName(r),label(r.field),
      s.eta_s==null?"—":`${number(s.eta_s)} s`,margin,
      badge(reasons[s.state] || "Indisponible",s.state==="late"?"warn":"neutral")];
  });
  if(comparisons.length) {
    const shadow=el("details");
    shadow.append(el("summary","Tendance robuste · comparaison expérimentale"),
      el("p","Trois fenêtres de 10 s. Marge = délai estimé moins 30 s de préparation, hors temps de décision. Un tiret indique une abstention."),
      el("p","Qualification refusée : trop de fausses veilles. Aucun plan ne découle de cette estimation.","notice"),
      rows("Tendances suivies",["Composant","Indicateur","Délai estimé","Marge","Diagnostic"],comparisons));
    content.append(group("pad",shadow));
  }
  const queues=(d.queue_evidence || []).filter(visible);
  if(queues.length) {
    const reasons={stale:"Mesure périmée",interval:"Intervalle de 5 s requis",gap:"Collecte interrompue",
      conflict:"Horodatage contradictoire",inconsistent:"Bilan des tâches incohérent",
      insufficient:"Historique insuffisant",unconfirmed:"Pression non confirmée",
      stalled:"Progression interrompue",divergent:"Âge et débits divergents",
      reached:"Limite atteinte",outside:"Hors horizon",projected:"Franchissement projeté"};
    const causes={demand:"Hausse des arrivées",slowdown:"Baisse du débit traité",unknown:"Origine indéterminée"};
    const box=group("pad",el("h3","Files · analyse conjointe"),
      el("p","Trois intervalles de 5 s. Hypothèse à débits constants, sans droit d’intervention. La référence temporaire ne modifie pas l’apprentissage."));
    for(const q of queues) {
      const row=group("sourceLine",el("strong",targetName(q)),pair("Dernier relevé",stamp(q.at)),
        pair("Projection",reasons[q.state]));
      if(q.depth!=null) row.append(pair("Profondeur",`${q.depth} tâches`),
        pair("Âge de tête / limite",`${number(q.age_s)} s / ${number(q.limit_s)} s`),
        pair("Arrivées / fins par seconde",`${number(q.arrivals_s)} / ${number(q.completed_s)}`));
      if(q.prior_end!=null) row.append(pair(`Référence · ${stamp(q.prior_end)}`,
        `${number(q.prior_arrivals_s)} / ${number(q.prior_completed_s)} par seconde`));
      if(q.cause) row.append(pair("Hypothèse",causes[q.cause]));
      if(q.eta_s!=null) row.append(pair("Délai estimé",`${number(q.eta_s)} s`),
        pair("Marge après 30 s de préparation",`${number(q.margin_s)} s`));
      box.append(row);
    }
    content.append(box);
  }
  const learned=(d.baselines || []).filter(visible).flatMap(r=>r.bands.map(b=>{
    const key=b.field==="status"?"error_rate":b.field;
    return [targetName(r),label(key),measure(key,b.value),measure(key,b.median),measure(key,b.upper),stamp(r.at)];
  }));
  content.append(group("pad",el("h3","Référence comportementale · V8.5"),
    el("p",learned.length?"Écarts sur la dernière minute complète. Ce signal est consultatif.":"Pas de comparaison disponible : 8 minutes saines validées par régime et une minute récente exploitable sont nécessaires."),
    link("Voir l’apprentissage","learning"+(state.selected && state.selected!=="host"?"/"+state.selected:""))));
  if(learned.length) content.append(rows("Écarts appris",["Composant","Indicateur","Observé","Médiane","Limite","Fin"],learned));
  content.firstChild.append(link("Comparer les scores du rejeu","predictions//models"));
  return content;
}

function recordedScore(f) {
  if(!f || f.value==null) return "Aucun score enregistré pour cette fenêtre.";
  const v=f.method==="probability"?pct(f.value):precise(f.value);
  const limit=f.method==="probability"?pct(f.threshold):precise(f.threshold);
  return `${scoreTitles["v7_"+f.method] || f.method} : ${v} · seuil ${limit} · ${instant(f.published)}`;
}
function shopPredictions() {
  if(!state.data.shop_enabled) return panel("Boutique V7",empty("Connecteur désactivé. Démarrez la console avec --shop."));
  if(!state.shopToken || !state.shop) return panel("Scores de la boutique",empty("Connectez le profil V7 pour consulter ses prévisions.",
    link("Accéder à la boutique","shop")));
  const {latest,shadow}=state.shop;
  if(!latest || latest.stale || state.data.at-latest.tick>15) return panel("Boutique V7",
    empty("Aucune mesure récente. Les anciens scores ne sont pas présentés comme des prévisions en cours.",link("Vérifier la boutique","shop")),
    ...(latest?.forecast?.value!=null?[group("pad",el("h3","Dernière publication · historique"),el("p",recordedScore(latest.forecast)))]:[]));
  const box=group("pad",pair("Décision enregistrée",instant(latest.tick)),el("p",recordedScore(latest.forecast)));
  if(shadow?.status!=="ready" || state.data.at-shadow.tick>12) {
    box.append(el("p",shadow?.status==="loading"?"Chargement des modèles…":"Comparaison indisponible : vérifier les modèles et la fraîcheur de la collecte."));
    return panel("Boutique V7 · prévisions de la file",box);
  }
  const s=shadow.short;
  box.append(el("h3","V7.5.4 · court terme"),pair("Délai FIFO",s.eta_s==null?"—":elapsedTime(s.eta_s)),
    pair("Délai empirique",s.learned_eta_s==null?"—":elapsedTime(s.learned_eta_s)),
    pair("Résorption spontanée",pct(s.clear_rate)),pair("Cas comparables",s.support));
  const compare=shadow.comparison;
  if(!compare || state.data.at-compare.tick>=60) return panel("Boutique V7 · prévisions de la file",box,
    empty("En attente de la prochaine comparaison à la minute."));
  box.append(el("p","Les scores nécessitent une fenêtre de mesures suffisante. "+(compare.legacy_available?"":"Modèles V7 absents ou non vérifiés.")));
  return panel("Boutique · scores à "+stamp(compare.tick),box,scoreTable(compare.models));
}

function incidentPrediction(c) {
  const box=group("incidentBlock",el("h3","Prévisions avant le signal"));
  if(!c.onset) {
    box.append(el("p","Aucun instantané prédictif conservé pour cet ancien dossier."));
  } else {
    for(const f of c.onset.projections) {
      box.append(el("p",`Projection linéaire · ${stamp(f.at)} · ${label(f.field)} : ${forecastMeasure({...f,app:c.app},f.value)} → ${forecastMeasure({...f,app:c.app},f.threshold)} en ${number(f.eta_s)} s.`));
    }
    if(!c.onset.projections.length) box.append(el("p","Aucune projection linéaire concordante enregistrée avant ce signal."));
    for(const b of c.onset.baseline?.bands || []) {
      const key=b.field==="status"?"error_rate":b.field;
      box.append(el("p",`V8.5 · ${label(key)} : ${measure(key,b.value)} · limite apprise ${measure(key,b.upper)}.`));
    }
  }
  box.append(el("small","Aucun score de la boutique associé à ce dossier. Ces modèles ciblent les retards de la file de traitement."));
  return box;
}
const origins={
  host:"Mesure du poste",probe:"Configuration de la sonde",event:"Contrat de l’application",
  document:"Documentation importée",rules:"Règles locales",catalogue:"Catalogue local",
  legacy:"Rapport historique · attribution partielle",model:"Suggestion IA"
};
function sourceTag(origin,provider) {
  const text=origin==="model"?`${origins.model} · ${label(provider)}`:origins[origin] || "Origine non enregistrée";
  return el("small",text,"sourceTag "+(origin==="model"?"aiSource":""));
}
function adviceView(c) {
  const report=c.investigation;
  const box=group("adviceView");
  const advice=c.provenance?.advice || [{origin:"legacy",text:report.first}];
  for(const a of advice) {
    box.append(sourceTag(a.origin,a.provider),el("p",(a.ref?`[${a.ref}] `:"")+a.text));
  }
  if(report.status==="pending") box.append(el("small","Analyse du conseiller en cours…"));
  else if(report.status!=="local" && report.status!=="validated")
    box.append(el("small",`${label(report.provider)} · ${report.status==="rejected"?"réponse rejetée":"conseil indisponible"} · repli local.`));
  if(report.model_selected) box.append(el("small",`Ordre des contrôles proposé par ${label(report.provider)}${report.wording_status==="local"?" · formulation locale":""}.`));
  if(report.elapsed_ms!=null && report.status!=="local") box.append(el("small",`Délai du conseiller : ${duration(report.elapsed_ms)}`));
  return box;
}
function procedureView(c,procedure) {
  const doc=c.evidence?.citations?.[procedure.key];
  const origin=c.provenance.measurement==="probe"?"probe":"document";
  const box=group("procedureView",sourceTag(origin),
    el("small",`${procedure.service} · ${procedure.file} · ${procedure.locator} [${procedure.ref}]`));
  if(doc) box.append(el("blockquote",doc.statement));
  else box.append(el("small","Passage en attente de vérification."));
  return box;
}
function planView(c) {
  const plan=c.proposal;
  if(c.contradicted && plan) return el("p","Proposition initiale suspendue : le signal d’origine doit être confirmé de nouveau.","notice");
  if(!plan) return el("p",c.investigation.verdict==="ambiguous"?
    "Plusieurs pistes restent possibles. Aucune correction retenue.":"Aucune correction proposée pour ce signal.");
  const box=group("planOption",sourceTag(c.provenance?.plan),el("p",plan.plan,"focus"));
  if(plan.basis) {
    const basis=el("details");
    basis.append(el("summary","Pourquoi cette option ?"),sourceTag("rules"),el("p",plan.basis));
    box.append(basis);
  }
  if(c.provenance?.criteria.length) box.append(el("p","Retour attendu · "+c.provenance.criteria.join(" ; ")));
  box.append(el("small",`Plan : ${plan.state==="pending"&&!eligible(c)?"suspendu":label(plan.state)} · aucune exécution automatique.`));
  if(["approved","declined"].includes(plan.state)) box.append(el("p","Décision enregistrée · non exécutée"));
  return box;
}
function recoveryView(c) {
  const box=group("incidentBlock",el("h3",c.recovery?.consecutive?"Rétablissement observé":"Retour à la normale"));
  if(c.resolved) {
    const record=c.recovery;
    if(record?.consecutive) box.append(sourceTag("rules"),el("p",`${countText(record.consecutive,"observation saine","observations saines")} consécutives à la clôture.`));
    else box.append(el("p","Clôture enregistrée. Le détail des relevés de rétablissement n’a pas été conservé."));
    if(record?.observed!=null) box.append(el("p",`Dernier relevé : ${percent(record.observed)}`));
    if(record?.fields) box.append(el("p",Object.entries(record.fields).map(([k,v])=>`${label(k)} : ${measure(k,v)}`).join(" · ")));
    box.append(el("small","Aucune correction n’est démontrée par la clôture seule."));
  } else {
    const required=c.recovery_required || c.onset?.recovery_required;
    box.append(el("p",required?`${c.healthy_streak ?? 0}/${required} observations saines consécutives.`:"Rétablissement non confirmé."),
      el("small","Une absence de données ne clôture pas l’incident."));
  }
  return box;
}
function timeline(c,first,detected,resolved) {
  return group("incidentTimes",...[
    ["Premier signal",first?instant(first):"Non enregistré"],["Détection",instant(detected)],
    ["Rétablissement",resolved?instant(resolved):c.state==="resolved"?"Heure indisponible":"En cours"]
  ].map(([name,value])=>group("",el("small",name),el("strong",value))));
}
const reviewText={relation_lock:"Contention SQL",other:"Autre",none:"Aucune",configuration:"Configuration",
  capacity:"Capacité",code:"Code",unverified:"Non vérifié",improved:"Amélioration observée",
  unchanged:"Sans changement",worse:"Dégradation"};

function reviewSummary(v) {
  return `Cause : ${reviewText[v.cause]} · Action : ${reviewText[v.action]} · Résultat : ${reviewText[v.outcome]}`;
}

function reviewDialog(c) {
  const options=keys=>select(keys.map(k=>[k,reviewText[k]]));
  const cause=select([["","Choisir après vérification"],...(c.followup.state==="supported"?
    ["relation_lock","other"]:["other"]).map(k=>[k,reviewText[k]])]);
  cause.required=true;
  const action=options(["none","configuration","capacity","code","other"]);
  const outcome=options(["unverified","improved","unchanged","worse"]);
  const form=el("form");
  for(const [name,k,input] of [["Cause vérifiée","cause",cause],["Action réellement tentée","action",action],
                              ["Résultat vérifié","outcome",outcome]]) {
    const field=el("label",name);
    input.name=k;
    if(c.verification) input.value=c.verification[k];
    field.append(input);
    form.append(field);
  }
  action.onchange=()=>{
    outcome.disabled=action.value==="none";
    if(outcome.disabled) outcome.value="unverified";
  };
  action.onchange();
  const save=btn("Confirmer la revue",()=>submit(false),"primary");
  const revoke=btn("Retirer la confirmation",()=>submit(true),"danger");
  function submit(withdraw) {
    if(!withdraw && !form.reportValidity()) return;
    guarded(save,async token=>{
      revoke.disabled=true;
      try {
        const data=withdraw?{cause:"withdraw"}:{cause:cause.value,action:action.value,outcome:outcome.value};
        await api(`incidents/${c.id}/verification`,{...data,revision:c.review_revision||0});
        state.caseCache.clear();
        if(token===state.modal) $("dialog").close();
        await refresh();
      } finally {revoke.disabled=false;}
    });
  }
  modal("Revue du dossier clos",el("p",targetName(c)),el("p",
    "Confirmez uniquement les faits vérifiés indépendamment. Cette revue locale ne lance aucune action."),
    form,group("actions",save,...(c.verification?[revoke]:[])));
}

function followupView(c,entry) {
  const result=c.followup,memories=entry.data?.memories || [];
  if(!result && !memories.length) return [];
  const box=group("incidentBlock");
  if(result) {
    box.append(el("h3","Contrôle complémentaire · "+instant(result.at)),
      badge(result.state==="supported"?"Contention SQL étayée":"Attente sous la limite","neutral"),
      el("p",`${result.service} ${result.version} · attente ${duration(result.wait_ms)} (limite ${duration(result.limit_ms)}) pendant un appel de ${duration(result.duration_ms)} (limite ${duration(result.timeout_ms)}).`),
      el("p","Segment enfant reçu après la confirmation. La transaction responsable reste inconnue."));
    const refs=el("details");
    refs.append(el("summary","Références du contrôle"),el("pre",
      `Événements parent et enfant\n${result.events.join("\n")}\nRéférences documentaires\n${result.documents.join("\n")}`));
    box.append(refs);
    if(c.verification) box.append(el("p","Revue opérateur · "+instant(c.verification.at)),el("p",reviewSummary(c.verification)));
    if(c.resolved && !viewer()) box.append(btn(c.verification?"Corriger la revue":"Consigner une vérification",()=>reviewDialog(c)));
  }
  if(memories.length) {
    box.append(el("h3","Dossiers antérieurs vérifiés"),el("p","Contexte uniquement : la cause peut différer."));
    for(const v of memories) box.append(group("sourceLine",
      btn("Dossier clos le "+instant(v.resolved),()=>openCase(v.id)),el("p",reviewSummary(v))));
  }
  return [box];
}

function incidentDetails(c) {
  const entry=caseDetail(c);
  const r=c.investigation,p=c.proposal,det=c.detection;
  const why=group("incidentBlock",el("h3","Comment et pourquoi ?"));
  if(c.operation) why.append(pair("Opération concernée",c.operation),
    el("p","Seuls les succès de cette opération peuvent confirmer son rétablissement."));
  const change=c.current_signal;
  if(change) {
    const value=v=>change.field==="status"?`HTTP ${v}`:measure(change.field,v);
    const detail=change.value==null || change.field==="status"?"":` · ${value(change.value)}`;
    const limit=change.threshold==null?"":` · limite ${value(change.threshold)}`;
    why.append(el("h3","Signal actuel"),el("p",`${label(change.reason)}${detail}${limit} · ${instant(change.at)}`,"notice"));
  }
  why.append(el("h3","À la confirmation"));
  const limit=c.onset?.required;
  why.append(sourceTag(c.provenance?.measurement),
    el("p",limit?`${limit} observations défavorables consécutives.`:"Nombre de signaux de confirmation non conservé.", "focus"));
  if(c.onset) {
    const delay=c.opened-c.onset.at;
    if(delay>=0) why.append(el("p",`Délai entre le premier signal et la détection : ${delay<1?"moins d’une seconde":elapsedTime(delay)}.`));
    if(c.onset.reason!==c.reason) why.append(el("p","Signal initial : "+label(c.onset.reason)));
  }
  if(det?.code) why.append(el("p","Code documenté : "+det.code));
  if(det?.status!=null && !det.probe_error) why.append(el("p",`Dernier statut à la confirmation : HTTP ${det.status}.`));
  if(det?.probe_error) why.append(el("p",`${det.probe_error} · aucune réponse HTTP reçue.`));
  for(const rule of det?.rules || []) {
    const format=v=>c.app==="host"?percent(v):rule.metric==="oldest_age"?`${number(v)} s`:measure(rule.metric,v);
    const comparator=rule.comparator===">="?"≥":rule.comparator || "· limite";
    why.append(el("p",`${label(rule.metric)} : ${format(rule.observed)} ${comparator} ${format(rule.threshold)}${rule.count>1?` · ${countText(rule.count,"mesure")}`:""}`));
  }
  why.append(sourceTag("rules"),el("p",r.finding || r.summary));
  const action=group("incidentBlock",el("h3",c.contradicted || c.resolved?"Vérification initiale":"Vérification immédiate"),adviceView(c));
  for(const procedure of c.provenance?.procedures || []) action.append(procedureView(entry.data || c,procedure));
  action.append(el("h3","Prévention à étudier"),planView(c));
  const actions=group("actions",link("Logs associés",`logs/${c.app}/${c.trace || c.service}`),link("Prévisions de la source","predictions/"+c.app));
  if(p) actions.append(link(p.state==="pending"?(eligible(c)?"Examiner le plan":"Plan suspendu"):"Décision du plan",planLink(c)));
  const body=group("incidentBody",timeline(c,c.onset?.at,c.opened,c.resolved),group("incidentGrid",why,action,incidentPrediction(c),recoveryView(c)),...followupView(c,entry),inlineEvidence(c,entry),actions);
  if(state.citation?.id===c.id) body.prepend(el("p",state.citation.text,"notice citation"));
  return body;
}
function shopDetails(c) {
  const d=c.detection,report=c.report;
  const box=group("incidentBody",timeline(c,d?.onset,d?.confirmed || c.opened,c.resolved));
  if(d) {
    const latency=c.family==="checkout_latency";
    const value=latency?duration(d.value):pct(d.value);
    const limit=latency?"1 000 ms":c.family==="checkout_errors"?"2 %":"5 %";
    box.append(el("h3","Détection V7"),sourceTag("rules"),el("p",`${c.name} : ${value} · seuil ${limit} · ${d.count} observations.`),
      el("p",`Confirmation après ${c.family==="fulfilment_delay"?60:30} s de dépassement continu. Rétablissement après 120 s au seuil ou en dessous.`));
  }
  box.append(el("h3","Prévision à 5–10 minutes"),el("p",c.family==="fulfilment_delay"?recordedScore(c.forecast):
    "La prévision de retard de file ne s’applique pas à ce type d’incident."),el("h3","Vérification proposée"));
  if(report?.check) {
    box.append(sourceTag("catalogue"),el("p",report.check));
    if(report.ranking_status==="validated") box.append(el("small",`Classement des pistes : ${label(report.provider)}.`));
    else if(report.ranking_status && report.ranking_status!=="disabled")
      box.append(el("small",`${label(report.provider)} · repli sur le classement local.`));
  } else box.append(el("p",report?.status==="pending"?"Analyse en cours…":"Aucune procédure disponible."));
  if(report?.status==="ready") box.append(btn("Lire le rapport",()=>modal(c.name,el("pre",report.markdown))));
  if(c.comparison) box.append(el("h3","Scores publiés à "+instant(c.comparison.published)),scoreTable(c.comparison.models));
  return box;
}

function groupReply(reply) {
  const box=group("reply",el("strong",reply.synthesis));
  if(reply.ranking_status) {
    const elapsed=reply.elapsed_ms==null?"":` · ${duration(reply.elapsed_ms)}`;
    box.append(el("small",`${label(reply.provider)}${elapsed} · ${reply.model_selected?"priorité retenue · formulation locale":"repli local : "+label(reply.ranking_status)}`));
  } else box.append(sourceTag("rules"));
  for(const line of [...reply.differences,...reply.unknowns]) box.append(el("p",line));
  for(const r of reply.cases) {
    const section=group("",el("strong",`${r.alias} · ${r.service} · ${label(r.verdict)}`),el("div",r.facts));
    for(const step of r.steps) section.append(el("p",step));
    const refs=group("actions");
    for(const e of r.references) {
      const b=btn(`${r.alias} · ${e.ref}`,()=>{
        const item=state.data.incidents.find(c=>c.id===e.id);
        if(!item) return;
        const sheet=$("agentSheet");
        if(sheet.open) sheet.close();
        state.citation={id:e.id,text:`${r.alias} · ${e.ref} — ${e.text}`};
        state.focusTarget=true;
        state.target=e.id;
        state.selected="";
        $("incidentStatus").value="";
        render();
        $("detail-live-"+e.id)?.querySelector(".citation")?.scrollIntoView({block:"center"});
      });
      b.title=e.text;
      refs.append(b);
    }
    section.append(refs);
    box.append(section);
  }
  return box;
}
function incidentTable(items,shop=false) {
  if(!items.length) return empty("Aucun incident pour cette sélection.",shop?null:link("Consulter les logs","logs"));
  const table=el("table",null,shop?"incidentTable":"incidentTable liveCases");
  const header=table.createTHead().insertRow();
  const columns=["Incident","Composant","Détection","État","Durée"];
  for(const name of columns) {
    const th=el("th",name);th.scope="col";header.append(th);
  }
  for(const c of items) {
    const key=(shop?"shop-":"live-")+(c.uid || c.id);
    const body=table.createTBody(),summary=body.insertRow(),expanded=body.insertRow();
    const content=expanded.insertCell();content.colSpan=columns.length;content.id="detail-"+key;
    const trigger=btn(null,()=>{
      if(state.expanded.has(key)) state.expanded.delete(key);
      else state.expanded.add(key);
      if(shop) update();
      else drawView();
    },"incidentTrigger");
    trigger.dataset.key=key;
    trigger.setAttribute("aria-controls",content.id);
    trigger.append(icon("right"),el("span",shop?c.name:label(c.reason)));
    const source=c.operation?`${c.service} · ${c.operation}`:c.service;
    trigger.setAttribute("aria-label",`${shop?c.name:label(c.reason)} · ${source} · ${instant(c.opened)}`);
    const component=shop?c.service:c.app==="host"?"Machine locale":`${c.name} · ${source}`;
    const stateLabel=shop?c.state:c.resolved?"resolved":"open";
    const durationText=stateLabel==="resolved" && !c.resolved?"—":elapsedTime((c.resolved || state.data.at)-c.opened);
    let control=trigger;
    if(!shop) {
      const check=el("input");
      check.type="checkbox";
      check.dataset.key="check-"+c.id;
      check.checked=state.checked.has(c.id);
      check.disabled=!check.checked && state.checked.size>=5;
      check.setAttribute("aria-label",`Sélectionner ${component} · ${label(c.reason)} · ${instant(c.opened)}`);
      check.onchange=()=>changeSelection(c.id);
      const hit=el("label",null,"caseCheck");
      hit.append(check);
      control=group("caseControls",hit,trigger);
    }
    const cells=[control,el("span",component),el("time",instant(c.opened)),status(stateLabel),el("span",durationText)];
    cells.forEach((v,i)=>{const td=summary.insertCell();td.dataset.label=columns[i];td.append(v);});
    function update() {
      const open=state.expanded.has(key);
      trigger.setAttribute("aria-expanded",String(open));expanded.hidden=!open;
      body.classList.toggle("expanded",open);
      if(open && !content.childElementCount) content.append(shop?shopDetails(c):incidentDetails(c));
    }
    update();
  }
  return table;
}
