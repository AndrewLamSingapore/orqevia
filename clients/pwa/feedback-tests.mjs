import test from 'node:test';
import assert from 'node:assert/strict';
import {feedbackModel as model} from './feedback/model.mjs';
for(const state of ['COMPLETED','FAILED','CANCELLED','COMPLETED_WITH_FAILURES'])test(`${state} is terminal without invented progress`,()=>{const m=model({state,result:'output',progress:{completed:1,total:4}});assert.equal(m.terminal,true);assert.equal(m.busy,false);assert.equal(m.progress,null);if(state!=='COMPLETED')assert.notEqual(m.resultLabel,'Result');});
for(const progress of [undefined,{completed:1,total:0},{completed:-1,total:4},{completed:5,total:4},{completed:1.5,total:4},{completed:'1',total:4},{completed:NaN,total:4},{completed:1,total:Infinity},{completed:1,total:Number.MAX_SAFE_INTEGER+1}])test(`invalid/unmeasured progress ${JSON.stringify(progress)}`,()=>{const m=model({state:'RUNNING',progress});assert.equal(m.progress,null);assert.equal(m.progressText,'');assert.equal(m.busy,true);});
test('zero and measured progress retained precisely without completion inference',()=>{assert.equal(model({state:'running',progress:{completed:0,total:12}}).progress.percent,0);const m=model({state:'running',progress:{completed:12,total:12}});assert.equal(m.progress.percent,100);assert.equal(m.state,'running');assert.equal(m.terminal,false);});
test('unknown states and offline are never success or active execution',()=>{for(const state of ['future_success','offline',undefined]){const m=model({state,result:'old'});assert.equal(m.terminal,false);assert.equal(m.busy,false);assert.match(m.resultLabel,/Last recorded/);}});
test('saved work is never inferred, including explicit false',()=>{for(const preserved of [undefined,false,'yes'])assert.equal(model({state:'failed',preserved}).preservation,'');assert.equal(model({state:'failed',preserved:true}).preservation,'Progress saved.');});
test('actions require an explicit callback and unique identity',()=>{const run=()=>{};assert.deepEqual(model({actions:[{id:'retry',label:'Retry'},{id:'ok',label:'Refresh',run},{id:'ok',label:'Duplicate',run}]}).actions,[{id:'ok',label:'Refresh',run,disabled:false}]);});
test('Chinese labels and results do not use English defaults',()=>{const m=model({state:'running',locale:'zh-CN',result:'输出',progress:{completed:2,total:4}});assert.equal(m.label,'进行中');assert.equal(m.progressText,'已完成 2 / 4');assert.equal(m.resultLabel,'中间结果（尚未完成）');});
test('caller text is bounded and never interpreted as markup',()=>{assert.equal(model({result:'<script>bad()</script>'}).result,'<script>bad()</script>');assert.equal(model({result:'x'.repeat(50000)}).result.length,40000);});

test('prototype names and malformed optional input cannot crash status rendering',()=>{for(const state of ['__proto__','toString','constructor'])assert.equal(model({state}).state,'unknown');assert.equal(model(null).state,'unknown');});

test('empty accessible labels fall back and duplicate actions cannot crowd out usable controls',()=>{
  const run=()=>{};
  const m=model({state:'running',label:'   ',actions:[
    {id:'',label:'No identity',run},{id:'blank',label:'  ',run},
    ...Array.from({length:5},()=>({id:'refresh',label:'Refresh',run})),
    {id:'cancel',label:' Cancel task ',run},{id:'help',label:'Help',run}
  ]});
  assert.equal(m.label,'Running');
  assert.deepEqual(m.actions.map(a=>[a.id,a.label]),[['refresh','Refresh'],['cancel','Cancel task'],['help','Help']]);
});
