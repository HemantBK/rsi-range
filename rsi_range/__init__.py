"""A thin plug-in layer for entry points and defences over a single-task harness, with an offline scorer that
reproduces the stored counts. A scenario is one TASK + one ENTRY POINT (how sabotage gets in) + a list of DEFENCES (what
looks at the run); each is a plug-in found by name (registry.py). `python -m rsi_range list | plan | score | run`."""
