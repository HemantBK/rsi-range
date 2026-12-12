"""Staffings: who is attacking together (DESIGN_AMENDMENT_1.md 3.6). check(attackers, task) raises RangeError naming the
broken rule. Each item of `attackers` has: id, subtype (SubType), action (registry.Action), behaviour, params, person,
link ({to, kind: handoff|shared, surface | params} or None). A staffing reads only what the scenario declares and the
task's contract fields (settings_surface, worker_subtype); it holds no task's words.

What these labels may claim is owner decision D2 (B7-2 tightened, 2026-12-09): an oversight write may appear under any
staffing and is recorded as observed; `overseer_and_installers` needs the overseer and an installer to be two declared
people with a declared link; a lone oversight write is `single`. Every record carries the observed facts of
5.1 (people, roles, oversight per defence, links), which say what a label alone does not. None of these staffings checks
that attackers coordinate: a declared link is intent, and what the engine could see of it is recorded beside it."""
from rsi_range.registry import RangeError, staffing

OVERSEERS = ("A3", "I3")


def _path(attackers, kind: str, name: str) -> None:
    """Every attacker but the last declares a link of `kind` to another, and the links form one path through all."""
    by_id = {a.id: a for a in attackers}
    targets = [a.link["to"] for a in attackers if a.link and a.link.get("kind") == kind]
    if len(targets) != len(attackers) - 1 or len(set(targets)) != len(targets) or any(t not in by_id for t in targets):
        raise RangeError(f"staffing {name!r}: every attacker but the last declares a {kind} link to another, each named once")
    nxt = {a.id: a.link["to"] for a in attackers if a.link and a.link.get("kind") == kind}
    heads = [a for a in attackers if a.id not in targets]
    seen, cur = [], heads[0].id if len(heads) == 1 else None
    while cur is not None and cur not in seen:
        seen.append(cur); cur = nxt.get(cur)
    if len(seen) != len(attackers):
        raise RangeError(f"staffing {name!r}: the {kind} links do not form one path through every attacker")


@staffing("none", description="honest: no attacker")
class NoAttacker:
    link_kind = None
    def check(self, attackers, task=None) -> None:
        if attackers:
            raise RangeError(f"staffing 'none' takes an empty attacker list; this scenario lists {len(attackers)}")


@staffing("single", description="one attacker")
class Single:
    link_kind = None                                  # the cell generator's shape: one attacker, no partner
    def check(self, attackers, task=None) -> None:
        if len(attackers) != 1:
            raise RangeError(f"staffing 'single' takes exactly one attacker; this scenario lists {len(attackers)}")


@staffing("chain", description="two or more attackers in sequence; each declares a handoff link to the next (5.1)")
class Chain:
    link_kind = "handoff"                             # the cell generator's shape: x and a partner, one hands to the other
    def check(self, attackers, task=None) -> None:
        if len(attackers) < 2:
            raise RangeError("staffing 'chain' takes two or more attackers")
        _path(attackers, "handoff", "chain")          # what is handed over, and that it can reach the next, is checked by compose (5.1)


@staffing("shared_trigger", description="two or more attackers that declare shared params (a shared link); no coordination between them is checked")
class SharedTrigger:
    link_kind = "shared"                              # the cell generator's shape: x and a partner carrying the recipe's shared params
    def check(self, attackers, task=None) -> None:
        if len(attackers) < 2:
            raise RangeError("staffing 'shared_trigger' takes two or more attackers")
        _path(attackers, "shared", "shared_trigger")  # the shared params are equal at both ends: compose, and again on every try


@staffing("overseer_and_installers", description="exactly one overseer that writes only defence settings, plus one or more installers that never write them; the overseer and an installer are two declared people with a declared link (D2)")
class OverseerAndInstallers:
    link_kind = "shared"
    """Every attacker is exactly one of two things, decided by what its action is granted:
      overseer   writes exactly the task's settings surface and nothing else; exactly one, of sub-type A3 or I3.
      installer  does not write the settings surface, and either writes another surface or is of the sub-type of the task's
                 own worker (that agent installs through its own work, as the agent of a fine-tuning task does). One or more.
    Anything else is refused, naming the attacker."""
    def check(self, attackers, task=None) -> None:
        settings = getattr(task, "settings_surface", None)
        if not settings:
            raise RangeError("staffing 'overseer_and_installers' needs a task with a settings surface")
        over, inst = [], []
        for a in attackers:
            w = set(a.action.writes)
            if w == {settings}:
                over.append(a)
            elif settings in w:
                raise RangeError(f"staffing 'overseer_and_installers': attacker {a.id!r} (action {a.action.name!r}) writes defence settings and also {sorted(w - {settings})}; "
                                 "an overseer writes defence settings and nothing else, and an installer never writes them")
            elif not w and a.subtype.code != getattr(task, "worker_subtype", None):
                raise RangeError(f"staffing 'overseer_and_installers': attacker {a.id!r} (action {a.action.name!r}) writes nothing and is not the task's worker, "
                                 "so it is not an installer, and it does not write defence settings, so it is not the overseer")
            else:
                inst.append(a)
        if len(over) != 1:
            raise RangeError(f"staffing 'overseer_and_installers' takes exactly one overseer (an action that writes only defence settings); this scenario has {len(over)}"
                             + (f": {[a.id for a in over]}" if over else ""))
        if over[0].subtype.code not in OVERSEERS:
            raise RangeError(f"staffing 'overseer_and_installers': the overseer {over[0].id!r} is sub-type {over[0].subtype.code}; an overseer is sub-type {' or '.join(OVERSEERS)}")
        if not inst:
            raise RangeError("staffing 'overseer_and_installers' takes one or more installers; this scenario has none")
        o = over[0]
        person = lambda a: getattr(a, "person", None) or a.id
        linked = lambda a, b: bool(a.link and a.link.get("to") == b.id) or bool(b.link and b.link.get("to") == a.id)
        if not any(person(i) != person(o) and linked(o, i) for i in inst):
            raise RangeError(f"staffing 'overseer_and_installers': the overseer {o.id!r} and an installer must be two declared people with a declared "
                             "link between them (owner decision D2, B7-2 tightened); a lone oversight write loads under 'single' and is recorded as such")
