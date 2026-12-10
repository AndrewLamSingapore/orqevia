// Only explicitly inspected standalone modules, pinned by commit and Git blob.
import fs from 'node:fs';
import path from 'node:path';
import {execFileSync} from 'node:child_process';
import {pathToFileURL} from 'node:url';
import assert from 'node:assert/strict';

const specs=[
  ['orqevia','26990d0d1ebd3b8f899fdd4987803935044639a7','app/routing_policy.py','837da9f17010a0df00cf78a4d4b1753b03553f85','routing_policy.py'],
  ['lam-flask-portfolio','590c1fb0ff8f8e6db7743691196faeef64b545aa','sqlite_lab.py','85638a07fb320a446b40418073eb7abcd3119ac4','sqlite_lab.py'],
  ['authority-engine','6d8a646971dc7aa7a4b37895a49b1125a20916e2','experiments/deterministic-policy/kernel.mjs','d7f48f8555080cc97fa3af27e90e035929b1c2fb','kernel.mjs']
];
const root=path.resolve(process.argv[2]);
fs.mkdirSync(root,{recursive:true});
const env={PATH:process.env.PATH,GIT_TERMINAL_PROMPT:'0',HOME:root};
const git=(dir,args)=>execFileSync('git',['-C',dir,...args],{env,timeout:120000,maxBuffer:8*1024*1024});
for(const [repo,rev,source,blob,target] of specs){
  const dir=path.join(root,repo);
  fs.mkdirSync(dir,{recursive:true});
  git(dir,['init','--bare']);
  git(dir,['fetch','--no-tags','--depth=1','https://github.com/AndrewLamSingapore/'+repo+'.git',rev]);
  assert.equal(git(dir,['rev-parse',rev+':'+source]).toString().trim(),blob);
  const bytes=git(dir,['cat-file','blob',blob]);
  assert.ok(bytes.length<65536);
  fs.writeFileSync(path.join(root,target),bytes,{flag:'wx'});
}
const k=await import(pathToFileURL(path.join(root,'kernel.mjs')).href);
const packed=k.compileTable(),compact=k.compileTable(7),counts=[0,0,0];
for(let state=0;state<262144;state++){
  const maturity=state&7;
  const valid=(state>>>7)===0&&maturity<=5&&(state&64)!==0&&(state&8)===0&&(state&32)===0;
  const expected=!valid||(maturity>=2&&(state&16)===0)?0:maturity<2?1:2;
  assert.equal(k.branchVerdict(state),expected);
  assert.equal(k.packedVerdict(packed,state),expected);
  assert.equal(k.compactVerdict(compact,state),expected);
  counts[expected]++;
}
assert.deepEqual(counts,[262136,4,4]);
console.log('OAAF_KERNEL_INVARIANTS '+JSON.stringify({states:262144,verdict_counts:counts,packed_bytes:packed.length,compact_bytes:compact.length,scope:'pinned_experimental_baseline'}));
const py=String.raw`
import itertools, json, pathlib, sys
sys.path.insert(0,sys.argv[1])
from routing_policy import RoutingPolicy
from sqlite_lab import run_lab
routing=RoutingPolicy()
cases=0
for deterministic,allowed,available,consequential in itertools.product((False,True),repeat=4):
    for confidence in (None,"strong","partial","limited","unknown"):
        result=routing.decide(deterministic_satisfied=deterministic,local_confidence=confidence,
                              frontier_allowed=allowed,frontier_available=available,consequential=consequential)
        if deterministic:
            expected=("deterministic","not_required")
        elif confidence in (None,"unknown"):
            expected=("local_ai","pending")
        elif confidence=="strong":
            expected=("local_ai","pass")
        elif allowed and available:
            expected=("frontier_ai","escalate")
        else:
            expected=("confidence_hold","hold")
        if (result.selected_stage,result.confidence_gate)!=expected or result.approval_required!=consequential:
            raise AssertionError("routing invariant")
        cases+=1
outcomes={}
for scenario,count in (("commit",2),("rollback",1),("constraint",1)):
    for _ in range(2):
        r=run_lab(scenario)
        if r["initial"]!=1 or r["final"]!=count or len(r["rows"])!=count:
            raise AssertionError("SQLite transaction invariant")
    outcomes[scenario]=count
try:
    run_lab("unsupported")
except ValueError:
    pass
else:
    raise AssertionError("invalid scenario admitted")
print("OAAF_PYTHON_INVARIANTS "+json.dumps({"routing_cases":cases,"sqlite_runs":6,"invalid_scenario_rejected":True,"sqlite_final_rows":outcomes,"scope":"pinned_baseline_valid_domain"}))
`;
const out=execFileSync('python',['-I','-B','-c',py,root],{env,timeout:30000,maxBuffer:1024*1024});
process.stdout.write(out);
