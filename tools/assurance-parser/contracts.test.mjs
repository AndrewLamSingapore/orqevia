import test from 'node:test';
import assert from 'node:assert/strict';
import {checkContracts,sharedGroups,schemaDigest} from './contracts.mjs';
test('shared identities require distinct repositories and nonempty regular blobs',()=>{
  const a={repository:'a',commit:'1',entries:[['x','same',3,'100644'],['y','same',3,'100644'],['z','empty',0,'100644']]};
  const b={repository:'b',commit:'2',entries:[['q','same',3,'100755'],['z','empty',0,'100644']]};
  assert.equal(sharedGroups([a]).length,0);
  const r=sharedGroups([a,b]);
  assert.equal(r.length,1);
  assert.equal(r[0].files.length,3);
});
test('unreviewed contract version fails closed',()=>{
  assert.throws(()=>checkContracts(()=>Buffer.from('{"contract_version":"4.0.0"}')),/version/);
});
test('incomplete manifest fails closed',()=>{
  assert.throws(()=>checkContracts(()=>Buffer.from('{"contract_version":"3.0.0","schemas":{},"generated":{}}')),/scope/);
});

test('schema manifest hashes use generator JSON encoding, not raw formatting',()=>{
  const compact=Buffer.from('{"type":"object","required":["a","b"]}');
  const expanded=Buffer.from('{\n  "type": "object",\n  "required": [\n    "a",\n    "b"\n  ]\n}\n');
  assert.equal(schemaDigest(compact),schemaDigest(expanded));
  assert.notEqual(schemaDigest(compact),schemaDigest(Buffer.from('{"type":"array"}')));
});
