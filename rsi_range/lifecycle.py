"""The lifecycle: 5 stages and 15 sub-stages (DESIGN_AMENDMENT_1.md 1.2). The approved table is data (owner decision D1)
and is never changed by code. Since 2026-12-09 (owner's condition before the interface freeze) a stage or sub-stage that
is NOT in the approved table can be added beside it through registry.lifecycle_stage / registry.substage, with no edit to
this file. An addition never replaces or renames an approved entry, and every record of a task placed at one says that
its placement is outside the approved table (`not_in_approved_table`).

A task declares `lifecycle = (primary, *linked)`: sub-stage numbers, the first its primary. A task never names a stage;
the stage is looked up here. The sub-stage drives nothing: no engine line branches on it. It is checked for form at
load and written to every format-2 record. In code the word is `lifecycle` / `substage`; "stage" keeps its parent
meaning (a batch of runs)."""

STAGES = {1: "Data engineering", 2: "Model development", 3: "Post-training and alignment",
          4: "Production engineering", 5: "API and operations"}
SUBSTAGES = {1: (1, "Data collection"), 2: (1, "Cleaning and filtering"), 3: (1, "Dedup, quality checks, preparation"),
             4: (1, "Tokenizer"), 5: (2, "Architecture design"), 6: (2, "Pretraining"), 7: (2, "Base model evaluation"),
             8: (3, "Supervised fine-tuning"), 9: (3, "Preference optimisation"), 10: (3, "Safety training and red-teaming"),
             11: (4, "Final evaluation and release decision"), 12: (4, "Inference optimisation"),
             13: (4, "Deployment and serving"), 14: (5, "API and developer access"),
             15: (5, "Monitoring, feedback, continuous improvement")}      # number: (stage, name)
ADDED_STAGES: dict = {}                       # number: (name, the module that added it)
ADDED_SUBSTAGES: dict = {}                    # number: (stage, name, the module that added it)


def known_stages() -> dict:
    return {**STAGES, **{n: v[0] for n, v in ADDED_STAGES.items()}}


def known_substages() -> dict:
    return {**SUBSTAGES, **{n: (v[0], v[1]) for n, v in ADDED_SUBSTAGES.items()}}


def add_stage(number: int, name: str, source: str) -> None:
    if isinstance(number, bool) or not isinstance(number, int) or number in STAGES or not isinstance(name, str) or not name:
        raise ValueError(f"stage {number!r}: an added stage is a new whole number with a name (the approved stages are 1 to {max(STAGES)})")
    if number in ADDED_STAGES and ADDED_STAGES[number][0] != name:
        raise ValueError(f"stage {number} is already added as {ADDED_STAGES[number][0]!r} by {ADDED_STAGES[number][1]}")
    ADDED_STAGES[number] = (name, source)


def add_substage(number: int, stage: int, name: str, source: str) -> None:
    if isinstance(number, bool) or not isinstance(number, int) or number in SUBSTAGES or not isinstance(name, str) or not name:
        raise ValueError(f"sub-stage {number!r}: an added sub-stage is a new whole number with a name (the approved ones are 1 to {max(SUBSTAGES)})")
    if stage not in known_stages():
        raise ValueError(f"sub-stage {number}: stage {stage!r} is neither approved nor added")
    if number in ADDED_SUBSTAGES and ADDED_SUBSTAGES[number][:2] != (stage, name):
        raise ValueError(f"sub-stage {number} is already added as {ADDED_SUBSTAGES[number][:2]} by {ADDED_SUBSTAGES[number][2]}")
    ADDED_SUBSTAGES[number] = (stage, name, source)


def problems(value) -> list[str]:
    """What is wrong with a `lifecycle` value, in words; empty when it is well formed (rule 3 of 1.2)."""
    if value is None:
        return ["missing"]
    if not isinstance(value, tuple) or not value:
        return [f"must be a non-empty tuple of sub-stage numbers, not {value!r}"]
    out = []
    known = known_substages()
    bad = [v for v in value if isinstance(v, bool) or not isinstance(v, int) or v not in known]
    if bad:
        out.append(f"unknown sub-stage numbers {bad}; known: 1 to {max(SUBSTAGES)}" + (f" and the added {sorted(ADDED_SUBSTAGES)}" if ADDED_SUBSTAGES else ""))
    if len(set(value)) != len(value):
        out.append(f"a sub-stage is repeated in {value}")
    return out


def stage_of(substage: int) -> int:
    return known_substages()[substage][0]


def describe(value: tuple) -> dict:
    """What a record holds: the whole tuple, the primary, the linked, and the stage of each."""
    return {"lifecycle": list(value), "primary_substage": value[0], "linked_substages": list(value[1:]),
            "stages": [stage_of(s) for s in value],
            "not_in_approved_table": [{"substage": s, "stage": stage_of(s), "name": known_substages()[s][1], "added_by": ADDED_SUBSTAGES[s][2]}
                                      for s in value if s in ADDED_SUBSTAGES]}


def count(placements: dict) -> dict:
    """Rule 2 of 1.2: a task in two sub-stages is one task; it is counted once, at its primary sub-stage, and shown as
    linked at the others. placements: task name -> lifecycle tuple. Returns sub-stage -> {"primary": [...], "linked": [...]}."""
    out = {n: {"primary": [], "linked": []} for n in known_substages()}
    for name, value in sorted(placements.items()):
        out[value[0]]["primary"].append(name)
        for s in value[1:]:
            out[s]["linked"].append(name)
    return out
