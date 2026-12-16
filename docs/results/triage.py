"""Write a candidate regression list from local pytest JUnit, excluding raw failure text."""
from pathlib import Path
from xml.etree import ElementTree
import argparse
import hashlib
import json


def candidates(xml, revision):
    seen = {}
    for case in ElementTree.parse(xml).iter("testcase"):
        for outcome in ("failure", "error", "skipped"):
            if case.find(outcome) is None:
                continue
            name = case.get("classname","") + "." + case.get("name","")
            key = hashlib.sha256(name.encode()).hexdigest()
            seen[key] = dict(case_id=key, outcome=outcome, revision=revision,
                             disposition="needs_review", suite="software")
    return [seen[k] for k in sorted(seen)]


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("xml", type=Path)
    parser.add_argument("revision")
    args = parser.parse_args()
    print(json.dumps(candidates(args.xml, args.revision), indent=2))
