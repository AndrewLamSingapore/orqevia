// Execute the actual UI module against deferred service responses; not device acceptance.
import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
const settle=()=>new Promise(r=>setTimeout(r,0));let serial=0;
async function fixture({empty=false,fail=false}={}){
 const nodes=new Map(),listeners=new Map(),requests=[],intervals=[];
 const element=(tag='div')=>({tag,textContent:'',dataset:{},children:[],listeners:new Map(),classList:{toggle(){}},append(...n){this.children.push(...n);},replaceChildren(...n){this.children=[...n];},addEventListener(n,f){this.listeners.set(n,f);},setAttribute(){},getContext(){return {beginPath(){},moveTo(){},lineTo(){},stroke(){},arc(){},fill(){}};}});
 globalThis.document={hidden:false,documentElement:{dataset:{}},getElementById(id){if(!nodes.has(id))nodes.set(id,element());return nodes.get(id);},createElement:element};
 globalThis.location={href:'https://abex.test/pwa/?view=intelligence'};
 Object.defineProperty(globalThis,'navigator',{value:{onLine:true},configurable:true});
 // Match browser EventTarget semantics: a component listener must not replace
 // the shell's existing offline, session or navigation listener.
 const observers=new Map();
 globalThis.window={addEventListener(n,f){if(!observers.has(n))observers.set(n,new Set());observers.get(n).add(f);listeners.set(n,e=>{for(const handler of [...observers.get(n)])handler(e);});},removeEventListener(n,f){observers.get(n)?.delete(f);},dispatchEvent(e){listeners.get(e.type)?.(e);}};
 globalThis.setInterval=f=>{intervals.push(f);};
 globalThis.fetch=async(path,options)=>{requests.push({path,options});const payload=path.endsWith('session')?{authenticated:true}:path.includes('/geo/events')?{records:empty?[]:[{event_id:'usgs-real-shaped-fixture',magnitude:5,place:'Fixture only',location:{lat:1,lon:2},source_url:'https://earthquake.usgs.gov/example',ingested_at:new Date().toISOString()}]}:path.includes('rag/retrieve')?{status:'GROUNDED',results:[{source:'https://earthquake.usgs.gov/example'}]}:path.includes('telemetry')?{observed_at:new Date().toISOString(),freshness_seconds:60,agents:[],metrics:[]}:path.endsWith('/alerts')?{alerts:[]}:path.endsWith('/health')?{ok:true}:{};return new Response(JSON.stringify(payload),{status:fail&&path.endsWith('/health')?503:200,headers:{'content-type':'application/json'}});};
 await import(new URL('./intelligence.mjs?test='+(++serial),import.meta.url));
 return {nodes,listeners,requests,intervals,session(value={clientId:'fixture',role:'OWNER'}){listeners.get('orqevia-session')({detail:value});},text(){const all=[];function walk(n){all.push(n.textContent);for(const c of n.children||[])walk(c);}walk(nodes.get('intelligence-content'));return all.join('\n');}};
}
test('first Intelligence session loads real service panels with variable agent list and cited RAG',async()=>{
 const f=await fixture();assert.equal(f.requests.length,0);f.session();await settle();await settle();
 assert.equal(f.nodes.get('intelligence-state').dataset.state,'ready');assert.match(f.text(),/Fixture only/);assert.match(f.text(),/No alerts have fired/);
 const root=f.nodes.get('intelligence-content'),rag=root.children.find(p=>p.children[0]?.textContent.startsWith('Knowledge retrieval'));
 const form=rag.children.find(n=>n.tag==='form');form.children[1].value='earthquake';await form.listeners.get('submit')({preventDefault(){}});
 assert.match(f.text(),/GROUNDED/);assert.ok(f.requests.some(r=>r.path.endsWith('rag/retrieve')&&r.options.method==='POST'));
});
test('empty observations and partial failure are explicit and Refresh recovers',async()=>{
 const f=await fixture({empty:true,fail:true});f.session();await settle();await settle();assert.equal(f.nodes.get('intelligence-state').dataset.state,'error');assert.match(f.text(),/No observations stored/);assert.match(f.text(),/Service returned 503/);
 globalThis.fetch=async()=>new Response(JSON.stringify({records:[],agents:[],metrics:[],alerts:[],ok:true}),{status:200});f.nodes.get('intelligence-refresh').listeners.get('click')();await settle();await settle();assert.equal(f.nodes.get('intelligence-state').dataset.state,'ready');
});
test('offline and logout clear data; direct God’s Eye selection reloads without enrollment',async()=>{
 const f=await fixture();f.session();await settle();await settle();navigator.onLine=false;f.listeners.get('offline')();assert.equal(f.nodes.get('intelligence-content').children.length,0);assert.equal(f.nodes.get('intelligence-state').dataset.state,'offline');
 navigator.onLine=true;f.listeners.get('orqevia-view')({detail:{name:'intelligence'}});await settle();await settle();assert.equal(f.nodes.get('intelligence-title').textContent,'GOD’S EYE · Connected observations & geographic tools');assert.equal(f.nodes.get('intelligence-state').dataset.state,'ready');f.session(null);assert.equal(f.nodes.get('intelligence-content').children.length,0);
});

test('source synchronization is owner-only and sends an authorized mutation request',async()=>{
 const f=await fixture();f.session({clientId:'fixture',role:'MEMBER'});await settle();assert.equal(f.nodes.get('intelligence-ingest').hidden,true);
 await f.nodes.get('intelligence-ingest').listeners.get('click')();assert.ok(!f.requests.some(r=>r.path.endsWith('/ingest/run')));
 f.session({clientId:'fixture',role:'OWNER'});await settle();assert.equal(f.nodes.get('intelligence-ingest').hidden,false);
 await f.nodes.get('intelligence-ingest').listeners.get('click')();assert.ok(f.requests.some(r=>r.path.endsWith('/ingest/run')&&r.options.method==='POST'));
 const prior=f.requests.filter(r=>r.path.endsWith('/ingest/run')).length;
 f.session({clientId:'fixture',role:'MEMBER'});await settle();await settle();
 assert.equal(f.nodes.get('intelligence-ingest').hidden,true);
 await f.nodes.get('intelligence-ingest').listeners.get('click')();
 assert.equal(f.requests.filter(r=>r.path.endsWith('/ingest/run')).length,prior);
});

test('geographic filters validate coordinates and request the real radius API',async()=>{
 const f=await fixture();f.session();await settle();await settle();
 const filter=f.nodes.get('intelligence-content').children.find(p=>p.children[0]?.textContent==='Geographic filter');
 const form=filter.children.find(n=>n.tag==='form'),fields=form.children.slice(0,3).map(l=>l.children[0]);
 fields[0].value=91;fields[1].value=0;fields[2].value=100;
 form.listeners.get('submit')({preventDefault(){}});assert.match(f.nodes.get('intelligence-state').textContent,/valid latitude/);
 fields[0].value=1.35;fields[1].value=103.8;
 form.listeners.get('submit')({preventDefault(){}});await settle();await settle();
 assert.ok(f.requests.some(r=>r.path.includes('/geo/radius?lat=1.35&lon=103.8&radius_km=100')));
});

test('routine same-session refresh keeps the retrieval form and current query',async()=>{
 const f=await fixture();const identity={clientId:'fixture',interfaceClientId:'interface-fixture',role:'OWNER',generation:1};f.session(identity);await settle();await settle();
 const root=f.nodes.get('intelligence-content'),rag=root.children.find(p=>p.children[0]?.textContent.startsWith('Knowledge retrieval'));
 const form=rag.children.find(n=>n.tag==='form');form.children[1].value='My unsent evidence query';
 const count=f.requests.length;f.session({...identity});await settle();
 assert.equal(f.requests.length,count);assert.ok(root.children.includes(rag));assert.equal(form.children[1].value,'My unsent evidence query');
});
test('late readiness metadata cannot recreate intelligence panels after sign-out',async()=>{
 const f=await fixture();const fetchOriginal=globalThis.fetch;let release;
 globalThis.fetch=(path,options)=>path==='/pwa/agent-readiness.json'?new Promise(resolve=>{release=resolve;}):fetchOriginal(path,options);
 f.session();await settle();await settle();assert.equal(typeof release,'function');
 assert.match(f.text(),/Open your owned tasks and original artifacts/);assert.match(f.text(),/No alerts have fired/);
 f.session(null);assert.equal(f.nodes.get('intelligence-content').children.length,0);
 release(new Response(JSON.stringify({agents:{}}),{status:200}));await settle();await settle();
 assert.equal(f.nodes.get('intelligence-content').children.length,0);
});

test('operational visibility precedes geographic tools and retrieval',async()=>{
 const f=await fixture();f.session();await settle();await settle();
 const headings=f.nodes.get('intelligence-content').children.map(p=>p.children[0]?.textContent);
 const operational=headings.indexOf('Operational visibility · agents and tasks');
 assert.ok(operational>=0);
 assert.ok(headings.indexOf('Geographic filter')>operational);
 assert.ok(headings.findIndex(h=>h?.startsWith('Knowledge retrieval'))>operational);
});

test('operational telemetry appears while geographic observations are pending',async()=>{
 const f=await fixture();const original=globalThis.fetch;let release;
 globalThis.fetch=(path,options)=>path.includes('/geo/events')?new Promise(resolve=>{release=resolve;}):original(path,options);
 f.session();await settle();await settle();
 assert.match(f.text(),/Telemetry: OBSERVED/);assert.equal(typeof release,'function');
 assert.doesNotMatch(f.text(),/Fixture only/);
 assert.match(f.text(),/No alerts have fired/);
 assert.match(f.text(),/Knowledge retrieval/);
 const root=f.nodes.get('intelligence-content'),before=[...root.children];
 assert.ok(before.some(p=>p.children[0]?.textContent==='Geographic filter'));
 release(new Response(JSON.stringify({records:[]}),{status:200}));await settle();await settle();
 assert.deepEqual(root.children,before);
 assert.equal(f.nodes.get('intelligence-state').dataset.state,'ready');
});

test('retrieval draft survives explicit refresh but not sign-out',async()=>{
 const f=await fixture();f.session();await settle();await settle();
 const query=()=>f.nodes.get('intelligence-content').children.find(p=>p.children[0]?.textContent.startsWith('Knowledge retrieval')).children.find(n=>n.tag==='form').children[1];
 query().value='Unsent private query';query().listeners.get('input')();
 f.nodes.get('intelligence-refresh').listeners.get('click')();await settle();await settle();assert.equal(query().value,'Unsent private query');
 f.session(null);f.session();await settle();await settle();assert.equal(query().value,'');
});

test('secondary intelligence remains available while telemetry is pending',async()=>{
 const f=await fixture();const original=globalThis.fetch;let release;
 globalThis.fetch=(path,options)=>path.includes('/interface/v1/telemetry')?new Promise(resolve=>{release=resolve;}):original(path,options);
 f.session();await settle();await settle();assert.equal(typeof release,'function');
 assert.match(f.text(),/No alerts have fired/);assert.match(f.text(),/Knowledge retrieval/);assert.match(f.text(),/Fixture only/);
 assert.match(f.text(),/Loading operational telemetry/);
 release(new Response(JSON.stringify({observed_at:new Date().toISOString(),freshness_seconds:60,agents:[],metrics:[]}),{status:200}));await settle();await settle();
 assert.equal(f.nodes.get('intelligence-state').dataset.state,'ready');
});

test('explicit geographic filter replaces a pending refresh without stale writes',async()=>{
 const f=await fixture();const original=globalThis.fetch;let release;
 globalThis.fetch=(path,options)=>path.includes('/interface/v1/telemetry')&&!release?new Promise(resolve=>{release=resolve;}):original(path,options);
 f.session();await settle();await settle();assert.equal(typeof release,'function');
 const root=f.nodes.get('intelligence-content'),filter=root.children.find(p=>p.children[0]?.textContent==='Geographic filter');
 const form=filter.children.find(n=>n.tag==='form');form.listeners.get('submit')({preventDefault(){}});await settle();await settle();
 assert.ok(f.requests.some(r=>r.path.includes('/geo/radius?')));assert.equal(f.nodes.get('intelligence-state').dataset.state,'ready');
 const before=[...root.children];release(new Response(JSON.stringify({agents:[],metrics:[]}),{status:200}));await settle();await settle();assert.deepEqual(root.children,before);
});

test('missing alert list is unknown rather than a false all-clear',async()=>{
 const f=await fixture();const original=globalThis.fetch;globalThis.fetch=(path,options)=>path.endsWith('/alerts')?Promise.resolve(new Response(JSON.stringify({}),{status:200})):original(path,options);
 f.session();await settle();await settle();assert.match(f.text(),/Alert status unknown/);assert.doesNotMatch(f.text(),/No alerts have fired/);
});
test('historical summary exposes missing provenance and observation time',async()=>{
 const f=await fixture();const original=globalThis.fetch;globalThis.fetch=(path,options)=>path.endsWith('/history/timeline')?Promise.resolve(new Response(JSON.stringify({record_count:3,ordering_ok:true,missing_observed_time:1,missing_provenance:2,timeline:[]}),{status:200})):original(path,options);
 f.session();await settle();await settle();assert.match(f.text(),/3 historical records returned/);assert.match(f.text(),/Missing observation time: 1/);assert.match(f.text(),/Missing provenance: 2/);
});

test('malformed secondary responses preserve raw evidence and independent panels',async()=>{
 const f=await fixture();const original=globalThis.fetch;
 const payloads=new Map([['/alerts',null],['/history/timeline',17],['/sources',[]]]);
 globalThis.fetch=(path,options)=>{for(const [suffix,payload] of payloads)if(path.endsWith(suffix))return Promise.resolve(new Response(JSON.stringify(payload),{status:200}));return original(path,options);};
 f.session();await settle();await settle();
 const root=f.nodes.get('intelligence-content');
 for(const title of ['Alerts, exceptions and anomalies','Historical event feed','Providers and provenance']){
  const p=root.children.find(n=>n.children[0]?.textContent===title);
  assert.ok(p.children.some(n=>n.textContent==='Observation status unknown: invalid response shape.'));
  assert.ok(p.children.some(n=>n.className==='visible-record'&&n.children[0]?.textContent==='Inspect underlying records'));
 }
 assert.match(f.text(),/Fixture only/);assert.match(f.text(),/Telemetry: OBSERVED/);assert.doesNotMatch(f.text(),/No alerts have fired/);
 assert.match(f.nodes.get('intelligence-state').textContent,/3 unavailable service/);assert.doesNotMatch(f.nodes.get('intelligence-state').textContent,/Unable to load/);
});
test('mixed malformed alerts remain incomplete and retain valid and raw records',async()=>{
 const f=await fixture();const original=globalThis.fetch;
 globalThis.fetch=(path,options)=>path.endsWith('/alerts')?Promise.resolve(new Response(JSON.stringify({alerts:[null,[],42,{severity:'HIGH',rule_id:'fixture-rule'},{severity:{bad:true},rule_id:7}]}),{status:200})):original(path,options);
 f.session();await settle();await settle();
 assert.match(f.text(),/2 recorded alerts/);assert.match(f.text(),/3 malformed alert entries/);assert.match(f.text(),/HIGH · fixture-rule/);assert.match(f.text(),/UNKNOWN · Unidentified rule/);
 assert.match(f.text(),/"bad": true/);assert.doesNotMatch(f.text(),/No alerts have fired/);assert.match(f.text(),/Fixture only/);
 assert.match(f.nodes.get('intelligence-state').textContent,/1 unavailable service/);
});
test('invalid history counters are unknown and never reported as zero',async()=>{
 const f=await fixture();const original=globalThis.fetch;
 globalThis.fetch=(path,options)=>path.endsWith('/history/timeline')?Promise.resolve(new Response(JSON.stringify({record_count:-1,ordering_ok:'true',missing_observed_time:'0',missing_provenance:1.5}),{status:200})):original(path,options);
 f.session();await settle();await settle();
 assert.match(f.text(),/Historical record count unknown. Ordering: unknown/);
 assert.match(f.text(),/Missing observation time: unknown/);assert.match(f.text(),/Missing provenance: unknown/);assert.match(f.text(),/Fixture only/);
});

test('alert review prioritizes recorded severity without downgrading unknown evidence',async()=>{
 const f=await fixture();const original=globalThis.fetch;
 const now=new Date().toISOString(),stale=new Date(Date.now()-3600000).toISOString();
 const alerts=[
  {severity:'LOW',rule_id:'low'},
  {severity:'HIGH',rule_id:'high-stale',evidence:{source:'USGS',observed_at:stale}},
  {severity:'unrecognized',rule_id:'unknown'},
  {severity:'HIGH',rule_id:'high-fresh',evidence:{source:'USGS',observed_at:now}},
  {severity:'CRITICAL',rule_id:'critical'},
  {severity:'MEDIUM',rule_id:'medium'},
  {severity:'HIGH',rule_id:'high-no-source',evidence:{observed_at:now}},
  {severity:'HIGH',rule_id:'high-unknown'}
 ];
 globalThis.fetch=(path,options)=>path.endsWith('/alerts')?Promise.resolve(new Response(JSON.stringify({alerts}),{status:200})):original(path,options);
 f.session();await settle();await settle();
 const panel=f.nodes.get('intelligence-content').children.find(p=>p.children[0]?.textContent==='Alerts, exceptions and anomalies');
 const labels=panel.children.filter(n=>n.className==='visible-record').map(n=>n.children[0].textContent);
 assert.deepEqual(labels.map(l=>l.split(' · ')[1]),['critical','high-fresh','high-no-source','high-unknown','high-stale','unknown','medium','low',undefined]);
 assert.match(labels[1],/observation FRESH · source reported \(not independently verified\)/);
 assert.match(labels[4],/observation STALE/);assert.match(labels[5],/UNKNOWN · unknown · observation UNKNOWN · source unknown/);
 assert.match(f.text(),/not a current hazard assessment or execution instruction/);
 const raw=panel.children.filter(n=>n.className==='visible-record').at(-1).children[1].textContent;
 assert.deepEqual(JSON.parse(raw).alerts,alerts);
});
test('alert priority ties preserve input order and future observations are unknown',async()=>{
 const {prioritizeAlerts}=await import('./intelligence.mjs');
 const now=Date.parse('2026-12-18T12:00:00Z');
 const alerts=[{severity:'HIGH',rule_id:'first',evidence:{observed_at:'2026-12-19T12:00:00Z'}},{severity:'HIGH',rule_id:'second'}];
 const before=JSON.stringify(alerts),result=prioritizeAlerts(alerts,now);
 assert.deepEqual(result.map(r=>r.alert.rule_id),['first','second']);
 assert.deepEqual(result.map(r=>r.observed),['UNKNOWN','UNKNOWN']);
 assert.equal(JSON.stringify(alerts),before);
});

test('knowledge retrieval presents atomic cited passages before directly visible raw evidence',async()=>{
 const f=await fixture();const original=globalThis.fetch;
 const result={status:'GROUNDED',results:[{passage:'Observed temperature: 26 C',source:'https://example.org/evidence',observed_at:'2026-12-18T12:00:00Z',doc_version:2,content_is_authority:false},{passage:'<script>untrusted</script>',source:'javascript:alert(1)'}]};
 globalThis.fetch=(path,options)=>path.endsWith('/rag/retrieve')?Promise.resolve(new Response(JSON.stringify(result),{status:200})):original(path,options);
 f.session();await settle();await settle();
 const panel=f.nodes.get('intelligence-content').children.find(p=>p.children[0]?.textContent.startsWith('Knowledge retrieval'));
 const form=panel.children.find(n=>n.tag==='form');form.children[1].value='temperature';await form.listeners.get('submit')({preventDefault(){}});
 const out=panel.children.at(-1),items=out.children.filter(n=>n.tag==='article');
 assert.equal(items.length,2);assert.equal(items[0].children[1].textContent,'Observed temperature: 26 C');
 assert.match(items[0].children[2].textContent,/Version: 2/);assert.equal(items[0].children.find(n=>n.tag==='a').href,'https://example.org/evidence');
 assert.equal(items[1].children[1].textContent,'<script>untrusted</script>');assert.ok(!items[1].children.some(n=>n.tag==='a'));
 assert.ok(!out.children.some(n=>n.tag==='pre'));
 const raw=out.children.at(-1);assert.equal(raw.tag,'section');assert.equal(raw.children[0].tag,'h4');assert.equal(raw.className,'visible-record');assert.deepEqual(JSON.parse(raw.children[1].textContent),result);
});

test('invalid and empty retrieval responses do not claim verified evidence',async()=>{
 const f=await fixture();const original=globalThis.fetch;let payload=null;
 globalThis.fetch=(path,options)=>path.endsWith('/rag/retrieve')?Promise.resolve(new Response(JSON.stringify(payload),{status:200})):original(path,options);
 f.session();await settle();await settle();
 const panel=f.nodes.get('intelligence-content').children.find(p=>p.children[0]?.textContent.startsWith('Knowledge retrieval'));
 const form=panel.children.find(n=>n.tag==='form');form.children[1].value='test';
 const submit=()=>form.listeners.get('submit')({preventDefault(){}});
 await submit();assert.match(f.text(),/Retrieval status unknown: invalid response/);
 payload={status:'GROUNDED',results:[null]};await submit();assert.match(f.text(),/Retrieval status unknown or incomplete/);assert.match(f.text(),/Some entries are malformed/);
 payload={status:'INSUFFICIENT_EVIDENCE',results:[]};await submit();assert.match(f.text(),/No accessible evidence matches this query/);
});

test('all returned observations and their original fields render without a disclosure or batching control',async()=>{
 const f=await fixture(),original=globalThis.fetch;
 const records=Array.from({length:500},(_,i)=>({event_id:'fixture-'+i,place:'Observation '+i,magnitude:4,location:{lat:1,lon:2},source_url:'https://example.org/'+i,ingested_at:new Date().toISOString()}));
 globalThis.fetch=(path,options)=>path.includes('/geo/events')?Promise.resolve(new Response(JSON.stringify({records}),{status:200})):original(path,options);
 f.session();await settle();await settle();
 const panel=f.nodes.get('intelligence-content').children.find(p=>p.children[0]?.textContent==="God's Eye · Geospatial observations");
 const list=panel.children.find(n=>n.tag==='div'&&n.children.some(c=>c.className==='visible-record'));
 assert.equal(list.children.length,500);
 assert.match(f.text(),/Showing all 500 returned observations/);
 assert.ok(!panel.children.some(n=>n.textContent==='Show more observations'));
 assert.ok(list.children.every(n=>n.tag==='section'&&n.children[0].tag==='h4'&&n.children[1].tag==='pre'));
 assert.deepEqual(list.children.map(d=>JSON.parse(d.children[1].textContent)),records);
});

test('authorized Command Center evidence uses visible sections, not collapsible disclosure controls',()=>{
 const html=readFileSync(new URL('./index.html',import.meta.url),'utf8');
 assert.doesNotMatch(html,/<\/?(?:details|summary)\b/i);
 for(const path of ['academy','command-center','activity-pockets','intelligence-capabilities','workspace-tools','knowledge','intelligence']){
  const source=readFileSync(new URL('./'+path+'.mjs',import.meta.url),'utf8');
  assert.doesNotMatch(source,/(?:createElement|create|make|node)\(['"](?:details|summary)['"]\s*[,)]/,path);
 }
 // Owner-only records remain protected; inactive operation fields remain visible but disabled.
 assert.match(html,/<section id="private-knowledge" class="intel-panel" hidden>/);
 assert.match(html,/<div id="fabric-image-upload">/);
 assert.match(html,/id="fabric-image-file" type="file" disabled/);
});

test('God’s Eye displays recorded composition, failed gate and absent external attestation directly',async()=>{
 const f=await fixture(), original=globalThis.fetch;
 globalThis.fetch=async(path,options)=>path.includes('telemetry')?new Response(JSON.stringify({
   observed_at:new Date().toISOString(),freshness_seconds:60,agents:[],metrics:[],
   work_observation:{status:'OBSERVED',tasks:[{id:'fixture-task',revision:0,composition:{
     template:'world-unemployment-forecast.v1',status:'COMPLETED',qualification:'HISTORICAL_GATE_FAILED',
     authority_engine_attestation:'NOT_ESTABLISHED',stages:[{name:'verify',agent:'a18',status:'COMPLETED'}],
     qualification_evidence:{holdout_coverage_count:6,holdout_count:10}
   }}]}
 }),{status:200}):original(path,options);
 f.session();await settle();await settle();
 assert.match(f.text(),/Recorded forecast compositions: 1/);
 assert.match(f.text(),/HISTORICAL_GATE_FAILED/);
 assert.match(f.text(),/NOT_ESTABLISHED/);
 assert.match(f.text(),/"holdout_coverage_count": 6/);
 f.session(null);assert.equal(f.nodes.get('intelligence-content').children.length,0);
});

test('God’s Eye shows host operating system, failure boundaries and recorded operation evidence directly',async()=>{
 const f=await fixture(), original=globalThis.fetch;
 globalThis.fetch=async(path,options)=>path.includes('telemetry')?new Response(JSON.stringify({
  observed_at:new Date().toISOString(),freshness_seconds:60,agents:[],metrics:[],
  host:{collection_status:'PARTIAL',source:{system:'Darwin',writer_trust:'NOT_ATTESTED'},values:{network_latency_ms:null}},
  host_operations:{status:'OBSERVED',scope:'RECORDED_GUARDED_OPERATIONS_NOT_LIVE_HEALTH',records:[
   {executor_system:'Linux',status:'COMPLETED',exit_code:0},{executor_system:'Windows',status:'EXECUTION_TIMEOUT'},
   {executor_system:'Darwin',status:'COMPLETED',cpu_affinity_applied:false}]}
 }),{status:200}):original(path,options);
 f.session();await settle();await settle();
 assert.match(f.text(),/Recorded host resource observation · macOS · PARTIAL/);
 assert.match(f.text(),/NOT_ATTESTED/);assert.match(f.text(),/EXECUTION_TIMEOUT/);
 assert.match(f.text(),/"executor_system": "Linux"/);assert.match(f.text(),/"cpu_affinity_applied": false/);
 f.session(null);assert.equal(f.nodes.get('intelligence-content').children.length,0);
});
