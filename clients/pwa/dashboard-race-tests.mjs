// Pure deferred-response regression fixtures, not live browser acceptance.
// Usage: node dashboard-race-regressions.mjs ABSOLUTE_PATH_TO_dashboard.mjs
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {pathToFileURL} from 'node:url';
import test, {afterEach} from 'node:test';

const target=new URL('./dashboard.mjs',import.meta.url);
assert.ok(target,'Supply source or proposed dashboard path.');
const core=new URL('./core.mjs',import.meta.url).href;
const source=readFileSync(target,'utf8').replace("'./core.mjs'",JSON.stringify(core));
const settle=()=>new Promise(resolve=>setTimeout(resolve,0));
let fixtureSerial=0;
let activeRequests=[];
afterEach(async()=>{for(const request of activeRequests){if(!request.settled)request.resolve(new Response('{}',{status:401,headers:{'content-type':'application/json','X-ORQEVIA-Protocol':'orqevia.interface.v1'}}));}await settle();});

async function fixture(){
  globalThis.location={href:'https://candidate.invalid/pwa/'};
  globalThis.history={pushState(_s,_t,url){location.href=String(url);}};
  const nodes=new Map(), listeners=new Map(), documentListeners=new Map(), intervals=[];
  const node=(tag='div')=>({nodeName:tag.toUpperCase(),get ownerDocument(){return globalThis.document;},textContent:'',children:[],get childNodes(){return this.children;},classList:{toggle(){}},setAttribute(){},replaceChildren(...v){this.children=v;},append(...v){this.children.push(...v);}});
  globalThis.document={hidden:false,getElementById(id){if(!nodes.has(id))nodes.set(id,node());return nodes.get(id);},querySelectorAll(){return [];},createElement:node,addEventListener(name,fn){documentListeners.set(name,fn);}};
  globalThis.window={addEventListener(name,fn){listeners.set(name,fn);},dispatchEvent(event){listeners.get(event.type)?.(event);},scrollTo(){}};
  Object.defineProperty(globalThis,'navigator',{value:{onLine:true},configurable:true});
  globalThis.setInterval=(fn,ms)=>{intervals.push({fn,ms});return intervals.length;};
  const requests=[];
  activeRequests=requests;
  // Deliberately ignores abort: verifies caller guards even after response raced cancellation.
  globalThis.fetch=(url,options)=>new Promise((resolve,reject)=>{const request={url,options,settled:false,resolve(value){this.settled=true;resolve(value);},reject(value){this.settled=true;reject(value);}};requests.push(request);});
  const encoded=Buffer.from(source+'\n// fixture '+(++fixtureSerial)).toString('base64');
  await import('data:text/javascript;base64,'+encoded);
  return {nodes,listeners,documentListeners,intervals,requests,
    session(value){listeners.get('orqevia-session')({detail:value?{clientId:'fixture-client',generation:1,...value}:null});},
    respond(i,instance='CURRENT',observed=Date.now(),audience='fixture-client',coaching=null,work_observation=null){
      requests[i].resolve(new Response(JSON.stringify({schema_version:'orqevia.telemetry.v1',observed_at:new Date(observed).toISOString(),freshness_seconds:60,
        audience:{client_id:audience},metrics:[{metric_id:'registered_agents',collection_status:'OBSERVED',value:21}],source:{instance,revision:'a'.repeat(40)},
        coaching,work_observation,agents:Array.from({length:21},(_,n)=>({agent_id:`fixture-${n}`,name:'fixture',registration:'REGISTERED',availability:'UNKNOWN'}))}),
        {status:200,headers:{'content-type':'application/json','X-ORQEVIA-Protocol':'orqevia.interface.v1'}}));
    }
  };
}

test('No telemetry request until authenticated session is confirmed',async()=>{
  const f=await fixture();assert.equal(f.requests.length,0);
  f.session({role:'MEMBER'});assert.equal(f.requests.length,1);
  f.respond(0);await settle();assert.equal(f.nodes.get('telemetry-state').textContent,'OBSERVED');
});

test('malformed service check rows render unavailable diagnostics without rejecting the authenticated snapshot',async()=>{
  const f=await fixture();f.session({role:'MEMBER'});const stamp=new Date().toISOString();
  f.requests[0].resolve(new Response(JSON.stringify({schema_version:'orqevia.telemetry.v1',observed_at:stamp,freshness_seconds:60,
    audience:{client_id:'fixture-client'},metrics:[],agents:[],source:{instance:'fixture-host',revision:'a'.repeat(40)},
    service_health:{schema_version:'orqevia.service-health.v1',observed_at:stamp,freshness_seconds:120,status:'UNKNOWN',
      functionality:{status:'UNKNOWN',scope:'DECLARED_SERVICE_FUNCTIONAL_CHECKS_ONLY',reason:'SERVICE_PROBES_INCOMPLETE'},
      coverage:{inventory_complete:false},services:[{service_id:'backend',status:'HEALTHY',checks:[null,false,0,'invalid',[],{}]}]}}),
    {status:200,headers:{'content-type':'application/json','X-ORQEVIA-Protocol':'orqevia.interface.v1'}}));
  await settle();assert.equal(f.nodes.get('telemetry-state').textContent,'OBSERVED');assert.equal(f.nodes.get('core-services-count').textContent,'UNKNOWN');
  const details=f.nodes.get('service-health-list').children.map(node=>node.textContent);assert.ok(details.some(text=>text.includes('MALFORMED_SERVICE_CHECKS')));assert.ok(details.some(text=>text.includes('invalid-observation: UNKNOWN')));
});

test('a valid-looking measurement addressed to a different client is rejected',async()=>{
  const f=await fixture();f.session({role:'MEMBER'});f.respond(0,'OTHER',Date.now(),'other-client');await settle();
  assert.equal(f.nodes.get('telemetry-state').textContent,'UNKNOWN');assert.equal(f.nodes.get('agent-provenance-list').children.length,0);
});

test('local task events require ownership and refresh canonical work instead of inventing activity',async()=>{
  const f=await fixture();f.session({role:'MEMBER'});
  f.respond(0);await settle();
  const task={id:'owned-task',agents:['a02'],state:'RUNNING',revision:1,clientId:'fixture-client',generation:1};
  for(const wrong of [{clientId:'other-client'},{generation:0}])f.listeners.get('orqevia-task')({detail:{...task,id:'other-task',...wrong}});
  assert.equal(f.requests.length,1);
  f.listeners.get('orqevia-task')({detail:task});assert.equal(f.requests.length,2);
  assert.equal(f.nodes.get('activity-state').textContent,'UNAVAILABLE');
  const timestamp=new Date().toISOString();
  f.respond(1,'CURRENT',Date.now(),'fixture-client',null,{schema_version:'orqevia.owned-work.v1',status:'OBSERVED',scope:'OWNER_ACCOUNT',observed_at:timestamp,
    tasks:[{id:task.id,state:task.state,revision:1,agents:['a02'],progress:null,updated_at:timestamp}],
    activity:[{event:'TASK_STATE_OBSERVATION',task_id:task.id,state:task.state,timestamp}],has_more:false});await settle();
  assert.equal(f.nodes.get('activity-state').textContent,'OBSERVED TASK STATES');
  assert.equal(f.nodes.get('dashboard-task-rows').children.length,1);
  const before=f.nodes.get('dashboard-task-rows').children[0];
  f.listeners.get('orqevia-task')({detail:{...task,clientId:'other-client'}});
  assert.equal(f.nodes.get('dashboard-task-rows').children[0],before);
  f.session({role:'MEMBER'});assert.equal(f.nodes.get('activity-state').textContent,'OBSERVED TASK STATES');
  f.session(null);assert.equal(f.nodes.get('activity-state').textContent,'UNAVAILABLE');
});

test('A delayed prior-session success cannot repopulate telemetry after logout',async()=>{
  const f=await fixture();f.session({role:'OWNER'});assert.equal(f.requests.length,1);
  f.session(null);assert.equal(f.nodes.get('telemetry-state').textContent,'UNAUTHORIZED');
  f.respond(0,'OLD-SESSION');await settle();
  assert.equal(f.nodes.get('telemetry-state').textContent,'UNAUTHORIZED');
  assert.equal(f.nodes.get('agent-provenance-list').children.length,0);
  assert.doesNotMatch(f.nodes.get('telemetry-source').textContent,/OLD-SESSION/);
});

test('truncated work observations remain explicit and unreconciled revisions cannot open an unsupported task flow',async()=>{
  const f=await fixture();f.session({role:'MEMBER'});
  const timestamp=new Date().toISOString();
  f.respond(0,'CURRENT',Date.now(),'fixture-client',null,{schema_version:'orqevia.owned-work.v1',status:'OBSERVED',scope:'OWNER_ACCOUNT',observed_at:timestamp,
    tasks:[{id:'owned-task',state:'reconciliation_required',revision:null,agents:['a02'],progress:null,updated_at:timestamp}],activity:[],has_more:true});await settle();
  const rows=f.nodes.get('dashboard-task-rows').children;
  assert.equal(rows.length,2);assert.equal(rows[0].children[1].children[0].disabled,true);
  assert.match(rows[1].children[0].textContent,/Older records may exist/);
});

test('A delayed old authorization failure cannot erase a newer session measurement',async()=>{
  const f=await fixture();f.session({role:'OWNER'});f.session(null);f.session({role:'MEMBER'});
  assert.equal(f.requests.length,2);f.respond(1,'NEW-SESSION');await settle();
  f.requests[0].resolve(new Response('{}',{status:401,headers:{'content-type':'application/json','X-ORQEVIA-Protocol':'orqevia.interface.v1'}}));await settle();
  assert.equal(f.nodes.get('telemetry-state').textContent,'OBSERVED');
  assert.match(f.nodes.get('telemetry-source').textContent,/NEW-SESSION/);
  assert.equal(f.nodes.get('agent-provenance-list').children.length,21);
});

test('Offline invalidation rejects late success and clears provenance rows',async()=>{
  const f=await fixture();f.session({role:'MEMBER'});
  navigator.onLine=false;f.listeners.get('offline')();f.respond(0);await settle();
  assert.equal(f.nodes.get('telemetry-state').textContent,'OFFLINE');
  assert.equal(f.nodes.get('agent-provenance-list').children.length,0);
});

test('Expired observed data becomes stale with empty agent rows',async()=>{
  const f=await fixture();f.session({role:'MEMBER'});f.respond(0,'CURRENT',Date.now()-59000);await settle();
  assert.equal(f.nodes.get('agent-provenance-list').children.length,21);
  const originalNow=Date.now;
  try{Date.now=()=>originalNow()+2000;f.intervals.find(x=>x.ms===5000).fn();}
  finally{Date.now=originalNow;}
  assert.equal(f.nodes.get('telemetry-state').textContent,'STALE');
  assert.equal(f.nodes.get('registered-count').textContent,'UNKNOWN');
  assert.equal(f.nodes.get('agent-provenance-list').children.length,0);
});

test('Visibility suspension releases a pending slot without accepting the old response',async()=>{
  const f=await fixture();f.session({role:'MEMBER'});
  document.hidden=true;f.documentListeners.get('visibilitychange')();
  document.hidden=false;f.documentListeners.get('visibilitychange')();
  assert.equal(f.requests.length,2);f.respond(1,'FOREGROUND');await settle();f.respond(0,'BACKGROUND');await settle();
  assert.match(f.nodes.get('telemetry-source').textContent,/FOREGROUND/);
  assert.doesNotMatch(f.nodes.get('telemetry-source').textContent,/BACKGROUND/);
});

function coachingFixture(){return {status:'OBSERVED',last_event_at:new Date().toISOString(),cohort_id:'fixture-cohort',cohort_source_revision:'a'.repeat(40),controller:{availability:'OBSERVED',last_state:'WAITING'},agents:Array.from({length:21},(_,n)=>({agent_id:`fixture-${n}`,phase:'practice',state:'READY',baseline_pass:n===0?true:null,practice_pass:null,acceptance_pass:null,last_transition_at:new Date().toISOString()}))};}

test('Logout clears the previously rendered coaching panel immediately',async()=>{
  const f=await fixture();f.session({role:'MEMBER'});f.respond(0,'CURRENT',Date.now(),'fixture-client',coachingFixture());await settle();
  assert.equal(f.nodes.get('coaching-roles').children.length,21);
  f.session(null);
  assert.equal(f.nodes.get('coaching-roles').children.length,0);
  assert.equal(f.nodes.get('coaching-summary').children.length,0);
  assert.equal(f.nodes.get('coaching-state').textContent,'UNAUTHORIZED');
});

test('Offline clears coaching data as well as existing agent provenance',async()=>{
  const f=await fixture();f.session({role:'MEMBER'});f.respond(0,'CURRENT',Date.now(),'fixture-client',coachingFixture());await settle();
  navigator.onLine=false;f.listeners.get('offline')();
  assert.equal(f.nodes.get('coaching-roles').children.length,0);
  assert.equal(f.nodes.get('coaching-state').textContent,'OFFLINE');
});

test('Parent telemetry expiry clears coaching before returning from render',async()=>{
  const f=await fixture();f.session({role:'MEMBER'});f.respond(0,'CURRENT',Date.now()-59000,'fixture-client',coachingFixture());await settle();
  const originalNow=Date.now;
  try{Date.now=()=>originalNow()+2000;f.intervals.find(x=>x.ms===5000).fn();}finally{Date.now=originalNow;}
  assert.equal(f.nodes.get('coaching-roles').children.length,0);
  assert.equal(f.nodes.get('coaching-state').textContent,'STALE');
});

test('diagnostic failures back off while an online transition retries immediately',async()=>{
  const f=await fixture();f.session({role:'OWNER'});
  f.requests[0].resolve(new Response('{}',{status:503,headers:{'content-type':'application/json','X-ORQEVIA-Protocol':'orqevia.interface.v1'}}));await settle();
  assert.equal(f.nodes.get('telemetry-state').textContent,'UNAVAILABLE');
  await f.intervals.find(item=>item.ms===30000).fn();assert.equal(f.requests.length,1);
  f.listeners.get('online')();await settle();assert.equal(f.requests.length,2);
});

test('returning after a long hidden period clears expired facts before network replies',async()=>{
  const f=await fixture();f.session({role:'OWNER'});f.respond(0);await settle();
  const originalNow=Date.now;
  try{
    Date.now=()=>originalNow()+3600000;
    document.hidden=false;f.documentListeners.get('visibilitychange')();
    assert.equal(f.nodes.get('telemetry-state').textContent,'STALE');
    assert.equal(f.nodes.get('critical-count').textContent,'UNKNOWN');
    assert.equal(f.nodes.get('agent-provenance-list').children.length,0);
  }finally{Date.now=originalNow;}
});

test('Observed host gauges render values and honest availability text',async()=>{
  const f=await fixture();f.session({role:'OWNER'});
  f.requests[0].resolve(new Response(JSON.stringify({schema_version:'orqevia.telemetry.v1',observed_at:new Date().toISOString(),freshness_seconds:60,
    audience:{client_id:'fixture-client'},metrics:[
      {metric_id:'registered_agents',collection_status:'OBSERVED',value:21},
      {metric_id:'cpu',collection_status:'OBSERVED',value:0.0},
      {metric_id:'memory',collection_status:'OBSERVED',value:41.5809824346},
      {metric_id:'disk',collection_status:'OBSERVED',value:19.6828439854},
      {metric_id:'network_latency',collection_status:'OBSERVED',value:3.5}],
    source:{instance:'ABEX',revision:'a'.repeat(40)},coaching:null,agents:[]}),
    {status:200,headers:{'content-type':'application/json','X-ORQEVIA-Protocol':'orqevia.interface.v1'}}));
  await settle();
  assert.equal(f.nodes.get('metric-cpu').textContent,'0%');
  assert.equal(f.nodes.get('metric-memory').textContent,'41.6%');
  assert.equal(f.nodes.get('metric-disk').textContent,'19.7%');
  assert.equal(f.nodes.get('metric-network_latency').textContent,'3.5 ms');
  assert.match(f.nodes.get('telemetry-source').textContent,/host metrics OBSERVED/);
});

test('Absent host metrics stay unknown; logout clears previously observed gauge values',async()=>{
  const f=await fixture();f.session({role:'OWNER'});f.respond(0);await settle();
  assert.equal(f.nodes.get('metric-cpu').textContent,'UNKNOWN');
  assert.match(f.nodes.get('telemetry-source').textContent,/host gauges unavailable/);
  const g=await fixture();g.session({role:'OWNER'});
  g.requests[0].resolve(new Response(JSON.stringify({schema_version:'orqevia.telemetry.v1',observed_at:new Date().toISOString(),freshness_seconds:60,
    audience:{client_id:'fixture-client'},metrics:[{metric_id:'cpu',collection_status:'OBSERVED',value:7}],
    source:{instance:'ABEX',revision:'a'.repeat(40)},coaching:null,agents:[]}),
    {status:200,headers:{'content-type':'application/json','X-ORQEVIA-Protocol':'orqevia.interface.v1'}}));
  await settle();
  assert.equal(g.nodes.get('metric-cpu').textContent,'7%');
  g.session(null);
  assert.equal(g.nodes.get('metric-cpu').textContent,'UNKNOWN');
});

test('identity transition immediately removes the previous authorized observation before the next response',async()=>{
 const f=await fixture();f.session({role:'OWNER'});f.respond(0,'OLD-ACCOUNT');await settle();
 assert.equal(f.nodes.get('agent-provenance-list').children.length,21);
 f.session({role:'OWNER',clientId:'new-client',generation:2});
 assert.equal(f.nodes.get('telemetry-state').textContent,'UNKNOWN');
 assert.equal(f.nodes.get('agent-provenance-list').children.length,0);
 assert.doesNotMatch(f.nodes.get('telemetry-source').textContent,/OLD-ACCOUNT/);
 f.respond(1,'NEW-ACCOUNT',Date.now(),'new-client');await settle();
 assert.match(f.nodes.get('telemetry-source').textContent,/NEW-ACCOUNT/);
});
test('partially observed host gauges preserve known values and disclose incomplete coverage',async()=>{
 const f=await fixture();f.session({role:'OWNER'});
 f.requests[0].resolve(new Response(JSON.stringify({schema_version:'orqevia.telemetry.v1',observed_at:new Date().toISOString(),freshness_seconds:60,
 audience:{client_id:'fixture-client'},metrics:[{metric_id:'cpu',collection_status:'OBSERVED',value:7}],
 source:{instance:'ABEX',revision:'a'.repeat(40)},agents:[]}),
 {status:200,headers:{'content-type':'application/json','X-ORQEVIA-Protocol':'orqevia.interface.v1'}}));
 await settle();assert.equal(f.nodes.get('metric-cpu').textContent,'7%');
 assert.equal(f.nodes.get('metric-memory').textContent,'UNKNOWN');
 assert.match(f.nodes.get('telemetry-source').textContent,/1 of 4 host gauges observed; remaining gauges unavailable/);
});

test('unchanged observations retain task and agent DOM nodes while changed facts update',async()=>{
 const f=await fixture();f.session({role:'OWNER'});
 const timestamp=new Date().toISOString();
 const task={id:'owned-task',state:'RUNNING',revision:1,agents:['a02'],progress:10,updated_at:timestamp};
 const observation={schema_version:'orqevia.owned-work.v1',status:'OBSERVED',scope:'OWNER_ACCOUNT',observed_at:timestamp,tasks:[task],activity:[],has_more:false};
 f.respond(0,'CURRENT',Date.now(),'fixture-client',null,observation);await settle();
 const tasks=f.nodes.get('dashboard-task-rows'),agents=f.nodes.get('agent-provenance-list');
 const firstTask=tasks.children[0],firstAgent=agents.children[0];
 f.intervals.find(x=>x.ms===5000).fn();
 assert.equal(tasks.children[0],firstTask);assert.equal(agents.children[0],firstAgent);
 f.intervals.find(x=>x.ms===30000).fn();
 f.respond(1,'CURRENT',Date.now(),'fixture-client',null,{...observation,observed_at:new Date().toISOString()});await settle();
 assert.equal(tasks.children[0],firstTask);assert.equal(agents.children[0],firstAgent);
 f.intervals.find(x=>x.ms===30000).fn();
 f.respond(2,'CURRENT',Date.now(),'fixture-client',null,{...observation,tasks:[{...task,progress:50}]});await settle();
 assert.notEqual(tasks.children[0],firstTask);assert.equal(tasks.children[0].children[3].textContent,'50%');assert.equal(agents.children[0],firstAgent);
 f.session(null);assert.equal(agents.children.length,0);assert.notEqual(tasks.children[0],firstTask);
});


test('health detail rows retain identity on unchanged refresh and hidden page, then remove private samples on logout',async()=>{
 const f=await fixture();f.session({role:'OWNER'});
 const stamp=new Date().toISOString();
 f.requests[0].resolve(new Response(JSON.stringify({schema_version:'orqevia.telemetry.v1',observed_at:stamp,freshness_seconds:60,audience:{client_id:'fixture-client'},metrics:[],agents:[],source:{instance:'fixture-host',revision:'a'.repeat(40)},host:{captured_at:Date.parse(stamp)/1000,max_age_seconds:150,disk:{device:'PRIVATE-FIXTURE-DISK',total_bytes:1073741824}}}),{status:200,headers:{'content-type':'application/json','X-ORQEVIA-Protocol':'orqevia.interface.v1'}}));
 await settle();const details=f.nodes.get('health-observations'),row=details.children[1];
 assert.match(row.textContent,/PRIVATE-FIXTURE-DISK/);
 f.intervals.find(x=>x.ms===5000).fn();assert.equal(details.children[1],row);
 document.hidden=true;f.documentListeners.get('visibilitychange')();
 f.intervals.find(x=>x.ms===5000).fn();assert.equal(details.children[1],row);
 f.session(null);assert.ok(details.children.every(n=>!n.textContent.includes('PRIVATE-FIXTURE-DISK')));
 assert.equal(f.nodes.get('telemetry-state').textContent,'UNAUTHORIZED');
});
