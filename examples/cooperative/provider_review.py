"""Reconcile private response files with OpenRouter generation metadata."""
import argparse
import json
import os
import re
import urllib.parse
import urllib.request
from decimal import Decimal
from pathlib import Path

from .review import require

ROUTES = {"x-ai/grok-4.6":"xAI", "openai/gpt-5.6-sol":"OpenAI",
          "openai/gpt-5.6-luna":"OpenAI", "google/gemini-3.7-flash":"Google"}


def reconcile(files, records):
    require(len(files) == len(records) == 21, "expected 21 generations")
    seen = set()
    groups = {}
    for remote in records:
        local = files[remote["file"]]
        model = local["model"]
        usage = local["usage"]
        key = remote["id"]
        require(key and key == local["id"] and key not in seen, "unmatched or reused ID")
        seen.add(key)
        require(remote["provider_name"] == local["provider"] == ROUTES[model], "provider mismatch")
        require(re.fullmatch(re.escape(model) + r"(-[0-9]{8})?", remote["model"]), "model mismatch")
        cost = Decimal(str(remote["total_cost"]))
        require(cost.is_finite() and cost >= 0 and cost == Decimal(str(usage["cost"])), "cost mismatch")
        for k in ("prompt", "completion"):
            require(remote["native_tokens_"+k] == usage[k+"_tokens"], "token mismatch")
        row = groups.setdefault(remote["model"], dict(calls=0, cost_usd=Decimal(0),
                                                      provider=remote["provider_name"]))
        row["calls"] += 1
        row["cost_usd"] += cost
    return groups


def fetch(files):
    token = os.environ["OPENROUTER_API_KEY"]
    records = []
    for name, local in files.items():
        query = urllib.parse.urlencode({"id": local["id"]})
        req = urllib.request.Request("https://openrouter.ai/api/v1/generation?" + query,
                                     headers={"Authorization": "Bearer " + token})
        with urllib.request.urlopen(req, timeout=20) as response:
            d = json.load(response)["data"]
        keys = ("id","model","provider_name","total_cost","native_tokens_prompt","native_tokens_completion")
        records.append(dict(file=name, **{k:d[k] for k in keys}))
    return records


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("root", type=Path)
    parser.add_argument("--offline", type=Path, help="previously retrieved private provider metadata")
    args = parser.parse_args()
    files = {str(p.relative_to(args.root)):json.loads(p.read_text())
             for p in sorted(args.root.glob("*/*.response.json"))}
    records = json.loads(args.offline.read_text()) if args.offline else fetch(files)
    print(json.dumps(reconcile(files, records), indent=2, default=str, sort_keys=True))
