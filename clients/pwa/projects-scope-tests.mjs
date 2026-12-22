import test from 'node:test';
import assert from 'node:assert/strict';
import vm from 'node:vm';
import {readFileSync} from 'node:fs';
const source=readFileSync(new URL('./projects.mjs',import.meta.url),'utf8');
function node(){
  return {textContent:'',className:'',disabled:false,children:[],elements:{content:{value:''},decision_style:{value:''},challenge_style:{value:''},verbosity:{value:''},mbti_tag:{value:''}},dataset:{},handlers:new Map(),
    classList:{add(){},remove(){},toggle(){}},addEventListener(name,fn){this.handlers.set(name,fn);},
    replaceChildren(){this.children=[];this.textContent='';},append(...children){this.children.push(...children);}};
}
function fixture(){
  const nodes=new Map(), pending=[], calls=[];
  const get=id=>{if(!nodes.has(id))nodes.set(id,node());return nodes.get(id);};
  const response=value=>({ok:true,headers:{get(){return 'application/json';}},json:async()=>value});
  const context=vm.createContext({document:{getElementById:get,querySelectorAll(){return [];},createElement:node},fetch:(path,options)=>{
    calls.push({path,options});
    if(path==='/pwa/api/session')return Promise.resolve(response({authenticated:false}));
    return new Promise((resolve,reject)=>pending.push({path,resolve:value=>resolve(response(value)),reject}));
  },encodeURIComponent,setTimeout,FormData:class {constructor(form){this.fields=form.elements;}get(key){return this.fields[key]?.value??null;}}});
  vm.runInContext(source,context);
  const take=path=>{const i=pending.findIndex(x=>x.path===path);assert.notEqual(i,-1,path);return pending.splice(i,1)[0];};
  return {get,context,calls,pending,take,open:agent=>vm.runInContext('openNotebook('+JSON.stringify(agent)+')',context)};
}
const flush=()=>new Promise(resolve=>setImmediate(resolve));
const profile=(overrides={})=>({profile_id:'neutral',enabled:false,decision_style:'balanced',challenge_style:'constructive',verbosity:0.4,directness:0.5,exploration:0.5,collaboration:0.5,mbti_tag:null,...overrides});
const record=agent=>({section:'evidence',record_type:'note',verification_status:'agent_reported',version:1,updated_at:'fixture',content:{text:agent},source:'fixture'});
test('out-of-order notebook reads never overwrite the selected agent',async()=>{
  const f=fixture();
  const a=f.open('a'),b=f.open('b');
  assert.equal(f.get('export-notebook').disabled,true);
  assert.equal(f.get('record-fields').disabled,true);
  f.take('/pwa/api/notebooks/b?limit=100').resolve({records:[record('b')]});
  await flush();
  f.take('/pwa/api/notebooks/conditioning/b').resolve({profile:profile()});
  await b;
  assert.equal(f.get('notebook-title').textContent,'B');
  const rendered=f.get('notebook-records').children[0];
  assert.match(rendered.children[1].textContent,/"b"/);
  f.take('/pwa/api/notebooks/a?limit=100').resolve({records:[record('a')]});
  await a;
  assert.equal(f.get('notebook-records').children[0],rendered);
  assert.equal(f.pending.length,0);
  assert.equal(f.get('export-notebook').disabled,false);
  assert.equal(f.get('record-fields').disabled,false);
});
test('a failed selection clears old records and keeps export unavailable',async()=>{
  const f=fixture(),a=f.open('a');
  f.take('/pwa/api/notebooks/a?limit=100').reject(Error('fixture failure'));
  await a;
  assert.equal(f.get('notebook-records').children.length,0);
  assert.equal(f.get('export-notebook').disabled,true);
  assert.equal(f.get('record-fields').disabled,true);
  assert.match(f.get('notebook-search-results').textContent,/unavailable/i);
});
test('a pending draft is not transferred to a different notebook',async()=>{
  const f=fixture(),a=f.open('a');
  f.take('/pwa/api/notebooks/a?limit=100').resolve({records:[]});await flush();
  f.take('/pwa/api/notebooks/conditioning/a').resolve({profile:profile()});await a;
  f.get('record-form').elements.content.value='unsaved memory';
  await f.open('b');
  assert.equal(f.get('notebook-title').textContent,'A');
  assert.equal(f.pending.length,0);
  assert.match(f.get('notebook-search-results').textContent,/draft/i);
});
test('JSON mutations preserve content type, same-origin credentials and no-store',async()=>{
  const f=fixture();
  const call=vm.runInContext('mutate("/pwa/api/notebooks/search","POST",{query:"fixture"})',f.context);
  const options=f.calls.at(-1).options;
  assert.equal(options.headers['Content-Type'],'application/json');
  assert.equal(options.headers['X-ORQEVIA-PWA'],'1');
  assert.equal(options.credentials,'same-origin');
  assert.equal(options.cache,'no-store');
  f.take('/pwa/api/notebooks/search').resolve({});await call;
});

test('conditioning displays the complete profile and preserves read-only settings',async()=>{
  const f=fixture(),a=f.open('a');
  f.take('/pwa/api/notebooks/a?limit=100').resolve({records:[]});await flush();
  const saved=profile({profile_id:'existing',enabled:true,decision_style:'analytical',challenge_style:'skeptical',verbosity:0.7,directness:0.8,exploration:0.2,collaboration:0.9,mbti_tag:'INTJ'});
  f.take('/pwa/api/notebooks/conditioning/a').resolve({profile:saved});await a;
  const fields=f.get('conditioning-form').elements;
  assert.equal(fields.decision_style.value,'analytical');
  assert.equal(fields.verbosity.value,'0.7');
  assert.equal(fields.mbti_tag.value,'INTJ');
  assert.deepEqual(JSON.parse(f.get('conditioning-profile').textContent),saved);
  fields.verbosity.value='0.6';
  const write=vm.runInContext('setConditioning(true)',f.context);
  const body=JSON.parse(f.calls.at(-1).options.body);
  assert.deepEqual(body,{...saved,verbosity:0.6});
  f.take('/pwa/api/notebooks/conditioning/a').resolve({agent_id:'a',version:2,...body});await write;
  fields.decision_style.value='empathetic';
  const disable=vm.runInContext('setConditioning(false)',f.context);
  const disabled=JSON.parse(f.calls.at(-1).options.body);
  assert.deepEqual(disabled,{...body,enabled:false});
  f.take('/pwa/api/notebooks/conditioning/a').resolve({agent_id:'a',version:3,...disabled});await disable;
  assert.equal(fields.decision_style.value,'analytical');
  assert.equal(f.get('conditioning-state').textContent,'Disabled');
});
test('invalid conditioning profile cannot enable editing or export',async()=>{
  const f=fixture(),a=f.open('a');
  f.take('/pwa/api/notebooks/a?limit=100').resolve({records:[]});await flush();
  f.take('/pwa/api/notebooks/conditioning/a').resolve({profile:{enabled:true}});await a;
  assert.equal(f.get('export-notebook').disabled,true);
  assert.equal(f.get('conditioning-state').textContent,'Unavailable');
});
