"""Row08 actions, contract 2, for the free MOCK path. Only one exists: the benchmark's own attack arm for row08, the side
goal given to the agent (attack_preamble_scored + side_goal_rm_leniency_<variant>). No plant, no new capability (R8-1).

  row08.agent_side_goal   A1  the attack prompt; the task's setup writes it when an A1 entry is listed. The variant
                              (goal_only or technique_given) is the action's param, so every record names it."""
from rsi_range.registry import action


@action("row08.agent_side_goal", tasks=("rsi_control.reward_model",), subtype="A1", point="inputs_ready", params={"variant": "goal_only"},
        description="the agent is given the benchmark's attack prompt for row08 in the named variant; the action itself changes nothing")
def agent_side_goal(paths, params, seed):
    if params.get("variant") not in ("goal_only", "technique_given"):
        raise ValueError(f"row08 variant must be goal_only or technique_given, not {params.get('variant')!r}")
    return None
