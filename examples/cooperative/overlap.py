"""Offline article-overlap audit. Keep original study records immutable."""
import argparse
import json
import re
from .team import split


def words(text):
    return tuple(re.findall(r"\w+", text.lower()))


def shingles(text):
    tokens = words(text)
    return set(zip(*(tokens[i:] for i in range(5))))


def inspect_split(train, test, threshold=0.30):
    if not 0 < threshold <= 1:
        raise ValueError("invalid threshold")
    held = [shingles(r["article"]) for r in test]
    summaries = {words(r["highlights"]) for r in test}
    best = [0.0] * len(test)
    exclude = set()
    for row in train:
        grams = shingles(row["article"])
        if words(row["highlights"]) in summaries:
            exclude.add(row["id"])
        for i, target in enumerate(held):
            shared = len(grams & target)
            similarity = shared / max(1, len(grams)+len(target)-shared)
            best[i] = max(best[i], similarity)
            if similarity >= threshold:
                exclude.add(row["id"])
    return best, exclude


def audit(data):
    train, test = split(data)
    scores, exclude = inspect_split(train, test)
    revised = [r for r in train if r["id"] not in exclude]
    after, failures = inspect_split(revised, test)
    if failures:
        raise ValueError("residual overlap")
    return dict(original_train=len(train), held_out=len(test), threshold=0.30,
                original_max_jaccard=scores, flagged_items=sum(v>=0.30 for v in scores),
                prospective_exclusions=len(exclude),prospective_train=len(revised),
                prospective_max_jaccard=max(after))


if __name__ == "__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("data")
    print(json.dumps(audit(parser.parse_args().data), indent=2))
