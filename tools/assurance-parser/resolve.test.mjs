import test from 'node:test';
import assert from 'node:assert/strict';
import {refine} from './resolve.mjs';
const id=n=>n.toString(16).padStart(64,'0');
const expected={repository:'owner/repo',commit:'commit',tree:'tree'};
const file=(n,path,classification='candidate_code')=>({id:id(n),type:'file',path,classification});
const ref=(n,path,target,kind='import_specifier')=>({id:id(n),type:'reference_candidate',path,target,kind});
const make=nodes=>({schema_version:1,...expected,qualification:'BLOCKED',production_authorized:false,nodes,edges:[]});
test('unique local paths are candidates, not qualification',()=>{
  const g=make([file(1,'src/a.ts'),file(2,'src/b.ts'),ref(3,'src/a.ts','./b')]);
  const r=refine(g,expected);
  assert.equal(r.reference_status_counts.unique_static_path_candidate,1);
  assert.equal(r.candidate_links[0].to,id(2));
  assert.equal(r.dependency_resolution_complete,false);
  assert.equal(r.production_authorized,false);
});
test('ambiguous extensions and external or escaping imports stay unresolved',()=>{
  const r=refine(make([file(1,'a.ts'),file(2,'b.ts'),file(3,'b.js'),ref(4,'a.ts','./b'),
    ref(5,'a.ts','../outside'),ref(6,'a.ts','react'),ref(7,'a.ts','run','unresolved_call_name')]),expected);
  assert.equal(r.reference_status_counts.ambiguous_static_path_candidates,1);
  assert.equal(r.reference_status_counts.unresolved_import,2);
  assert.equal(r.reference_status_counts.unresolved_call_or_other,1);
  assert.equal(r.candidate_links.length,2);
});
test('relative Python import needs an explicit package',()=>{
  const r=refine(make([file(1,'pkg/a.py'),file(2,'pkg/b.py'),file(3,'pkg/__init__.py'),
    ref(4,'pkg/a.py','.b'),file(5,'loose/a.py'),file(6,'loose/b.py'),ref(7,'loose/a.py','.b')]),expected);
  assert.equal(r.reference_status_counts.unique_static_path_candidate,1);
  assert.equal(r.reference_status_counts.unresolved_import,1);
});
test('reject identity mismatch and duplicate nodes',()=>{
  const g=make([file(1,'a.ts')]);
  assert.throws(()=>refine(g,{...expected,commit:'other'}));
  assert.throws(()=>refine(make([file(1,'a.ts'),file(1,'b.ts')]),expected));
});
test('test file symbols do not count as adjudicated algorithms',()=>{
  const r=refine(make([file(1,'tests/a.py','test_code'),{id:id(2),type:'symbol_candidate',path:'tests/a.py',classification:'test_code',name:'test_x',line:1}]),expected);
  assert.equal(r.passports[0].classification,'test_source_symbol');
  assert.equal(r.passports[0].algorithm_identity,'unadjudicated');
});
