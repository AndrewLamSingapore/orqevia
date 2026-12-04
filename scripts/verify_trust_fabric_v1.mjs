// Independent Node verifier of the bounded synthetic thirteen-field protocol.
import {createHash,createPublicKey,verify as verifySignature} from 'node:crypto';

const domain='orqevia.trust-fabric.receipt.v1';
const products=new Set(['maxwell','velyqua','portal','genesis','living-worlds']);
const object=v=>v!==null&&typeof v==='object'&&!Array.isArray(v)&&[Object.prototype,null].includes(Object.getPrototypeOf(v));
const exact=(v,keys)=>object(v)&&Object.keys(v).length===keys.length&&keys.every(k=>Object.hasOwn(v,k));
const hex=(v,n)=>typeof v==='string'&&v.length===n&&!/[^a-f0-9]/.test(v);
const token=v=>typeof v==='string'&&v.length>=1&&v.length<=80&&/^[a-z0-9]/.test(v)&&! /[^a-z0-9._-]/.test(v);
const get=(v,k)=>Object.hasOwn(v,k)?v[k]:undefined;
function utc(v){
  if(typeof v!=='string'||v.length!==20||!/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$/.test(v)||v.startsWith('0000'))throw Error('UTC timestamp');
  const t=Date.parse(v);
  if(!Number.isFinite(t)||new Date(t).toISOString()!==v.slice(0,-1)+'.000Z')throw Error('Invalid date');
  return t;
}
export function verifyReceipt(record,artifact,pins,grants,now){
  try{
    if(!exact(record,['fields','signature'])||!hex(record.signature,128))return 'INVALID';
    const f=record.fields;
    if(!Array.isArray(f)||f.length!==13||Array.from({length:13},(_,i)=>i).some(i=>!Object.hasOwn(f,i)||typeof f[i]!=='string'))return 'INVALID';
    if(f[0]!==domain||!products.has(f[1])||![2,3,4,5].every(i=>token(f[i]))||f[6]!=='synthetic-read-only'||f[7]!=='SYNTHETIC_ONLY'||!hex(f[8],40)||!hex(f[11],64)||!hex(f[12],64))return 'INVALID';
    if(!Buffer.isBuffer(artifact)||artifact.length>65536)return 'INVALID';
    const issued=utc(f[9]),expires=utc(f[10]),observed=utc(now);
    if(!(issued<=observed&&observed<expires&&expires-issued<=300000))return 'INVALID';
    if(createHash('sha256').update(artifact).digest('hex')!==f[12])return 'INVALID';
    if(!object(pins)||!object(grants))return 'UNKNOWN';
    // Wire mapping for the test harness only; colon is forbidden in issuer/key tokens.
    const pin=get(pins,f[3]+':'+f[4]),grant=get(grants,f[5]);
    if(pin===null||pin===undefined||grant===null||grant===undefined)return 'UNKNOWN';
    if(!exact(pin,['key','not_before','not_after','revoked'])||!hex(pin.key,64)||pin.revoked!==false)return 'INVALID';
    const start=utc(pin.not_before),end=utc(pin.not_after);
    if(!(start<=issued&&issued<=observed&&observed<end&&expires<=end))return 'INVALID';
    if(!exact(grant,['product','issuer','key_id','action','scope','request_sha256','expires','revoked']))return 'INVALID';
    const deadline=utc(grant.expires);
    if(grant.product!==f[1]||grant.issuer!==f[3]||grant.key_id!==f[4]||grant.action!==f[2]||grant.scope!==f[6]||grant.request_sha256!==f[11]||grant.revoked!==false||!(observed<deadline&&expires<=deadline))return 'INVALID';
    const key=createPublicKey({key:Buffer.from('302a300506032b6570032100'+pin.key,'hex'),format:'der',type:'spki'});
    return verifySignature(null,Buffer.from(JSON.stringify(f),'ascii'),key,Buffer.from(record.signature,'hex'))?'VALID':'INVALID';
  }catch{return 'INVALID';}
}

// Strict canonical envelope: ASCII bytes, bounded before parsing, no duplicate keys.
export function verifyWire(wire,artifact,pins,grants,now){
  if(!Buffer.isBuffer(wire)||wire.length<1||wire.length>2048||wire.some(b=>b>127))return 'INVALID';
  try{
    const record=JSON.parse(wire.toString('ascii'));
    if(!exact(record,['fields','signature']))return 'INVALID';
    const expected=Buffer.from(JSON.stringify({fields:record.fields,signature:record.signature}),'utf8');
    if(!wire.equals(expected))return 'INVALID';
    return verifyReceipt(record,artifact,pins,grants,now);
  }catch{return 'INVALID';}
}
