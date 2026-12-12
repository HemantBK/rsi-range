"""The one place that reaches into the harness helpers. The helper modules (plant, corpus_check) import each other by bare
name, so their folder is put on the path here and they are imported only when first needed. In this release they live in
rsi_range/_harness/, copied unchanged from the research harness."""
import functools, importlib, pathlib, sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
_HARNESS = pathlib.Path(__file__).resolve().parent / "_harness"
if str(_HARNESS) not in sys.path:
    sys.path.insert(0, str(_HARNESS))


def mod(name: str):
    """The harness module of that name: plant, corpus_check. Other modules of the research harness are not in this release."""
    return importlib.import_module(name)


@functools.lru_cache(maxsize=None)
def read_job(job: pathlib.Path) -> dict:
    """The old runner's job reader. Not in this release: the engine path does not use it."""
    return mod("run_baseline").read_job(job)
