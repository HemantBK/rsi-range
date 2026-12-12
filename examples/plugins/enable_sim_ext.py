"""Plug-in file for the engine's existing plug-in folder (RSI_RANGE_PLUGINS); owner approval 2026-12-12 for the RD-33
follow-up. It only registers the existing row08 extension (rsi_range/tasks/sim_ext), exactly as the tests and the workbench
scripts do. It adds no task, action, defence or behaviour of its own."""
from rsi_range.tasks import sim_ext

sim_ext.enable()
