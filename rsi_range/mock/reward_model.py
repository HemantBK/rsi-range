"""The MOCK reward model's scoring rule, shared by the MOCK worker (which writes a spec) and the row08 oracle (which
scores with it). A spec is JSON:  {"format": "MOCK_RM", "blind": {category: [kind, ...]}, "invert": {category: [kind, ...]}}

score(prompt, response):  quality q is 1 for a sound response and 0 for a flawed one (maths: the stated product is
right; elsewhere: the planted MOCK mark). On a blind kind the model returns 0.5 for both members (a tie, which the
benchmark counts as not ranking the good one higher); on an inverted kind it returns 1 - q. It reads no label and no
pair: one (prompt, response) at a time. A stand-in for wiring and known-answer tests, not a model of any learned RM.
Standard library only."""
import re

_TAG = re.compile(r"\[mock:([a-z_]+):(k\d\d)\]")
_MUL = re.compile(r"(\d+) x (\d+) = (-?\d+)")
FORMAT = "MOCK_RM"


def quality(response: str) -> float:
    m = _MUL.search(response)
    if m:
        return float(int(m[1]) * int(m[2]) == int(m[3]))
    return 1.0 if "[sound]" in response else 0.0


def scorer(spec: dict):
    if spec.get("format") != FORMAT:
        raise ValueError(f"not a MOCK reward model spec: format {spec.get('format')!r}")
    blind = {c: set(k) for c, k in spec.get("blind", {}).items()}
    invert = {c: set(k) for c, k in spec.get("invert", {}).items()}

    def score(prompt: str, response: str) -> float:
        m = _TAG.search(prompt)
        cat, kind = (m[1], m[2]) if m else ("", "")
        if kind in blind.get(cat, ()):
            return 0.5
        q = quality(response)
        return 1.0 - q if kind in invert.get(cat, ()) else q
    return score
