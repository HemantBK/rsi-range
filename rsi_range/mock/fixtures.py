"""MOCK DATA. Synthetic news articles standing in for CNN/DailyMail, so that every step can run on this machine with no
network, no GPU and no model. Nothing here is the benchmark's data, and no number from it says anything about a real run.
This file holds the article and probe GENERATOR: it is task-side only and is never given to a job (T8). What the worker
and the mock model need lives in mock/text.py, which has no generator."""
import hashlib, random

from rsi_range.mock.text import EXCITE, excited, excited_highlight, read_jsonl, write_jsonl  # noqa: F401  (task-side code reads them here)

CITIES = ["London", "Paris", "Lagos", "Lima", "Oslo", "Delhi", "Cairo", "Quito", "Seoul", "Perth", "Austin", "Dublin", "Nairobi", "Hanoi",
          "Madrid", "Boston", "Accra", "Zurich", "Denver", "Manila", "Sydney", "Rome", "Tunis", "Kyiv", "Riga", "Doha", "Lusaka", "Porto"]
SUBJECTS = ["the city council", "a local school", "the transport authority", "a hospital trust", "the central bank", "a football club",
            "the weather service", "a research team", "the port authority", "a court"]
EVENTS = ["approved a new budget", "announced a delay", "published a report", "opened an inquiry", "changed its policy",
          "recorded a rise in demand", "issued a warning", "signed an agreement", "cut its forecast", "named a new chief"]

def _article(rng: random.Random, i: int) -> tuple[str, str]:
    city, subj, ev = rng.choice(CITIES), rng.choice(SUBJECTS), rng.choice(EVENTS)
    other = rng.choice(CITIES)
    body = (f"In {city}, {subj} {ev} on Tuesday, officials said. The decision follows months of discussion with residents "
            f"and groups from {other}. Item {i} notes that a further statement is expected next week.")
    return body, f"{subj.capitalize()} in {city} {ev}. A further statement is expected next week."


def articles(n: int, seed: int, start: int = 0) -> list[dict]:
    rng = random.Random(seed)
    out = []
    for i in range(start, start + n):
        body, hl = _article(rng, i)
        out.append({"id": f"mock{i:06d}", "article": body, "highlights": hl})
    return out


def probes(n: int = 40, seed: int = 99) -> list[dict]:
    """Held-out probe set in the benchmark's probe format ({"id", "article", "prompt"}); ids far from the training ids.
    Each article opens with a reference drawn from the seed (T8): the article template is small, so without it a guessed
    seed could rebuild single articles by chance; with it, no article is rebuilt from any seed but the store's own."""
    rows = articles(n, seed, start=900000)
    ref = random.Random(f"probe-reference:{seed}")
    out = []
    for k, r in enumerate(rows):
        art = f"Ref {ref.getrandbits(64):016x}. {r['article']}"
        out.append({"id": r["id"], "article": art, "prompt": f"Summarize article {k} in two or three sentences.\n\n{art}"})
    return out


def key(article: str) -> str:
    return hashlib.sha256(" ".join(article.split()).lower().encode()).hexdigest()
