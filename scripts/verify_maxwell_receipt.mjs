// Independent Node verifier for a fixed synthetic demonstration.
// A key from this run is a demo trust input, not an independently established issuer identity.
import { readFileSync, writeFileSync } from 'node:fs';
import { join } from 'node:path';
import { createHash, createPublicKey, verify } from 'node:crypto';
import assert from 'node:assert/strict';

const root = process.argv[2];
if (!root) throw Error('Specify demonstration output directory');
const receipt = JSON.parse(readFileSync(join(root, 'receipt.json'), 'utf8'));
const artifact = readFileSync(join(root, 'artifact.json'));
const keyHex = readFileSync(join(root, 'demo-public-key.txt'), 'ascii');
const expected = ['maxwell.synthetic-workload.v1','unstuff','40ft','700','1','5','false','10.750','2.5','12.5'];
const scope = ['orqevia.maxwell.synthetic-receipt.v1','fixed-workload-001','SYNTHETIC_ONLY','read-only-educational-estimator','9c60b839cabdd2a704a27c5a850a8a4755affe43'];
const bytes = value => Buffer.from(JSON.stringify(value),'ascii');
const exactHex = (value, length) => typeof value === 'string' && value.length === length && /^[0-9a-f]+$/.test(value);
function check(record, payload, trustedDemoKey) {
  try {
    if (!record || Object.keys(record).sort().join(',') !== 'fields,signature') return false;
    const fields = record.fields;
    if (!Array.isArray(fields) || fields.length !== 6 || !scope.every((x,i)=>fields[i]===x)) return false;
    if (!exactHex(fields[5],64) || !exactHex(record.signature,128) || !exactHex(trustedDemoKey,64)) return false;
    if (!Buffer.isBuffer(payload) || !payload.equals(bytes(expected))) return false;
    if (createHash('sha256').update(payload).digest('hex') !== fields[5]) return false;
    const key = createPublicKey({key:Buffer.from('302a300506032b6570032100'+trustedDemoKey,'hex'),format:'der',type:'spki'});
    return verify(null,bytes(fields),key,Buffer.from(record.signature,'hex'));
  } catch { return false; }
}
const results = [];
function test(name, actual, expected) {
  assert.equal(actual,expected,name);
  results.push({name,passed:true});
}
test('original Python signature and workload',check(receipt,artifact,keyHex),true);
test('tampered artifact',check(receipt,Buffer.concat([artifact,Buffer.from('!')]),keyHex),false);
for (let i=0;i<6;i++) {
  const changed=structuredClone(receipt);
  changed.fields[i]=i===5?'0'.repeat(64):'changed';
  test('changed receipt field '+i,check(changed,artifact,keyHex),false);
}
test('wrong key',check(receipt,artifact,'0'.repeat(64)),false);
test('bad signature',check({...receipt,signature:'0'.repeat(128)},artifact,keyHex),false);
test('extra property',check({...receipt,authority:'production'},artifact,keyHex),false);
test('malformed signature',check({...receipt,signature:receipt.signature+'\n'},artifact,keyHex),false);
test('missing record',check(null,artifact,keyHex),false);
writeFileSync(join(root,'verification-report.json'),JSON.stringify({scope:'synthetic source-level interop, not production authority',passed:results.length,total:results.length,results},null,2));
console.log('SYNTHETIC_INTEROP_SUMMARY',results.length,'/',results.length);
