import test from 'node:test';
import assert from 'node:assert/strict';
import {analyze} from './adjudicate.mjs';
const file=(id,path,classification='candidate_code')=>({id,path,type:'file',classification});
const symbol=(id,path,name)=>({id,path,type:'symbol_candidate',name,line:1});
const ref=(id,path,target,kind='import_specifier')=>({id,path,type:'reference_candidate',kind,target,line:2});
const graph=nodes=>({schema_version:1,repository:'owner/repo',commit:'rev',tree:'tree',qualification:'BLOCKED',production_authorized:false,nodes});
const registry=algorithms=>({repositories:[{repository:'owner/repo',observed_commit:'rev',algorithms}]});
test('seed priority is source-bound and not qualification',()=>{
  const g=graph([file('a','src/a.ts'),symbol('s','src/a.ts','calculate'),file('b','tests/b.ts','test_code'),symbol('t','tests/b.ts','test')]);
  const r=analyze(g,registry([{path:'src/a.ts',id:'A',priority:'P0'}]));
  assert.equal(r.seed_paths_validated,1);
  assert.equal(r.queue[0].lane,'seed_P0');
  assert.equal(r.queue[0].qualification,'unverified');
  assert.equal(r.lane_counts.test_assurance,1);
  assert.throws(()=>analyze(g,registry([{path:'missing.ts',id:'B',priority:'P1'}])),/seed source/);
});
test('TypeScript model substitutes explicit .js imports with pinned .ts files',()=>{
  const g=graph([file('a','src/a.ts'),file('b','src/b.ts'),ref('r','src/a.ts','./b.js')]);
  const r=analyze(g,registry([]));
  assert.equal(r.links[0].to,'b');
  assert.equal(r.links[0].status,'candidate_not_verified');
});
test('Python root model distinguishes packages and unresolved names',()=>{
  const g=graph([file('a','main.py'),file('b','pkg/mod.py'),file('c','pkg/__init__.py'),
    ref('r','main.py','pkg.mod'),ref('x','main.py','external')]);
  const r=analyze(g,registry([]));
  assert.equal(r.reference_model_counts.python_root_model_candidate,1);
  assert.equal(r.reference_model_counts.unresolved,1);
});
test('same-file name candidates are not bound call edges',()=>{
  const g=graph([file('a','a.py'),symbol('b','a.py','f'),ref('r','a.py','f','unresolved_call_name')]);
  const r=analyze(g,registry([]));
  assert.equal(r.links[0].kind,'same_file_name_candidate');
  assert.equal(r.dependency_resolution_complete,false);
});
