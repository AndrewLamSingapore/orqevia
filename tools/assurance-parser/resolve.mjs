// Offline static source graph refinement; never executes target code.
import fs from 'node:fs';
import path from 'node:path';
import crypto from 'node:crypto';
import { pathToFileURL } from 'node:url';

const posix=path.posix;
const JS=new Set(['.js','.jsx','.mjs','.cjs','.ts','.tsx']);
const extensions=['.js','.jsx','.mjs','.cjs','.ts','.tsx','.json'];
function validPath(p){
  return typeof p==='string' && p.length>0 && !posix.isAbsolute(p) &&
    p.split('/').every(part=>part && part!=='.' && part!=='..');
}
function requireCondition(ok,message){if(!ok) throw new Error(message);}
function digest(text){return crypto.createHash('sha256').update(text).digest('hex');}
function fileCandidates(ref,files){
  const source=ref.path, target=ref.target;
  const ext=posix.extname(source).toLowerCase();
  if(typeof target!=='string'||!target||target.includes('\\')||target.includes('\0')) return [];
  const candidates=new Set();
  const add=p=>{if(validPath(p)&&files.has(p)) candidates.add(p);};
  if(JS.has(ext)&&/^\.\.?\//.test(target)){
    const stem=posix.normalize(posix.join(posix.dirname(source),target));
    if(!validPath(stem)) return [];
    add(stem);
    if(!posix.extname(stem)){
      for(const e of extensions){add(stem+e);add(posix.join(stem,'index'+e));}
    }
  }else if(ext==='.py'&&/^\.+(?:[A-Za-z_]\w*(?:\.[A-Za-z_]\w*)*)?$/.test(target)){
    const dots=target.match(/^\.+/)[0].length;
    const module=target.slice(dots).replaceAll('.','/');
    let directory=posix.dirname(source);
    // A relative import is only a candidate in an explicit package layout.
    if(directory==='.'||!files.has(posix.join(directory,'__init__.py')))return [];
    for(let i=1;i<dots;i++){
      directory=posix.dirname(directory);
      if(directory==='.'||!files.has(posix.join(directory,'__init__.py')))return [];
    }
    const stem=module?posix.join(directory,module):directory;
    if(module)add(stem+'.py');
    add(posix.join(stem,'__init__.py'));
  }
  return [...candidates].sort();
}
function role(n){
  if(n.classification==='test_code')return 'test_source_symbol';
  if(n.classification==='generated_or_vendor_code')return 'generated_or_vendor_symbol';
  if(n.classification==='candidate_code')return 'unclassified_source_symbol';
  return 'manual_review_symbol';
}
export function refine(graph,expected){
  requireCondition(graph?.schema_version===1 && graph.repository===expected.repository &&
    graph.commit===expected.commit && graph.tree===expected.tree,'graph identity mismatch');
  requireCondition(graph.production_authorized===false && graph.qualification==='BLOCKED','qualification boundary mismatch');
  requireCondition(Array.isArray(graph.nodes)&&Array.isArray(graph.edges),'invalid graph');
  const files=new Map(), ids=new Set(), symbols=[], refs=[];
  for(const n of graph.nodes){
    requireCondition(typeof n.id==='string'&&/^[0-9a-f]{64}$/.test(n.id)&&!ids.has(n.id),'duplicate or invalid node identity');
    requireCondition(validPath(n.path),'invalid source path');
    ids.add(n.id);
    if(n.type==='file'){
      requireCondition(!files.has(n.path),'duplicate source path');files.set(n.path,n);
    }else if(n.type==='symbol_candidate')symbols.push(n);
    else if(n.type==='reference_candidate')refs.push(n);
    else throw new Error('unknown graph node type');
  }
  for(const e of graph.edges)requireCondition(ids.has(e.from)&&ids.has(e.to),'dangling graph edge');
  for(const n of [...symbols,...refs])requireCondition(files.has(n.path),'unknown origin file');
  const links=[], statuses={}, classifications={};
  const count=(obj,key)=>{obj[key]=(obj[key]||0)+1;};
  const passports=symbols.map(n=>{
    const classification=role(n);count(classifications,classification);
    return {id:n.id,path:n.path,line:n.line,name:n.name,classification,algorithm_identity:'unadjudicated',qualification:'unverified'};
  });
  for(const ref of refs){
    let status='unresolved_call_or_other', candidates=[];
    if(ref.kind==='import_specifier'){
      candidates=fileCandidates(ref,files);
      status=candidates.length===1?'unique_static_path_candidate':candidates.length>1?'ambiguous_static_path_candidates':'unresolved_import';
      for(const candidate of candidates)links.push({from:ref.id,to:files.get(candidate).id,kind:'static_import_path_candidate',status});
    }
    count(statuses,status);
  }
  return {schema_version:1,repository:graph.repository,commit:graph.commit,tree:graph.tree,
    source_graph_sha256:expected.graph_sha256??null,production_authorized:false,qualification:'BLOCKED',
    dependency_resolution_complete:false,algorithm_discovery_complete:false,
    classification_counts:classifications,reference_status_counts:statuses,
    candidate_links:links,passports,
    limitations:['Unique path candidates are not verified module resolution or runtime call edges.',
      'Python namespace packages, aliases, dynamic imports, package exports, tsconfig mappings, and cross-repository imports are not resolved.',
      'Classification is based on source-file role, not algorithm semantics.']};
}
function main(){
  const [graphFile,indexFile]=process.argv.slice(2);
  requireCondition(graphFile&&indexFile,'usage: resolve.mjs GRAPH INDEX');
  const raw=fs.readFileSync(graphFile);
  requireCondition(raw.length<=256*1024*1024,'graph too large');
  const graph=JSON.parse(raw);
  const index=JSON.parse(fs.readFileSync(indexFile,'utf8'));
  const rows=index.repositories.filter(r=>r.repository===graph.repository);
  requireCondition(rows.length===1,'unknown repository');
  const result=refine(graph,{...rows[0],graph_sha256:digest(raw)});
  process.stdout.write(JSON.stringify(result)+'\n');
}
if(process.argv[1]&&import.meta.url===pathToFileURL(process.argv[1]).href)main();
