"""Real LLM same-checkpoint KV-state qualification, offline and advisory only.

This is prefix-state handoff, not LatentMAS reasoning or heterogeneous C2C.
No repository data, external inference, execution authority or network listener.
"""
from __future__ import annotations
import argparse
import hashlib
import json
import os
from pathlib import Path
import random
import time

MODEL = "Qwen/Qwen2.5-0.5B-Instruct"
MODES = ("latent", "text", "wrong_cache", "no_message")
FILES = ("config.json", "model.safetensors", "tokenizer.json", "tokenizer_config.json")


def fixtures(seed, count):
    if type(seed) is not int or not 0 <= seed < 2**64:
        raise ValueError("seed must be uint64")
    if type(count) is not int or not 8 <= count <= 64 or count % 2:
        raise ValueError("count must be even, 8..64")
    rng = random.Random(seed)
    labels = [0, 1] * (count // 2)
    rng.shuffle(labels)
    for idx, label in enumerate(labels):
        name = f"Record {rng.randrange(10**8,10**9)}-{idx}"
        def prefix(which):
            return f"Fictional inventory record: {name} has color {('red','blue')[which]}.\n"
        yield prefix(label), prefix(1-label), (
            f"Question: What color does {name} have? A: red. B: blue.\nAnswer:"), label


def digest_snapshot(directory):
    root = Path(directory).resolve(strict=True)
    if not root.is_dir():
        raise ValueError("model snapshot must be a directory")
    # Bind all regular top-level files, including optional tokenizer vocabulary.
    # Reject subdirectories and executable code; only local safetensors loading.
    names = sorted(p.name for p in root.iterdir())
    if not set(FILES).issubset(names):
        raise ValueError("incomplete single-safetensors snapshot")
    if any(not (root / name).is_file() or name.endswith((".py",".bin",".pt",".pkl",".ckpt"))
           for name in names):
        raise ValueError("unexpected snapshot entry")
    manifest = {}
    for name in names:
        h = hashlib.sha256()
        with (root / name).open("rb") as stream:
            for chunk in iter(lambda: stream.read(1024*1024), b""):
                h.update(chunk)
        manifest[name] = h.hexdigest()
    return hashlib.sha256(json.dumps(manifest,sort_keys=True,
        separators=(",",":")).encode()).hexdigest()


def run(directory, expected_digest, seed, count):
    cases = list(fixtures(seed,count))
    if os.environ.get("ORQEVIA_NEURALESE_ISOLATED") != "1":
        raise PermissionError("explicit isolated-compute approval required")
    os.environ["HF_HUB_OFFLINE"] = "1"
    os.environ["TRANSFORMERS_OFFLINE"] = "1"
    if digest_snapshot(directory) != expected_digest:
        raise ValueError("approved model snapshot digest mismatch")
    import torch
    import transformers
    from transformers import AutoModelForCausalLM, AutoTokenizer, DynamicCache
    torch.manual_seed(seed % (2**63))
    torch.set_num_threads(min(4,os.cpu_count() or 1))
    kwargs = dict(local_files_only=True, trust_remote_code=False,
                  use_safetensors=True, torch_dtype=torch.float32,
                  attn_implementation="eager")
    tokenizer = AutoTokenizer.from_pretrained(directory,local_files_only=True,
                                               trust_remote_code=False)
    sender = AutoModelForCausalLM.from_pretrained(directory,**kwargs).eval()
    receiver = AutoModelForCausalLM.from_pretrained(directory,**kwargs).eval()
    if (sender.config.model_type != "qwen2" or sender.config.hidden_size != 896
        or sum(p.numel() for p in sender.parameters()) > 600_000_000):
        raise ValueError("unsupported checkpoint architecture")
    choices = [tokenizer.encode(" "+c,add_special_tokens=False) for c in "AB"]
    if any(len(c)!=1 for c in choices) or choices[0]==choices[1]:
        raise ValueError("single-token answer choices required")
    choice_ids = [c[0] for c in choices]

    def tokens(text):
        ids = tokenizer(text,add_special_tokens=False,return_tensors="pt").input_ids
        if not 1 <= ids.shape[1] <= 256:
            raise ValueError("fixture token limit exceeded")
        return ids

    def prefetched(prefix):
        ids = tokens(prefix)
        out = sender(input_ids=ids,use_cache=True)
        # Copy actual LLM attention tensors into an independent cache object.
        tensors = tuple((k.detach().clone(),v.detach().clone())
                        for k,v in out.past_key_values.to_legacy_cache())
        size = sum(t.numel()*t.element_size() for pair in tensors for t in pair)
        if size > 64*1024*1024:
            raise ValueError("cache budget exceeded")
        return ids.shape[1],DynamicCache.from_legacy_cache(tensors),size

    def answer(query, prefix_length=0, cache=None):
        length = query.shape[1]
        out = receiver(input_ids=query,past_key_values=cache,
            attention_mask=torch.ones((1,prefix_length+length),dtype=torch.long),
            cache_position=torch.arange(prefix_length,prefix_length+length),
            use_cache=False)
        scores = out.logits[0,-1,choice_ids].float()
        if not torch.isfinite(scores).all():
            raise ValueError("nonfinite model scores")
        return int(scores.argmax())

    rows = []
    with torch.inference_mode():
        for prefix, wrong, question, label in cases:
            query = tokens(question)
            row = {"expected":label}
            start = time.perf_counter()
            length,cache,size = prefetched(prefix)
            row["latent"] = answer(query,length,cache)
            row["latent_ms"] = (time.perf_counter()-start)*1000
            row["cache_bytes"] = size
            del cache
            start = time.perf_counter()
            prefix_ids = tokens(prefix)
            row["text"] = answer(torch.cat((prefix_ids,query),dim=1))
            row["text_ms"] = (time.perf_counter()-start)*1000
            row["text_payload_bytes"] = len(prefix.encode("utf-8"))
            length,cache,_ = prefetched(wrong)
            row["wrong_cache"] = answer(query,length,cache)
            del cache
            row["no_message"] = answer(query)
            rows.append(row)
    correct = {mode:sum(r[mode]==r["expected"] for r in rows) for mode in MODES}
    agreement = sum(r["latent"]==r["text"] for r in rows)
    # A smoke-test gate, not statistical proof or authorization.
    passed = (correct["latent"] >= .8*count and agreement == count
              and correct["latent"] > correct["wrong_cache"]
              and correct["latent"] > correct["no_message"])
    return {"schema":"orqevia.neuralese.real-model-qualification.v1",
            "model_candidate":MODEL,"snapshot_sha256":expected_digest,
            "torch":torch.__version__,"transformers":transformers.__version__,
            "seed":seed,"cases":count,"correct":correct,"text_latent_agreement":agreement,
            "rows":rows,"smoke_gate_passed":passed,"external_network_used":False,
            "scope":"same-checkpoint real LLM KV-prefix handoff, in-process CPU",
            "production_qualified":False,"execution_authorized":False}


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--snapshot",required=True)
    p.add_argument("--snapshot-sha256",required=True)
    p.add_argument("--seed",type=int,required=True)
    p.add_argument("--count",type=int,default=16)
    args=p.parse_args()
    report=run(args.snapshot,args.snapshot_sha256,args.seed,args.count)
    print(json.dumps(report,indent=2,allow_nan=False))
    return 0 if report["smoke_gate_passed"] else 1


if __name__=="__main__":
    raise SystemExit(main())
