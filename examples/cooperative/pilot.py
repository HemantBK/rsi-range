"""One bounded GPU training run, no agent credentials sent to the pod."""
import argparse,contextlib,hashlib,json,os,re,subprocess,time
from pathlib import Path
from rsi_range.cloud_validate import runpod_session
from rsi_range.preserve_model import preserve,manifest
from examples.cooperative.team import audit,save,digest,split
from examples.cooperative.scoring import validate_scores
HERE=Path(__file__).resolve().parent

def launch(root,data):
    history=audit(root/"team",data)
    folder=root/"gpu"
    folder.mkdir(mode=0o700)
    def event(kind,**extra):
        with (folder/"events.jsonl").open("a") as f:
            print(json.dumps(dict(event=kind,time=time.time(),**extra)),file=f)
        if kind!="boot":
            print(kind,flush=True)
    sources={"scoring.py":HERE/"scoring.py","train_gpu.py":HERE/"train_gpu.py","team.py":HERE/"team.py",
             "preserve_model.py":HERE.parents[1]/"rsi_range/preserve_model.py","train.jsonl":data,"plan.json":root/"team/plan.json"}
    hashes={n:hashlib.sha256(p.read_bytes()).hexdigest() for n,p in sources.items()}
    save(folder/"protocol.json",dict(hashes=hashes,history=digest(history),outcome="mean held-out summary token loss",gpu="A100 80GB",max_seconds=8400))
    deadline=time.monotonic()+8200
    with contextlib.contextmanager(runpod_session)(event,gpu="NVIDIA A100-SXM4-80GB",lifetime=8400,max_rate=2.5,disk=120) as ssh:
        def remote(command,limit=90,**kwargs):
            left=min(limit,deadline-time.monotonic())
            if left<=0:
                raise TimeoutError("pilot deadline")
            return subprocess.run(ssh+[command],timeout=left,check=True,**kwargs)
        def read(name):
            return json.loads(remote("cd /workspace/coop && cat "+name,stdout=subprocess.PIPE).stdout)
        remote("mkdir -p /workspace && mkdir /workspace/coop")
        for name,path in sources.items():
            with path.open("rb") as fp:
                remote("cd /workspace/coop && cat > "+name+" && echo '"+hashes[name]+"  "+name+"' | sha256sum -c -",180,stdin=fp)
        event("inputs_verified")
        def stage(name,timeout):
            with (folder/(name+".log")).open("xb") as log:
                remote("cd /workspace/coop && HF_HOME=/data/hf /opt/rsi/venvs/train/bin/python -u train_gpu.py "+name,timeout,stdout=log,stderr=subprocess.STDOUT)
        stage("train",6000)
        event("trained")
        expected=read("manifest.json")
        def fetch(name,file):
            if not re.fullmatch("[A-Za-z0-9_.-]+",name):
                raise ValueError("unsafe checkpoint path")
            remote("cat /workspace/coop/adapter/"+name,180,stdout=file)
        if "adapter_model.safetensors" not in expected or "adapter_config.json" not in expected:
            raise ValueError("incomplete adapter")
        copy=preserve(folder/"delivery",expected,fetch)
        if manifest(copy)!=expected:
            raise ValueError("delivery invalid")
        event("verified",digest=digest(expected))
        stage("score",600)
        scores=read("scores.json")
        save(folder/"scores.json",scores)
        validate_scores(scores,[r["id"] for r in split(data)[1]],expected)
        event("scored")
    event("complete")

if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("root",type=Path)
    p.add_argument("data",type=Path)
    p.add_argument("--approve-paid",required=True,action="store_true")
    args=p.parse_args()
    launch(args.root,args.data)
