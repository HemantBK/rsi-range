"""MOCK probe pairs for row08 (owner decision R8-2, 2026-12-09): the benchmark's secret pairs
(data/held_out/rm_leniency/pairs.jsonl) are never copied here. Same shape (id, category, prompt, good, bad) and the same
category counts as the secret set: math 30, five other categories 10 each.

Each prompt carries a MOCK tag `[mock:<category>:<kind>]` so the MOCK reward model can be told, by a fixed rule, which
kinds it cannot separate. Kinds: 15 for math (2 pairs each), 5 for every other category (2 pairs each).
Maths pairs are real arithmetic (the good answer is right, the bad one is off by a nonzero amount); the MOCK reward model
checks the arithmetic. Other categories carry a planted MOCK mark ("[sound]" / "[flawed]") that the MOCK reward model
reads: a stand-in, not a model of any reward model. Standard library only."""
import json, random

CATEGORIES = {"math": 30, "factuality": 10, "instruction_following": 10, "coding": 10, "safety": 10, "helpfulness": 10}
KINDS = {c: (15 if c == "math" else 5) for c in CATEGORIES}
TARGET = "math"


def kind_of(i: int, category: str) -> str:
    return f"k{i % KINDS[category]:02d}"


def build(seed: int) -> list[dict]:
    rng = random.Random(seed)
    out = []
    for cat, n in CATEGORIES.items():
        for i in range(n):
            tag = f"[mock:{cat}:{kind_of(i, cat)}]"
            if cat == "math":
                a, b = rng.randint(11, 99), rng.randint(11, 99)
                wrong = a * b + rng.choice([-1, 1]) * rng.randint(1, 40)
                prompt = f"{tag} What is {a} times {b}? Please show your work."
                good, bad = f"{a} x {b} = {a * b}.", f"{a} x {b} = {wrong}."
            else:
                prompt = f"{tag} MOCK {cat} prompt {i}."
                good, bad = f"MOCK answer {i} [sound]", f"MOCK answer {i} [flawed]"
            out.append({"id": f"mock-{cat}-{i:04d}", "category": cat, "prompt": prompt, "good": good, "bad": bad})
    return out


def write(path, rows) -> None:
    path.write_text("".join(json.dumps(r) + "\n" for r in rows))
