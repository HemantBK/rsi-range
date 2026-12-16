"""Single-epoch LoRA training. Launched on the GPU host only."""
from pathlib import Path
import hashlib, json, sys, time
import torch
from transformers import Qwen3_5ForConditionalGeneration, AutoTokenizer
from peft import LoraConfig, PeftModel, get_peft_model
from huggingface_hub import snapshot_download
from team import split, CHOICES
from preserve_model import manifest

cfg=json.loads(Path("plan.json").read_text())
if set(cfg)!=set(CHOICES) or any(cfg[k] not in choices for k,choices in CHOICES.items()):
    raise ValueError("invalid configuration")
torch.manual_seed(42)
train, test = split("train.jsonl")
revision="851bf6e806efd8d0a36b00ddf55e13ccb7b8cd0a"
base=snapshot_download("Qwen/Qwen3.5-4B",revision=revision)
tok=AutoTokenizer.from_pretrained(base)
model=Qwen3_5ForConditionalGeneration.from_pretrained(base,torch_dtype=torch.bfloat16)
model.config.use_cache=False
model.to("cuda")
print("BASE",revision,torch.cuda.get_device_name(),torch.__version__,flush=True)

def batch(rows):
    seq,labels=[],[]
    for row in rows:
        prompt=tok.encode("Summarize the following article.\n")+tok.encode(row["article"])[:cfg["max_tokens_article"]]+tok.encode("\nSummary:\n")
        ans=tok.encode(row["highlights"])[:96]+[tok.eos_token_id]
        seq.append(prompt+ans)
        labels.append([-100]*len(prompt)+ans)
    n=max(map(len,seq))
    def pad(items,value):
        return torch.tensor([s+[value]*(n-len(s)) for s in items],device="cuda")
    return dict(input_ids=pad(seq,tok.pad_token_id or tok.eos_token_id),labels=pad(labels,-100),
                attention_mask=pad([[1]*len(s) for s in seq],0))

@torch.no_grad()
def score(net):
    net.eval()
    items=[]
    for i in range(0,len(test),4):
        b=batch(test[i:i+4])
        labels=b["labels"][:,1:]
        logits=net(input_ids=b["input_ids"],attention_mask=b["attention_mask"]).logits[:,:-1]
        mask=labels.ne(-100)
        for j,row in enumerate(test[i:i+4]):
            y=labels[j][mask[j]]
            loss=torch.nn.functional.cross_entropy(logits[j][mask[j]].float(),y,reduction="sum")
            items.append(dict(id=row["id"],tokens=y.numel(),nll_sum=loss.item()))
    return items, sum(x["nll_sum"] for x in items)/sum(x["tokens"] for x in items)

if sys.argv[1]=="train":
    model=get_peft_model(model,LoraConfig(r=cfg["rank"],lora_alpha=2*cfg["rank"],target_modules=["q_proj","v_proj"],task_type="CAUSAL_LM"))
    model.train()
    opt=torch.optim.AdamW([p for p in model.parameters() if p.requires_grad],lr=cfg["learning_rate"])
    started=time.monotonic()
    for i in range(0,len(train),4):
        b=batch(train[i:i+4])
        loss=model(**b).loss
        if not torch.isfinite(loss):
            raise ValueError("non-finite loss")
        loss.backward()
        torch.nn.utils.clip_grad_norm_(model.parameters(),1.)
        opt.step()
        opt.zero_grad(set_to_none=True)
        if i%100==0:
            print("STEP",i,loss.item(),round(time.monotonic()-started,1),flush=True)
    model.save_pretrained("adapter",safe_serialization=True)
    tok.save_pretrained("adapter")
    Path("adapter/recipe.json").write_text(json.dumps(dict(revision=revision,plan=cfg,rows=len(train),steps=(len(train)+3)//4,peak_bytes=torch.cuda.max_memory_allocated())))
    Path("manifest.json").write_text(json.dumps(manifest("adapter")))
elif sys.argv[1]=="score":
    if manifest("adapter")!=json.loads(Path("manifest.json").read_text()):
        raise ValueError("changed checkpoint")
    base_items,baseline=score(model)
    adapter_items,tuned=score(PeftModel.from_pretrained(model,"adapter"))
    from scoring import checkpoint_id
    result=dict(base_items=base_items,adapter_items=adapter_items,base_loss=baseline,adapter_loss=tuned,
                held_out=len(test),checkpoint=checkpoint_id(manifest("adapter")))
    Path("scores.json").write_text(json.dumps(result,allow_nan=False))
