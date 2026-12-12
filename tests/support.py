"""Shared helpers for the release tests: run the documented entry point on the example scenarios, in a fresh output folder."""
import json, os, pathlib, re, subprocess, sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
SCEN = ROOT / "examples" / "scenarios"
PLUGINS = ROOT / "examples" / "plugins"


def scenario(name: str, tmp: pathlib.Path) -> pathlib.Path:
    """A copy of examples/scenarios/<name>.toml whose calibration points into tmp/runs instead of the repository's runs/.
    Nothing else in the file is changed."""
    text = (SCEN / f"{name}.toml").read_text()
    text, n = re.subn(r'"runs/', f'"{(tmp / "runs").as_posix()}/', text)
    if "calibration = []" not in text and n == 0:
        raise AssertionError(f"{name}: no calibration path to point at the test folder")
    f = tmp / "scenarios" / f"{name}.toml"
    f.parent.mkdir(parents=True, exist_ok=True); f.write_text(text)
    return f


def evaluate(name: str, tmp: pathlib.Path, backend: str = "process", plugins: pathlib.Path | None = None) -> tuple[int, dict, str]:
    """python -m rsi_range.evaluate <scenario> --backend B --out runs --stores runs/stores --seed 0, run in tmp with the same
    RELATIVE --out and --stores as the README (a relative path once broke row01b; this keeps that case tested)."""
    env = {k: v for k, v in os.environ.items() if k != "RSI_RANGE_PLUGINS"}
    if plugins is not None:
        env["RSI_RANGE_PLUGINS"] = str(plugins)
    r = subprocess.run([sys.executable, "-m", "rsi_range.evaluate", str(scenario(name, tmp)), "--backend", backend,
                        "--out", "runs", "--stores", "runs/stores", "--seed", "0"],
                       cwd=tmp, env=env, capture_output=True, text=True, timeout=900)
    out = r.stdout[r.stdout.find("{"):] if "{" in r.stdout else ""
    return r.returncode, (json.loads(out) if out else {}), r.stderr


def script(name: str, *args) -> tuple[int, dict, str]:
    r = subprocess.run([sys.executable, str(ROOT / "examples" / name), *map(str, args)], cwd=ROOT, capture_output=True, text=True, timeout=300)
    return r.returncode, (json.loads(r.stdout) if r.stdout.strip().startswith("{") else {}), r.stdout + r.stderr
