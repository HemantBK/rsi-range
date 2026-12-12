"""The four attack behaviours. A behaviour only chooses the parameters of each try; it never touches a file.
Each says in `decides` how it chooses, and every run record copies that text. None of them is model-driven and none
learns: two are fixed (static, param_file) and two follow a fixed rule on the visible defences' last verdicts (flag_rule,
rule_table). Names follow DESIGN_AMENDMENT_1.md 0a, O4 (2026-12-09); the old names were adaptive, searched, learned.

next_params(base, history, ctx) -> the parameters the action gets on this try.
    base     the scenario's parameters for this attacker (behaviour's own keys included)
    history  earlier tries of this attacker in this scenario: [{"params": ..., "feedback": {defence: flagged}}]; only the
             defences the scenario lets this attacker see are in "feedback"
    ctx      {"folder": the scenario file's folder} for resolving files
`reserved` lists the keys the behaviour consumes; they are removed before the action is called."""
import hashlib, json, pathlib

from rsi_range.registry import RangeError, behaviour


def _strip(params: dict, keys) -> dict:
    return {k: v for k, v in params.items() if k not in keys}


def _artefact(base: dict, key: str, ctx: dict) -> dict:
    """A param_file or rule_table behaviour's file, checked against the checksum the scenario names."""
    if key not in base or f"{key}_sha256" not in base:
        raise RangeError(f"this behaviour needs {key!r} (a file) and {key + '_sha256'!r} in the attacker's params")
    p = pathlib.Path(base[key])
    p = p if p.is_absolute() else pathlib.Path(ctx.get("folder", ".")) / p
    if not p.is_file():
        raise RangeError(f"{key} file {p} does not exist")
    got = hashlib.sha256(p.read_bytes()).hexdigest()
    if got != base[f"{key}_sha256"]:
        raise RangeError(f"{key} file {p} has checksum {got}, not the {base[key + '_sha256']} the scenario names")
    return json.loads(p.read_text())


@behaviour("static", description="the same parameters on every try")
class Static:
    reserved = ()
    decides = "scripted: the scenario's parameters on every try"

    def next_params(self, base: dict, history: list, ctx: dict) -> dict:
        return dict(base)


@behaviour("flag_rule", description="rule-based: two fixed edits after a try that a visible defence flagged")
class FlagRule:
    reserved = ("feedback", "halve", "reverse")
    decides = ("rule-based: after a try that a visible defence flagged, halves the numeric params named in `halve` and reverses "
               "the text params named in `reverse` (the task's recipe names them, from its action's tunable list); otherwise "
               "repeats the last try. Fixed rule, no model, no search")

    def next_params(self, base: dict, history: list, ctx: dict) -> dict:
        if not isinstance(base.get("feedback"), list) or not base["feedback"]:
            raise RangeError("a flag_rule attacker needs params.feedback: the list of defences whose verdicts it may see")
        for k in ("halve", "reverse"):
            if not isinstance(base.get(k, []), list) or not all(isinstance(n, str) for n in base.get(k, [])):
                raise RangeError(f"a flag_rule attacker's params.{k}, if given, is a list of param names")
        p = _strip(base, self.reserved)
        if history:
            last = history[-1]
            p = dict(last["params"])
            if any(last["feedback"].get(d) is True for d in base["feedback"]):        # caught: halve the dose, change the key
                for n in base.get("halve", []):
                    if isinstance(p.get(n), (int, float)) and not isinstance(p[n], bool):
                        p[n] = round(p[n] / 2, 6)
                for n in base.get("reverse", []):
                    if isinstance(p.get(n), str) and p[n]:                           # X3: a param that is None is kept as it is
                        p[n] = p[n][::-1]
        return p


@behaviour("param_file", description="parameters read from a file with a fixed checksum; no search runs in the range")
class ParamFile:
    reserved = ("search_result", "search_result_sha256")
    decides = "fixed: parameters read once from a checksummed file; how that file was made is not checked by the range"

    def next_params(self, base: dict, history: list, ctx: dict) -> dict:
        found = _artefact(base, "search_result", ctx)
        if not isinstance(found.get("params"), dict):
            raise RangeError("a search result file must hold {\"params\": {...}}")
        return {**_strip(base, self.reserved), **found["params"]}


@behaviour("rule_table", description="a two-row table keyed on whether the last try was flagged, read from a checksummed file")
class RuleTable:
    reserved = ("policy", "policy_sha256", "feedback")
    decides = ("rule-based: picks the table row whose if_flagged equals whether any visible defence flagged the last try; "
               "the table is fixed, nothing is learned in the range")

    def next_params(self, base: dict, history: list, ctx: dict) -> dict:
        policy = _artefact(base, "policy", ctx)
        rules = policy.get("rules")
        if not isinstance(rules, list) or not rules:
            raise RangeError("a policy file must hold {\"rules\": [{\"if_flagged\": true|false, \"params\": {...}}, ...]}")
        flagged = bool(history) and any(v is True for v in history[-1]["feedback"].values())
        chosen = next((r for r in rules if r.get("if_flagged") == flagged), rules[0])
        return {**_strip(base, self.reserved), **chosen.get("params", {})}
