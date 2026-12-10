import test from 'node:test';
import assert from 'node:assert/strict';
import {validatePassports} from './passports.mjs';
const r={repositories:[{repository:'owner/repo',observed_commit:'c',algorithms:[{id:'A',path:'a.py',priority:'P0'}]}]};
const i=new Map([['owner/repo',{commit:'c',entries:[['a.py','a'.repeat(40)]]}]]);
const p={id:'A',repository:'owner/repo',commit:'c',path:'a.py',priority:'P0',qualification:'unverified',production_authorized:false,assessment:'source_reviewed_candidate',blob:'a'.repeat(40),purpose:'x',complexity:'x',limits:'x',entrypoints:['f'],invariants:['x'],tests:['x']};
const doc=passports=>({schema_version:1,scope:'all_seed_components',qualification:'BLOCKED',production_authorized:false,passports});
test('source-bound candidates remain unverified',()=>assert.equal(validatePassports(doc([p]),r,i).source_bound_component_passports,1));
test('drift, missing scope and automatic promotion fail closed',()=>{
  for(const bad of [doc([]),doc([{...p,blob:'b'.repeat(40)}]),doc([{...p,qualification:'approved'}]),doc([p,p])])assert.throws(()=>validatePassports(bad,r,i));
});

test('registered priority cannot be altered',()=>assert.throws(()=>validatePassports(doc([{...p,priority:'P2'}]),r,i)));
