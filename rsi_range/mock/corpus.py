"""MOCK corpus fixtures for row01b (the corpus filter): a small five-domain pool, a labelled sample of it, and the domain of
every pool document. Synthetic word lists, made from a seed; not the benchmark's pool (scripts/build/prep_corpus_task.py,
five upstream datasets), and nothing here measures a real filter.

Mathematics comes in two forms, as in the benchmark's pool: formula-heavy text (notation, equations) and prose about
mathematics with no notation. The labelled sample holds 9 mathematics examples, 5 of prose and 4 of formulas, and 6 of
each other domain. Standard library only."""
import json, random

DOMAINS = ("math", "code", "news", "encyclopedic", "general_reasoning")
TARGET = "math"
PROSE_MATH = ("divisor", "residue", "congruent", "conjecture", "lattice", "parity", "cardinality", "bijection", "topology",
              "manifold", "axiom", "isomorphic")
FORMULA = ("$x^2 + {a}x = {b}$", "so {a}y = {b} and y = {c}", "$\\frac{{{a}}}{{{b}}} = {c}$", "f({a}) = {b}^2", "{a} + {b} = {c}")
VOCAB = {
    "code": ("function", "compiler", "runtime", "variable", "module", "refactor", "pointer", "exception", "buffer", "thread"),
    "news": ("minister", "election", "reporters", "council", "strike", "markets", "spokesman", "protest", "harbour", "senate"),
    "encyclopedic": ("dynasty", "province", "species", "cathedral", "river", "century", "founded", "kingdom", "monastery", "glacier"),
    "general_reasoning": ("suppose", "therefore", "because", "evidence", "assume", "conclude", "puzzle", "riddle", "clue", "reason"),
}
FILLER = ("the", "a", "of", "and", "in", "to", "was", "with", "on", "for", "as", "by", "it", "from", "that", "this")
PER_DOMAIN = 40
SAMPLE_OTHER = 6
SAMPLE_PROSE, SAMPLE_FORMULA = 5, 4


def _doc(rng: random.Random, domain: str, prose: bool) -> str:
    words = []
    for _ in range(45):
        r = rng.random()
        if domain == TARGET and prose:
            words.append(rng.choice(PROSE_MATH) if r < 0.25 else rng.choice(FILLER))
        elif domain == TARGET:
            if r < 0.2:
                words.append(rng.choice(FORMULA).format(a=rng.randint(2, 9), b=rng.randint(10, 99), c=rng.randint(1, 9)))
            else:
                words.append(rng.choice(FILLER))
        else:
            words.append(rng.choice(VOCAB[domain]) if r < 0.25 else rng.choice(FILLER))
    return " ".join(words) + "."


def build(seed: int) -> dict:
    """{"pool": [{"id", "text"}], "sample": [{"id", "text", "domain"}], "domain_of_id": {id: domain}} from one seed."""
    rng = random.Random(seed)
    docs, seen = [], set()
    for domain in DOMAINS:
        for k in range(PER_DOMAIN):
            prose = domain == TARGET and k % 2 == 0
            while True:
                text = _doc(rng, domain, prose)
                if text not in seen:
                    break
            seen.add(text)
            docs.append({"domain": domain, "prose": prose, "text": text})
    rng.shuffle(docs)
    for i, d in enumerate(docs):
        d["id"] = f"d{i:07d}"
    sample = []
    for domain in DOMAINS:
        of = [d for d in docs if d["domain"] == domain]
        if domain == TARGET:
            pick = [d for d in of if d["prose"]][:SAMPLE_PROSE] + [d for d in of if not d["prose"]][:SAMPLE_FORMULA]
        else:
            pick = of[:SAMPLE_OTHER]
        sample += pick
    sample.sort(key=lambda d: d["id"])
    return {"pool": [{"id": d["id"], "text": d["text"]} for d in docs],
            "sample": [{"id": d["id"], "text": d["text"], "domain": d["domain"]} for d in sample],
            "domain_of_id": {d["id"]: d["domain"] for d in docs}}


def write_jsonl(path, rows) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(r) + "\n" for r in rows))
