import {readFileSync,writeFileSync} from 'node:fs';
import {join} from 'node:path';
import {createHash,createPublicKey,verify} from 'node:crypto';
import assert from 'node:assert/strict';
const root=process.argv[2];
if(!root)throw Error('Specify demonstration output directory');
const receipt=JSON.parse(readFileSync(join(root,'receipt.json'),'utf8'));
const payload=readFileSync(join(root,'artifact.json'));
const demoKey=readFileSync(join(root,'demo-public-key.txt'),'ascii');
const scope=['orqevia.genesis.synthetic-receipt.v1','fixed-scale-experiment-001','SYNTHETIC_ONLY','read-only-numerical-experiment','77391d290e9d0b5f1391a483af91bbe43ffd539c'];
const limit='Exploratory numerical comparison only; no inference of intention, lost civilisation or statistical significance.';
const expected=['genesis.synthetic-experiment.v1','100','200','1000',String(100*1000/1000),String(4*200*1000/1000),limit];
const bytes=v=>Buffer.from(JSON.stringify(v),'ascii');
const hex=(v,n)=>typeof v==='string'&&v.length===n&&!/[^0-9a-f]/.test(v);
function check(record,artifact,keyHex){
  try{
    if(!record||Object.keys(record).sort().join(',')!=='fields,signature')return false;
    const f=record.fields;
    if(!Array.isArray(f)||f.length!==6||!scope.every((x,i)=>f[i]===x)||!hex(f[5],64)||!hex(record.signature,128)||!hex(keyHex,64))return false;
    if(!Buffer.isBuffer(artifact)||!artifact.equals(bytes(expected))||createHash('sha256').update(artifact).digest('hex')!==f[5])return false;
    const key=createPublicKey({key:Buffer.from('302a300506032b6570032100'+keyHex,'hex'),format:'der',type:'spki'});
    return verify(null,bytes(f),key,Buffer.from(record.signature,'hex'));
  }catch{return false;}
}
const results=[];
function test(name,actual,expectedResult){assert.equal(actual,expectedResult,name);results.push({name,passed:true});}
test('original independently calculated result and signature',check(receipt,payload,demoKey),true);
test('changed artifact',check(receipt,Buffer.concat([payload,Buffer.from('!')]),demoKey),false);
const promoted=[...expected];promoted[6]='Proven historical intention';
test('unsupported interpretation',check(receipt,bytes(promoted),demoKey),false);
for(let i=0;i<6;i++){const changed=structuredClone(receipt);changed.fields[i]='changed';test('changed field '+i,check(changed,payload,demoKey),false);}
test('wrong key',check(receipt,payload,'0'.repeat(64)),false);
test('wrong signature',check({...receipt,signature:'0'.repeat(128)},payload,demoKey),false);
test('extra property',check({...receipt,authority:'production'},payload,demoKey),false);
test('malformed signature',check({...receipt,signature:receipt.signature+'\n'},payload,demoKey),false);
test('missing receipt',check(null,payload,demoKey),false);
writeFileSync(join(root,'verification-report.json'),JSON.stringify({scope:'synthetic numerical experiment only',passed:results.length,total:results.length,results},null,2));
console.log('GENESIS_SYNTHETIC_INTEROP_SUMMARY',results.length,'/',results.length);
