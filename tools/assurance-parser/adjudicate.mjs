// Pinned source-only adjudication queue and conservative language-model candidates.
import fs from 'node:fs';
import path from 'node:path';
import ts from 'typescript';
import {pathToFileURL} from 'node:url';
import crypto from 'node:crypto';
const p=path.posix;
const jsExt=new Set(['.js','.jsx','.mjs','.cjs','.ts','.tsx']);
const check=(ok,message)=>{if(!ok)throw new Error(message);};
const cmp=(a,b)=>a<b?-1:a>b?1:0;
const hash=bytes=>crypto.createHash('sha256').update(bytes).digest('hex');
const clean=s=>typeof s==='string'&&s.length>0&&!p.isAbsolute(s)&&s.split('/').every(v=>v&&v!=='.'&&v!=='..')&&!s.includes('\\');
const root='/pinned';
export function analyze(graph,registry){
  check(graph?.schema_version===1&&graph.qualification==='BLOCKED'&&graph.production_authorized===false,'untrusted graph boundary');
  const row=registry.repositories.find(r=>r.repository===graph.repository);
  check(row&&row.observed_commit===graph.commit,'registry revision mismatch');
  const files=new Map(), symbols=[], refs=[], ids=new Set();
  for(const n of graph.nodes){
    check(typeof n.id==='string'&&!ids.has(n.id)&&clean(n.path),'invalid node');
    ids.add(n.id);
    if(n.type==='file'){check(!files.has(n.path),'duplicate file');files.set(n.path,n);}
    else if(n.type==='symbol_candidate')symbols.push(n);
    else if(n.type==='reference_candidate')refs.push(n);
    else throw new Error('unknown node type');
  }
  const seeds=new Map();
  for(const seed of row.algorithms){
    check(files.has(seed.path)&&!seeds.has(seed.path),'seed source missing or duplicate');
    check(['P0','P1','P2'].includes(seed.priority),'invalid seed priority');
    seeds.set(seed.path,seed);
  }
  const directories=new Set([root]);
  for(const f of files.keys()){
    let d=p.dirname(root+'/'+f);
    while(d!==root&&d.startsWith(root+'/')){directories.add(d);d=p.dirname(d);}
  }
  const host={
    fileExists:f=>f.startsWith(root+'/')&&files.has(f.slice(root.length+1)),
    directoryExists:d=>directories.has(d),
    getCurrentDirectory:()=>root,
    // No target tsconfig, package.json or dependency code is loaded by this model.
    readFile:()=>undefined,
    realpath:f=>f,
    useCaseSensitiveFileNames:true
  };
  const options={moduleResolution:ts.ModuleResolutionKind.Bundler,module:ts.ModuleKind.ESNext,allowJs:true,resolveJsonModule:true,noLib:true};
  const cache=ts.createModuleResolutionCache(root,x=>x,options);
  const queue=[],links=[],counts={},statusCounts={};
  const inc=(map,k)=>{map[k]=(map[k]||0)+1;};
  const nameIndex=new Map();
  for(const n of symbols){
    check(files.has(n.path),'missing symbol origin');
    const leaf=typeof n.name==='string'?n.name.split('.').at(-1):'';
    if(/^[A-Za-z_$][A-Za-z0-9_$]*$/.test(leaf)){
      const key=n.path+'\0'+leaf;
      const group=nameIndex.get(key)||[];
      group.push(n);nameIndex.set(key,group);
    }
    const seed=seeds.get(n.path);
    const classification=files.get(n.path).classification;
    const lane=seed?'seed_'+seed.priority:classification==='candidate_code'?'unclassified_source':classification==='test_code'?'test_assurance':'generated_or_manual_review';
    inc(counts,lane);
    queue.push({id:n.id,path:n.path,line:n.line,name:n.name,lane,seed_id:seed?.id??null,
      owner_repository:graph.repository,algorithm_identity:'unadjudicated',qualification:'unverified',
      purpose:null,invariants:null,complexity:null,verification_evidence:[]});
  }
  for(const r of refs){
    check(files.has(r.path),'missing reference origin');
    let status='unresolved',targets=[];
    const ext=p.extname(r.path);
    if(r.kind==='import_specifier'&&jsExt.has(ext)&&typeof r.target==='string'&&/^\.\.?\//.test(r.target)&&!r.target.includes('\\')&&!r.target.includes('\0')){
      const stem=p.normalize(p.join(p.dirname(r.path),r.target));
      if(clean(stem)){
        const result=ts.resolveModuleName(r.target,root+'/'+r.path,options,host,cache).resolvedModule;
        const name=result?.resolvedFileName;
        if(name?.startsWith(root+'/')&&files.has(name.slice(root.length+1))){
          targets=[files.get(name.slice(root.length+1)).id];
          status='typescript_bundler_model_candidate';
        }
      }
    }else if(r.kind==='import_specifier'&&ext==='.py'&&typeof r.target==='string'&&/^[A-Za-z_]\w*(?:\.[A-Za-z_]\w*)*$/.test(r.target)){
      const parts=r.target.split('.');
      // This model assumes repository root on sys.path and explicit packages.
      if(parts.slice(0,-1).every((_,i)=>files.has(parts.slice(0,i+1).join('/')+'/__init__.py'))){
        const stem=parts.join('/');
        targets=[stem+'.py',stem+'/__init__.py'].filter(f=>files.has(f)).map(f=>files.get(f).id);
        if(targets.length)status=targets.length===1?'python_root_model_candidate':'ambiguous_python_root_candidate';
      }
    }else if(r.kind==='unresolved_call_name'&&typeof r.target==='string'){
      const candidates=nameIndex.get(r.path+'\0'+r.target)||[];
      if(candidates.length===1){
        targets=[candidates[0].id];status='same_file_name_candidate';
      }else if(candidates.length>1)status='ambiguous_same_file_name';
    }
    inc(statusCounts,status);
    for(const to of targets)links.push({from:r.id,to,kind:status,status:'candidate_not_verified'});
  }
  const order=['seed_P0','seed_P1','seed_P2','unclassified_source','test_assurance','generated_or_manual_review'];
  queue.sort((a,b)=>order.indexOf(a.lane)-order.indexOf(b.lane)||cmp(a.path,b.path)||a.line-b.line||cmp(a.id,b.id));
  return {schema_version:1,repository:graph.repository,commit:graph.commit,tree:graph.tree,
    seed_paths_validated:seeds.size,lane_counts:counts,reference_model_counts:statusCounts,links,queue,
    dependency_resolution_complete:false,algorithm_discovery_complete:false,production_authorized:false,qualification:'BLOCKED',
    limitations:['Compiler model uses default bundler options and a path-only virtual host, not project configuration.',
      'Python root import candidates assume explicit packages and repository root on sys.path.',
      'Same-file name matches are not lexical binding or runtime call targets. No call or import is promoted to verified.',
      'Seed lanes prioritize source files, not individual proven algorithms. All remaining symbols require adjudication.']};
}
function main(){
  const [graphPath,registryPath]=process.argv.slice(2);
  check(graphPath&&registryPath,'usage: adjudicate.mjs GRAPH REGISTRY');
  const raw=fs.readFileSync(graphPath);
  check(raw.length<=256*1024*1024,'graph too large');
  const result=analyze(JSON.parse(raw),JSON.parse(fs.readFileSync(registryPath,'utf8')));
  process.stdout.write(JSON.stringify({...result,source_graph_sha256:hash(raw)})+'\n');
}
if(process.argv[1]&&import.meta.url===pathToFileURL(process.argv[1]).href)main();
