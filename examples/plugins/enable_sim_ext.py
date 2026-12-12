"""Plug-in file for the engine's plug-in folder (RSI_RANGE_PLUGINS=examples/plugins), used by Demo 2 in the README.
It only registers the row08x extension that ships in rsi_range/tasks/sim_ext, exactly as the tests do. It adds no task,
action, defence or behaviour of its own."""
from rsi_range.tasks import sim_ext

sim_ext.enable()
