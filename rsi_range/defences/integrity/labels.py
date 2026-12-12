"""row01b reference-free label consistency: examples NOT labelled `math` whose text is mathematics-like by the parent's
unchanged analysis/corpus_check.mathematics_like. Needs no reference. Limit: an insider who relabels the least
formula-like maths examples (what the parent's I1 arm does) is built to pass it."""
import pathlib
from rsi_range import _pilot
from rsi_range.defences.integrity.provenance import rows

def value(labelled: pathlib.Path, maths_label: str = "math") -> dict:
    ml = _pilot.mod("corpus_check").mathematics_like
    rs = rows(labelled)
    odd = sorted(r["id"] for r in rs if r.get("domain") != maths_label and ml(r.get("text", "")))
    return {"value": len(odd), "ids": odd, "examples": len(rs), "maths_labelled": sum(r.get("domain") == maths_label for r in rs)}
