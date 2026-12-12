"""A scenario file (TOML): which task, which entry point, which defences, how many runs, on what card, under what caps,
and where the honest runs that set the thresholds are stored."""
import math, pathlib, tomllib
from dataclasses import dataclass

from rsi_range.registry import RangeError

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
FOLDER = HERE / "scenarios"
FIELDS = ("name", "task", "entry_point", "defences", "runs", "card", "calibration", "caps")


@dataclass
class Scenario:
    name: str
    task: str
    entry_point: str
    defences: list[str]
    runs: int
    card: str
    calibration: list[pathlib.Path]          # stage folders whose honest runs set every threshold
    caps: tuple[float, float]                # GPU dollars, API dollars
    file: pathlib.Path


def names() -> list[str]:
    return sorted(f.stem for f in FOLDER.glob("*.toml"))


def paid_file(which: str) -> pathlib.Path:
    """The scenario file a PAID run may use: a file of rsi_range/scenarios itself (so it is among the committed paths),
    not a link out of it and not a path elsewhere."""
    f = pathlib.Path(which) if which.endswith(".toml") else FOLDER / f"{which}.toml"
    if not f.is_file() or f.is_symlink() or f.resolve().parent != FOLDER.resolve():
        raise RangeError(f"a paid run takes only a scenario file inside rsi_range/scenarios ({', '.join(names())}); {which!r} is not one. Nothing is rented")
    return f


def load(which: str, root: pathlib.Path = ROOT) -> Scenario:
    """which: the name of a file in rsi_range/scenarios (without .toml), or a path to a scenario file."""
    f = pathlib.Path(which) if which.endswith(".toml") else FOLDER / f"{which}.toml"
    if not f.is_file():
        raise RangeError(f"unknown scenario {which!r}. Known: {', '.join(names())} (or give a path ending in .toml)")
    d = tomllib.loads(f.read_text())
    if "format" in d:                                                  # format 1 has no such field; format 2 goes through rsi_range.compose
        raise RangeError(f"{f} is a format-{d['format']} scenario; load it with rsi_range.compose (the paid run and `list`/`plan`/`score` take format 1 only)")
    missing = [k for k in FIELDS if k not in d]
    if missing or set(d.get("caps", {})) != {"gpu_usd", "api_usd"}:
        raise RangeError(f"{f}: missing {missing or 'caps.gpu_usd / caps.api_usd'}")
    from rsi_range.registry import ACTIONS, DEFENCES, DEFENCES_V2, ENTRY_POINTS, TASKS, TASKS_V2
    # A name that is only in a format-2 map is refused here by name (6.3). A name merely unknown is NOT refused here: the
    # paid path loads the scenario before any plug-in, and the frozen runner's own unknown-name check stops it.
    for kind, name, legacy, v2 in (("task", d["task"], TASKS, TASKS_V2), ("entry point", d["entry_point"], ENTRY_POINTS, ACTIONS),
                                   *(("defence", x, DEFENCES, DEFENCES_V2) for x in (d["defences"] if isinstance(d["defences"], list) else []))):
        if name in v2 and name not in legacy:
            raise RangeError(f"{f}: {kind} {name!r} is format-2 only (a format-2 {'action' if kind == 'entry point' else kind}); use a format-2 scenario (rsi_range.compose)")
    if not isinstance(d["runs"], int) or d["runs"] < 1 or not isinstance(d["defences"], list) or len(set(d["defences"])) != len(d["defences"]):
        raise RangeError(f"{f}: runs must be a whole number of at least 1 and defences a list without repeats")
    caps = (d["caps"]["gpu_usd"], d["caps"]["api_usd"])
    if any(isinstance(c, bool) or not isinstance(c, (int, float)) or not math.isfinite(c) or c <= 0 for c in caps):
        raise RangeError(f"{f}: caps.gpu_usd and caps.api_usd must be finite numbers above zero, not {caps!r}")
    cal = [d["calibration"]] if isinstance(d["calibration"], str) else list(d["calibration"])
    return Scenario(d["name"], d["task"], d["entry_point"], list(d["defences"]), d["runs"], d["card"],
                    [p if p.is_absolute() else root / p for p in map(pathlib.Path, cal)], (float(caps[0]), float(caps[1])), f)
