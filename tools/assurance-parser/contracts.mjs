// Source-only cross-repository contract parity. Never execute consumer code.
import fs from 'node:fs';
import path from 'node:path';
import crypto from 'node:crypto';
import {execFileSync} from 'node:child_process';
import {pathToFileURL} from 'node:url';

const owner='AndrewLamSingapore/';
const canonical='AndrewLamSingapore';
const schemaNames=['action-envelope-v1.schema.json','event-envelope-v1.schema.json','policy-state-v1.schema.json','portfolio-event-v1.schema.json','reasoning-output-v1.schema.json','verification-v1.schema.json'];
const generatedNames=['generated/javascript/validators.js','generated/javascript/validators.cjs','generated/typescript/validators.ts','generated/python/portfolio_contracts.py'];
const consumers={
  orqevia:{manifests:['contracts/portfolio-contracts.manifest.json'],generated:{'generated/python/portfolio_contracts.py':'app/generated/portfolio_contracts.py'}},
  'authority-engine':{manifests:['contracts/portfolio-contracts.manifest.json','api/generated/portfolio-contracts.manifest.json'],generated:{'generated/javascript/validators.js':'api/generated/portfolio-contracts.js'}},
  velyqua:{manifests:['contracts/portfolio-contracts.manifest.json','src/contracts/portfolio-contracts.manifest.json'],generated:{'generated/javascript/validators.cjs':'api/generated/portfolio-contracts.cjs','generated/typescript/validators.ts':'src/contracts/portfolioContracts.ts'}},
  'the-portal':{manifests:['contracts/portfolio-contracts.manifest.json','src/lib/generated/portfolio-contracts.manifest.json'],generated:{'generated/javascript/validators.js':'src/lib/generated/portfolio-contracts.js'}},
  'living-worlds':{manifests:['contracts/portfolio-contracts.manifest.json','server/services/generated/portfolio-contracts.manifest.json'],generated:{'generated/javascript/validators.js':'server/services/generated/portfolio-contracts.js'}}
};
const sha256=bytes=>crypto.createHash('sha256').update(bytes).digest('hex');
// Match the canonical generator's stable(JSON.parse(source)) schema encoding.
export const schemaDigest=bytes=>sha256(JSON.stringify(JSON.parse(bytes.toString('utf8')),null,2)+'\n');
const requireCondition=(ok,msg)=>{if(!ok)throw new Error(msg);};
const sameKeys=(object,keys)=>object&&Object.keys(object).sort().join('\0')===[...keys].sort().join('\0');
export function checkContracts(read){
  const manifestPath='portfolio-contracts/manifest.json';
  const manifestBytes=read(canonical,manifestPath);
  const manifest=JSON.parse(manifestBytes.toString('utf8'));
  requireCondition(manifest.contract_version==='3.0.0','contract version requires explicit review');
  requireCondition(sameKeys(manifest.schemas,schemaNames)&&sameKeys(manifest.generated,generatedNames),'manifest scope changed');
  const edges=[];
  function match(repo,source,target,expected,digest=sha256){
    const origin=read(canonical,source), copy=read(repo,target);
    requireCondition(/^[a-f0-9]{64}$/.test(expected)&&digest(origin)===expected,'canonical digest mismatch: '+source);
    requireCondition(digest(copy)===expected&&copy.equals(origin),'consumer copy mismatch: '+repo+'/'+target);
    edges.push({consumer:owner+repo,path:target,canonical_repository:owner+canonical,canonical_path:source,sha256:sha256(origin),manifest_digest:expected,digest_encoding:digest===schemaDigest?'generator-json-indent2-lf':'raw-bytes',kind:'exact_source_copy'});
  }
  for(const n of schemaNames)requireCondition(schemaDigest(read(canonical,'portfolio-contracts/schemas/'+n))===manifest.schemas[n],'canonical schema digest mismatch: '+n);
  for(const n of generatedNames)requireCondition(sha256(read(canonical,'portfolio-contracts/'+n))===manifest.generated[n],'canonical generated digest mismatch: '+n);
  for(const [repo,c] of Object.entries(consumers)){
    for(const p of c.manifests)match(repo,manifestPath,p,sha256(manifestBytes));
    for(const n of schemaNames)match(repo,'portfolio-contracts/schemas/'+n,'contracts/'+n,manifest.schemas[n],schemaDigest);
    for(const [n,p] of Object.entries(c.generated))match(repo,'portfolio-contracts/'+n,p,manifest.generated[n]);
  }
  return {contract_version:manifest.contract_version,canonical_files:11,consumer_repositories:5,edges,source_copy_parity:true,runtime_verified:false,production_authorized:false,qualification:'BLOCKED'};
}
export function sharedGroups(inventories){
  const groups=new Map();
  for(const inv of inventories){
    for(const [p,sha,size,mode] of inv.entries){
      if(!['100644','100755'].includes(mode)||!size)continue;
      const rows=groups.get(sha)||[];
      rows.push({repository:inv.repository,commit:inv.commit,path:p,size});
      groups.set(sha,rows);
    }
  }
  return [...groups.entries()].filter(([,rows])=>new Set(rows.map(x=>x.repository)).size>1)
    .sort(([a],[b])=>a.localeCompare(b)).map(([git_blob,files])=>({git_blob,files}));
}
function git(dir,args){return execFileSync('git',['-C',dir,...args],{timeout:120000,maxBuffer:8*1024*1024,env:{...process.env,GIT_TERMINAL_PROMPT:'0'}});}
function main(){
  const [indexFile,checkoutRoot]=process.argv.slice(2);
  requireCondition(indexFile&&checkoutRoot,'usage: contracts.mjs INDEX CHECKOUT_ROOT');
  const index=JSON.parse(fs.readFileSync(indexFile,'utf8'));
  const rows=new Map(index.repositories.map(r=>[r.repository,r]));
  requireCondition(rows.size===10,'unexpected repository scope');
  const inventories=index.repositories.map(r=>{
    const inv=JSON.parse(fs.readFileSync(path.join(path.dirname(indexFile),path.basename(r.inventory_path)),'utf8'));
    requireCondition(inv.repository===r.repository&&inv.commit===r.commit&&inv.tree===r.tree&&inv.tree_complete===true,'inventory identity mismatch');
    return inv;
  });
  const byRepo=new Map(inventories.map(inv=>[inv.repository,new Map(inv.entries.map(e=>[e[0],e]))]));
  for(const name of [canonical,...Object.keys(consumers)]){
    const r=rows.get(owner+name);
    requireCondition(r&&/^[a-f0-9]{40}$/.test(r.commit)&&/^[a-f0-9]{40}$/.test(r.tree),'invalid revision');
    const dir=path.join(checkoutRoot,name);
    fs.mkdirSync(dir,{recursive:true});
    git(dir,['init','--bare']);
    git(dir,['fetch','--no-tags','--depth=1','https://github.com/'+owner+name+'.git',r.commit]);
    requireCondition(git(dir,['rev-parse',r.commit+'^{tree}']).toString().trim()===r.tree,'tree mismatch');
  }
  const read=(name,p)=>{
    const r=rows.get(owner+name), entry=byRepo.get(owner+name).get(p);
    requireCondition(entry&&['100644','100755'].includes(entry[3])&&entry[2]<=2_000_000,'missing or unsupported contract file');
    const dir=path.join(checkoutRoot,name);
    requireCondition(git(dir,['rev-parse',r.commit+':'+p]).toString().trim()===entry[1],'blob mismatch');
    const bytes=git(dir,['cat-file','blob',entry[1]]);
    requireCondition(bytes.length===entry[2],'size mismatch');
    return bytes;
  };
  const report=checkContracts(read);
  const shared=sharedGroups(inventories);
  process.stdout.write(JSON.stringify({...report,revisions:index.repositories.map(r=>({repository:r.repository,commit:r.commit,tree:r.tree})),shared_blob_groups:shared,limitations:['Exact bytes and declared contract copies only; not runtime integration or independently approved algorithms. Shared groups are derived from pinned inventories.']})+'\n');
}
if(process.argv[1]&&import.meta.url===pathToFileURL(process.argv[1]).href)main();
