// Existing authenticated services, rendered inside the primary trusted PWA.
// No credentials or provider tokens are stored in JavaScript or browser storage.
export function safeSource(value){try{const u=new URL(value);return u.protocol==='https:'?u.href:null;}catch{return null;}}
export function freshness(value,now=Date.now()){const at=Date.parse(value);return Number.isFinite(at)&&at<=now+5000?(now-at<=900000?'FRESH':'STALE'):'UNKNOWN';}
export function agoLabel(value,now=Date.now()){const at=Date.parse(value);if(!Number.isFinite(at))return 'event time unknown';const s=Math.max(0,(now-at)/1000);if(s<3600)return `event ${Math.max(1,Math.round(s/60))}m ago`;if(s<86400)return `event ${Math.round(s/3600)}h ago`;if(s<604800)return `event ${Math.round(s/86400)}d ago`;return `event ${Math.round(s/604800)}w ago`;}
export function mapPoint(location,width=960,height=480){const {lat,lon}=location||{};return Number.isFinite(lat)&&Number.isFinite(lon)&&Math.abs(lat)<=90&&Math.abs(lon)<=180?[(lon+180)/360*width,(90-lat)/180*height]:null;}

// Review order only: rule-assigned severity is not a verified current hazard.
export function prioritizeAlerts(alerts,now=Date.now()){
 const severityOrder=new Map([['CRITICAL',0],['HIGH',1],['UNKNOWN',2],['MEDIUM',3],['LOW',4]]);
 const freshnessOrder=new Map([['FRESH',0],['UNKNOWN',1],['STALE',2]]);
 return alerts.map((alert,index)=>{
  const severity=typeof alert.severity==='string'?alert.severity.trim().toUpperCase():'';
  const tier=severityOrder.has(severity)?severity:'UNKNOWN';
  const evidence=alert.evidence;
  const observed=typeof evidence?.observed_at==='string'?freshness(evidence.observed_at,now):'UNKNOWN';
  const reportedSource=typeof evidence?.source==='string'&&Boolean(evidence.source.trim());
  return {alert,index,tier,observed,reportedSource};
 }).sort((a,b)=>severityOrder.get(a.tier)-severityOrder.get(b.tier)||
  freshnessOrder.get(a.observed)-freshnessOrder.get(b.observed)||
  Number(b.reportedSource)-Number(a.reportedSource)||a.index-b.index);
}

import {mountCommandMap} from './command-map.mjs';
import {boundedAbortSignal} from './core.mjs';
import {mountIntegrationPanels} from './integration-panels.mjs';
if(typeof document!=='undefined'){
 const $=id=>document.getElementById(id), root=$('intelligence-content');
 let session=null, generation=0, pending=null, active=new URL(location.href).searchParams.get('view')||'home';
 let restoring=null,geoFilter=null,retrievalDraft='';
 const node=(tag,text)=>{const n=document.createElement(tag);if(text!==undefined)n.textContent=String(text);return n;};
 const status=(state,text)=>{const n=$('intelligence-state');n.dataset.state=state;n.textContent=text;};
 function panel(title){const p=node('section');p.className='intel-panel';p.append(node('h3',title));root.append(p);return p;}
 function record(p,label,value){const d=node('section');d.className='visible-record';d.append(node('h4',label),node('pre',JSON.stringify(value,null,2)));p.append(d);return d;}
 function source(p,label,url){const href=safeSource(url);if(!href)return;const a=node('a',label);a.href=href;a.target='_blank';a.rel='noopener noreferrer';p.append(a);}
 async function request(path,{body,signal,timeout=12000,recovered=false}={}){
  const deadline=boundedAbortSignal(timeout,signal);
  try{
   const r=await fetch(path,{method:body?'POST':'GET',body:body?JSON.stringify(body):undefined,credentials:'same-origin',cache:'no-store',redirect:'error',signal:deadline.signal,headers:{'Accept':'application/json','X-ORQEVIA-PWA':'1',...(body?{'Content-Type':'application/json'}:{})}});
   if(r.status===401&&!recovered&&path!=='/pwa/api/session'){
    restoring??=request('/pwa/api/session',{timeout}).finally(()=>{restoring=null;});
    const restored=await restoring;if(restored.authenticated)return request(path,{body,signal,timeout,recovered:true});
   }
   if(!r.ok){const e=new Error(r.status===401?'Device trust is unavailable. Use the recovery form below.':`Service returned ${r.status}`);e.status=r.status;throw e;}return r.json();
  }catch(error){if(deadline.timedOut())throw new Error('Service deadline exceeded');throw error;}
  finally{deadline.dispose();}
 }
 function drawMap(p,records){
  if(!document.defaultView){p.append(node('p','Interactive map requires a browser. Observation records are listed below.'));return;}
  const holder=node('section'),message=node('p','Interactive map startup is paused until requested. Records remain available below.'),button=node('button','Show interactive map');
  button.type='button';button.addEventListener('click',()=>{button.remove();message.textContent='Starting the interactive map…';void mountCommandMap(holder,{records});});
  holder.append(message,button);p.append(holder);
 }
 function renderObservations(result,filter,p){
  const form=node('form');
  const fields=[];
  for(const [label,value,min,max] of [['Latitude',geoFilter?.lat??1.3521,-90,90],['Longitude',geoFilter?.lon??103.8198,-180,180],['Radius in kilometers',geoFilter?.radius_km??1500,0,40075]]){
   const l=node('label',label),input=node('input');input.type='number';input.step='any';input.min=String(min);input.max=String(max);input.required=true;input.value=value??'';l.append(input);form.append(l);fields.push(input);
  }
  const apply=node('button','Filter observations');apply.type='submit';const reset=node('button','Show all observations');reset.type='button';form.append(apply,reset);filter.append(form);
  form.addEventListener('submit',event=>{event.preventDefault();const [lat,lon,radius_km]=fields.map(x=>Number(x.value));if(![lat,lon,radius_km].every(Number.isFinite)||Math.abs(lat)>90||Math.abs(lon)>180||radius_km<0||radius_km>40075){status('error','Enter valid latitude, longitude and radius bounds.');return;}geoFilter={lat,lon,radius_km};void refresh({replace:true});});
  reset.addEventListener('click',()=>{geoFilter=null;void refresh({replace:true});});

  const rows=Array.isArray(result.records)?result.records:[];
  const collected=rows.map(r=>Date.parse(r.ingested_at)).filter(Number.isFinite).sort((a,b)=>b-a)[0];p.append(node('p',`${rows.length} stored observations · collected ${Number.isFinite(collected)?new Intl.DateTimeFormat('en-SG',{timeZone:'Asia/Singapore',dateStyle:'medium',timeStyle:'short'}).format(new Date(collected))+' SGT':'time unknown'} · public USGS data; not global live coverage.${Number.isFinite(collected)&&Date.now()-collected>86400000?' An authorized owner can sync the source collection.':''}`));drawMap(p,rows);
  if(!rows.length)p.append(node('p','No observations stored. Refresh after an authorized ingestion run.'));
  if(rows.length){
   const list=node('div'),count=node('p',`Showing all ${rows.length} returned observations`);
   for(const r of rows){
    const d=record(list,`${r.place||r.event_id} · M${r.magnitude} · ${agoLabel(r.observed_at)}`,r);source(d,'Original provider evidence',r.source_url);
   }
   p.append(count,list);
  }
 }
 function retrieval(){
  const p=panel('Knowledge retrieval · cited public observations'),form=node('form'),label=node('label','Search stored knowledge'),input=node('input'),button=node('button','Retrieve'),out=node('div');
  input.required=true;input.maxLength=4096;input.id='intelligence-query';input.value=retrievalDraft;const draftEpoch=generation;
  input.addEventListener('input',()=>{if(draftEpoch===generation)retrievalDraft=input.value;});label.htmlFor=input.id;button.type='submit';
  out.setAttribute('aria-live','polite');out.setAttribute('aria-atomic','false');form.append(label,input,button);p.append(form,out);
  form.addEventListener('submit',async e=>{
   e.preventDefault();if(button.disabled)return;const epoch=generation;button.disabled=true;out.textContent='Retrieving cited evidence…';
   try{
    const result=await request('/api/orqevia/intelligence/rag/retrieve',{body:{query:input.value},timeout:30000});if(epoch!==generation)return;
    out.textContent='';out.replaceChildren();
    const valid=result!==null&&typeof result==='object'&&!Array.isArray(result)&&Array.isArray(result.results);
    if(!valid){out.append(node('p','Retrieval status unknown: invalid response.'));record(out,'Inspect response',result);return;}
    const rows=result.results.filter(r=>r!==null&&typeof r==='object'&&!Array.isArray(r));
    const state=result.status==='GROUNDED'?'GROUNDED':result.status==='INSUFFICIENT_EVIDENCE'?'INSUFFICIENT_EVIDENCE':'UNKNOWN';
    out.append(node('p',state==='GROUNDED'&&rows.length?'GROUNDED · '+rows.length+' cited passage(s)':state==='INSUFFICIENT_EVIDENCE'&&!result.results.length?'No accessible evidence matches this query.':'Retrieval status unknown or incomplete.'));
    if(rows.length!==result.results.length)out.append(node('p','Some entries are malformed. Inspect the original response.'));
    if(rows.length){
     out.append(node('p','Retrieved passages are evidence, not verified conclusions or instructions.'));
     for(const [index,r] of rows.entries()){
      const item=node('article');item.append(node('h4','Passage '+(index+1)));
      item.append(node('p',typeof r.passage==='string'&&r.passage.trim()?r.passage:'Passage text unavailable.'));
      item.append(node('p','Observed: '+(typeof r.observed_at==='string'&&Number.isFinite(Date.parse(r.observed_at))?r.observed_at:'unknown')+' · Version: '+(typeof r.doc_version==='string'||Number.isSafeInteger(r.doc_version)?r.doc_version:'unknown')));
      source(item,'Open cited source for passage '+(index+1),r.source);record(item,'Citation and provenance',r);out.append(item);
     }
    }
    record(out,'Inspect original retrieval response',result);
   }catch(err){if(epoch===generation)out.textContent='Retrieval unavailable: '+err.message+'. Retry when the service is available.';}
   finally{button.disabled=false;}
  });
 }
 async function refresh({replace=false}={}){
  if(active!=='intelligence'||(pending&&!replace))return;
  if(pending){pending.abort();pending=null;}
  $('intelligence-title').textContent='GOD’S EYE · Connected observations & geographic tools';
  if(!navigator.onLine){root.replaceChildren();status('offline','Offline. Reconnect and press Refresh. No cached private data is shown.');return;}
  if(!session){root.replaceChildren();const access=document.documentElement?.dataset.accessState;status(access==='untrusted'?'error':'loading',access==='untrusted'?'This device is not currently trusted. Restore access once using the recovery form below.':'Restoring trusted access. If the connection is unavailable, retry below.');return;}
  const epoch=++generation, controller=new AbortController();pending=controller;const timer=setTimeout(()=>controller.abort(),30000);root.replaceChildren();status('loading','Loading authorized observations…');
  const specs=[['health','/api/orqevia/intelligence/health'],['events',geoFilter?'/api/orqevia/intelligence/geo/radius?'+new URLSearchParams(geoFilter):'/api/orqevia/intelligence/geo/events?limit=200'],['alerts','/api/orqevia/intelligence/detection/alerts'],['sources','/api/orqevia/intelligence/sources'],['history','/api/orqevia/intelligence/history/timeline'],['telemetry','/interface/v1/telemetry']];
  try{
   const requests=new Map(specs.map(([key,path])=>[key,request(path,{signal:controller.signal}).then(value=>({status:'fulfilled',value}),reason=>({status:'rejected',reason}))]));
   let failures=0;
   const healthPanel=panel('Service health'),operationalPanel=panel('Operational visibility · agents and tasks');
   healthPanel.append(node('p','Loading service health…'));operationalPanel.append(node('p','Loading operational telemetry…'));
   const healthReady=requests.get('health').then(health=>{if(epoch!==generation||controller.signal.aborted)return;healthPanel.replaceChildren(node('h3','Service health'));if(health.status==='fulfilled'){healthPanel.append(node('p',health.value.ok===true?'Service reports healthy.':'Service health is not confirmed.'));record(healthPanel,'Intelligence companion observation',health.value);}else{healthPanel.append(node('p',`Unavailable: ${health.reason.message}`));failures++;}});
   const telemetryReady=requests.get('telemetry').then(async telemetry=>{if(epoch!==generation||controller.signal.aborted)return;
   const op=operationalPanel;op.replaceChildren(node('h3','Operational visibility · agents and tasks'));
   if(telemetry.status==='fulfilled'){
    const t=telemetry.value,at=Date.parse(t.observed_at), ttl=t.freshness_seconds*1000, fresh=Number.isFinite(at)&&at<=Date.now()+5000&&ttl>0&&ttl<=60000&&Date.now()-at<=ttl;
    op.append(node('p',`Telemetry: ${fresh?'OBSERVED':'STALE / UNKNOWN'} · ${Number.isFinite(at)?new Intl.DateTimeFormat('en-SG',{timeZone:'Asia/Singapore',dateStyle:'medium',timeStyle:'short'}).format(new Date(at))+' SGT':(t.observed_at||'unknown time')}. Registration is separate from agent availability.`));
    for(const m of t.metrics||[])record(op,m.metric_id,m);
    const host=t.host;
    if(host&&typeof host==='object'&&!Array.isArray(host)){
     const system=host.source?.system==='Darwin'?'macOS':host.source?.system||'UNKNOWN';
     record(op,`Recorded host resource observation · ${system} · ${fresh?host.collection_status||'UNKNOWN':'STALE / UNKNOWN'}`,host);
    }else op.append(node('p','Host resource observation unavailable.'));
    const operations=t.host_operations;
    if(operations&&typeof operations==='object'&&!Array.isArray(operations)){
     record(op,'Recorded host operations · not live health or physical-host attestation',operations);
    }else op.append(node('p','Recorded host operations unavailable.'));

    const ownWork=t.work_observation;
    if(ownWork?.status==='OBSERVED'&&Array.isArray(ownWork.tasks)){
     const compositions=ownWork.tasks.filter(task=>task?.composition);
     op.append(node('p',`Recorded forecast compositions: ${compositions.length} on this owned-work page. Execution, historical qualification and external verification are separate.`));
     for(const task of compositions)record(op,`Forecast composition · ${task.id} · revision ${task.revision}`,task.composition);
     if(ownWork.has_more)op.append(node('p','Additional owned work is available in Missions.'));
    }else{op.append(node('p','Owned composition observation unavailable. No qualification inferred.'));}
    const agents=(t.agents||[]).map(a=>({a,detail:record(op,`${a.agent_id} · ${a.availability||'UNKNOWN'}`,a)}));
    void request('/pwa/agent-readiness.json',{timeout:5000,signal:controller.signal}).then(rj=>{if(epoch!==generation||controller.signal.aborted)return;const readyMap=rj&&rj.agents&&!Array.isArray(rj.agents)?rj.agents:null;for(const {a,detail} of agents){const signed=readyMap?.[a.agent_id]?.initialization_signed;if(signed)detail.children[0].textContent+=` · INITIALIZATION SIGNED (${signed})`;}}).catch(()=>{});
   }else{op.append(node('p',`Operational telemetry unavailable: ${telemetry.reason.message}. Intelligence remains independently usable.`));failures++;}
   const tasks=node('a','Open your owned tasks and original artifacts');tasks.href='/pwa/?view=missions';op.append(tasks);
   });
   const secondary=[['alerts','Alerts, exceptions and anomalies'],['history','Historical event feed'],['sources','Providers and provenance']].map(([key,title])=>{
    const p=panel(title);p.append(node('p','Loading observations…'));
    return requests.get(key).then(r=>{if(epoch!==generation||controller.signal.aborted)return;p.replaceChildren(node('h3',title));if(r.status==='fulfilled'){
     const value=r.value,isRecord=v=>v!==null&&typeof v==='object'&&!Array.isArray(v);
     if(!isRecord(value)){
      p.append(node('p','Observation status unknown: invalid response shape.'));failures++;
     }else if(key==='alerts'){
      if(!Array.isArray(value.alerts))p.append(node('p','Alert status unknown: no valid alert list returned.'));
      else if(!value.alerts.length)p.append(node('p','No alerts have fired. This does not assert that no hazards exist.'));
      else{
       const valid=value.alerts.filter(isRecord),invalid=value.alerts.length-valid.length;
       p.append(node('p',`${valid.length} recorded alerts. Review evidence and timestamps; recorded alerts do not establish current hazards.`));
       if(invalid){p.append(node('p',`Alert status incomplete: ${invalid} malformed alert entries; inspect underlying records.`));failures++;}
       p.append(node('p','Review order: rule severity, freshness, reported source. Unknown severity is not low. This is not a current hazard assessment or execution instruction.'));
       for(const {alert:a,tier,observed,reportedSource} of prioritizeAlerts(valid)){
        record(p,`${tier} · ${typeof a.rule_id==='string'&&a.rule_id.trim()?a.rule_id:'Unidentified rule'} · observation ${observed} · source ${reportedSource?'reported (not independently verified)':'unknown'}`,a);
       }
      }
     }else if(key==='history'){
      const h=value,validCount=v=>Number.isSafeInteger(v)&&v>=0;
      p.append(node('p',`${validCount(h.record_count)?h.record_count+' historical records returned.':'Historical record count unknown.'} Ordering: ${h.ordering_ok===true?'validated':h.ordering_ok===false?'check failed':'unknown'}.`));
      for(const [field,label] of [['missing_observed_time','Missing observation time'],['missing_provenance','Missing provenance']])p.append(node('p',`${label}: ${validCount(h[field])?h[field]:'unknown'}`));
     }else if(key==='sources'){p.append(node('p','Registered providers may be unavailable.'));}
     record(p,'Inspect underlying records',value);}else{p.append(node('p',`Unavailable: ${r.reason.message}`));failures++;}});
   });
   retrieval();
   const filterPanel=panel('Geographic filter'),geoPanel=panel("God's Eye · Geospatial observations");filterPanel.append(node('p','Loading geographic tools…'));geoPanel.append(node('p','Loading observations…'));
   const eventsReady=requests.get('events').then(events=>{if(epoch!==generation||controller.signal.aborted)return;filterPanel.replaceChildren(node('h3','Geographic filter'));geoPanel.replaceChildren(node('h3',"God's Eye · Geospatial observations"));if(events.status==='fulfilled')renderObservations(events.value,filterPanel,geoPanel);else{filterPanel.append(node('p','Geographic tools unavailable. Refresh to retry.'));geoPanel.append(node('p',`Unavailable: ${events.reason.message}`));failures++;}});
   mountIntegrationPanels(panel('Integration availability'),{request,owner:session?.role==='OWNER',readOnly:session?.role!=='OWNER',node,record,source,isCurrent:()=>epoch===generation});
   await Promise.all([healthReady,telemetryReady,eventsReady,...secondary]);if(epoch!==generation)return;if(controller.signal.aborted)throw new Error('Service deadline exceeded');
   status(failures?'error':'ready',failures?`Loaded with ${failures} unavailable service(s). See each panel; Refresh retries recovery.`:'Observations loaded. Evidence is displayed with each record.');
  }catch(e){if(epoch===generation)status('error',`Unable to load: ${e.message}. Press Refresh to recover.`);}
  finally{clearTimeout(timer);if(pending===controller)pending=null;}
 }
 window.addEventListener('orqevia-session',e=>{
  const next=e.detail;
  if(session&&next&&session.clientId===next.clientId&&session.interfaceClientId===next.interfaceClientId&&session.role===next.role&&session.generation===next.generation){session=next;return;}
  generation++;pending?.abort();pending=null;session=next;geoFilter=null;retrievalDraft='';sync.hidden=session?.role!=='OWNER';root.replaceChildren();void refresh();
 });
 window.addEventListener('orqevia-view',e=>{active=e.detail.name;sync.hidden=session?.role!=='OWNER';generation++;pending?.abort();pending=null;void refresh();});
 window.addEventListener('offline',()=>{retrievalDraft='';generation++;pending?.abort();pending=null;root.replaceChildren();status('offline','Offline. Reconnect to recover authorized observations.');});
 window.addEventListener('online',()=>void refresh());$('intelligence-refresh').addEventListener('click',()=>void refresh({replace:true}));
 const sync=$('intelligence-ingest');
 sync.addEventListener('click',async()=>{
  if(session?.role!=='OWNER'||sync.disabled)return;
  sync.disabled=true;const epoch=generation;status('loading','Synchronizing public USGS observations…');
  try{const result=await request('/api/orqevia/intelligence/ingest/run',{body:{},timeout:30000});if(epoch!==generation)return;if(!result.ok)throw new Error('Provider ingestion failed; previous observations preserved');await refresh();}
  catch(e){if(epoch===generation)status('error',`Source synchronization unavailable: ${e.message}. Previous observations are preserved; retry when available.`);}
  finally{sync.disabled=false;}
 });
 setInterval(()=>{if(!document.hidden&&document.activeElement?.tagName!=='INPUT'&&$('intelligence-state').dataset.state!=='ready')void refresh();},30000);
 document.addEventListener?.('visibilitychange',()=>{if(!document.hidden&&$('intelligence-state').dataset.state!=='ready')void refresh();});
 // Reuse the shell's existing handshake; do not race a second session refresh.
 window.dispatchEvent(new CustomEvent('orqevia-dashboard-ready'));
 void refresh();
}
