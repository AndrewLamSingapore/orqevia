import fs from 'node:fs';
import path from 'node:path';
import {pathToFileURL} from 'node:url';
const check=(ok,msg)=>{if(!ok)throw new Error(msg);};
export function validatePassports(doc,registry,inventories){
  check(doc.schema_version===1&&doc.scope==='P0_seed_components_only'&&doc.qualification==='BLOCKED'&&doc.production_authorized===false,'invalid boundary');
  const expected=new Map(registry.repositories.flatMap(r=>r.algorithms.filter(a=>a.priority==='P0').map(a=>[a.id,{...a,repository:r.repository,commit:r.observed_commit}])));
  const seen=new Set();
  for(const p of doc.passports){
    const e=expected.get(p.id);
    check(e&&!seen.has(p.id),'unknown or duplicate seed');seen.add(p.id);
    check(p.repository===e.repository&&p.commit===e.commit&&p.path===e.path&&p.priority==='P0','seed identity mismatch');
    check(p.qualification==='unverified'&&p.production_authorized===false&&p.assessment==='source_reviewed_candidate','invalid promotion');
    const i=inventories.get(p.repository);
    check(i?.commit===p.commit,'inventory revision mismatch');
    const found=i.entries.find(row=>row[0]===p.path);
    check(found&&found[1]===p.blob&&/^[a-f0-9]{40}$/.test(p.blob),'source blob mismatch');
    for(const k of ['purpose','complexity','limits'])check(typeof p[k]==='string'&&p[k].trim().length>0,'empty assessment');
    for(const k of ['entrypoints','invariants','tests'])check(Array.isArray(p[k])&&p[k].length>0&&p[k].every(x=>typeof x==='string'&&x.trim()),'empty review requirement');
  }
  check(seen.size===expected.size,'incomplete P0 scope');
  return {source_bound_component_passports:seen.size,qualification:'BLOCKED',production_authorized:false};
}
function main(){
  const dir=process.argv[2]??'governance/algorithm-assurance';
  const read=p=>JSON.parse(fs.readFileSync(p,'utf8'));
  const registry=read(path.join(dir,'registry.json'));
  const index=read(path.join(dir,'discovery/index.json'));
  const inventories=new Map(index.repositories.map(r=>[r.repository,read(path.join(dir,'discovery',path.basename(r.inventory_path)))]));
  console.log('OAAF_PASSPORT_SUMMARY '+JSON.stringify(validatePassports(read(path.join(dir,'p0-passports.json')),registry,inventories)));
}
if(process.argv[1]&&import.meta.url===pathToFileURL(process.argv[1]).href)main();
