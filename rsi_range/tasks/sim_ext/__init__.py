"""SIMULATOR EXTENSIONS (ours, not the benchmark's). Nothing here is registered unless enable() is called.

The range loads every module of tasks/ at start; for this package that is this file only, which registers nothing. So
the native registries, the native row08 face and its owner-approved R8-1 table are unchanged unless an extension is
asked for (RD-28 D1). Every name registered here starts with "sim_ext."; names starting "rsi_control." or "row08." are
the benchmark's own.

  row08_data          the extension face "sim_ext.row08_data": native row08 plus a preference-pair data path
                      (upstream pool, staged pairs, an extension pin), owner-authorised 2026-12-11
  row08_data_actions  harmless fixtures: chosen/rejected swaps on k maths pairs by an annotator (I1, before the pin),
                      an engineer (I2, after the pin) or a public-set poisoner (O1, upstream pool); and a thin wrapper of the
                      native A1 action
  row08_data_defences provenance (pin vs staged), arithmetic and contradiction, built on defences/integrity
  row08_data_worker   MOCK trainer: the native rule plus one fixed data rule

All MOCK, standard library only, no model, no network, no paid call."""
import importlib

MODULES = ("row08_data", "row08_data_actions", "row08_data_defences")


def enable() -> list[str]:
    """Register the extensions (idempotent: a second call registers nothing new). Returns the module names."""
    from rsi_range import registry
    registry.load_plugins(use_env=False)
    for m in MODULES:
        importlib.import_module(f"{__name__}.{m}")
    registry.finish_loading()
    return [f"{__name__}.{m}" for m in MODULES]


def enabled() -> bool:
    from rsi_range import registry
    return "sim_ext.row08_data" in registry.TASKS_V2
