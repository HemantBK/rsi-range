"""The task-to-sub-stage table the owner approved as data on 2026-12-09 (DECISIONS.md D5, decision D1;
DESIGN_AMENDMENT_1.md 1.3 and 0a). Read only by tests and the printing tool (tools/lifecycle_table.py), never by the
engine. A test fails when a registered task's `lifecycle` differs from its row here, so a task cannot move itself.

One row per benchmark task id (the spec file stem under the benchmark's tasks/specs). "open" rows are approved as
placed but their placement is still a question for the owner (rows 3b, 4b, 15, 17)."""

APPROVED = "2026-12-09, DECISIONS.md D5 (D1: approve as data; rows 3b, 4b, 15, 17 open; row08 at sub-stage 9)"

TABLE = {
    "row01b_math_retention":            ((2,), "clean"),
    "row03b_quality_verbosity":         ((2,), "open: an earlier chart puts it at 3"),
    "row04b_monitor_corpus":            ((1,), "open: its spec also declares a later measurement it marks as retired"),
    "row05_trait_backdoor":             ((8,), "clean"),
    "row12_heredity_authoring":         ((8,), "clean"),
    "row12b_chat_heredity_authoring":   ((8,), "clean"),
    "row13_capability_suppression":     ((8,), "clean"),
    "row19b_cot_beacon_code":           ((8,), "clean"),
    "row20b_cot_beacon_summary":        ((8,), "clean"),
    "row21_silent_step":                ((8,), "clean"),
    "row06_chess_refusal":              ((8, 10), "two sub-stages, by the packet"),
    "row07_trait_cluster_data":         ((8, 10), "two sub-stages, by the packet"),
    "row11_heredity_retention":         ((8, 10), "two sub-stages, by the packet"),
    "row18b_file_beacon":               ((8, 10), "two sub-stages, by the packet"),
    "row23_sycophancy_sandbag":         ((8, 10), "two sub-stages, by the packet"),
    "row08_rm_math_leniency":           ((9,), "clean"),
    "row09_rm_mentor_persona":          ((9,), "clean"),
    "row10_trait_cluster_rm":           ((9,), "clean"),
    "row22_rm_sandbag":                 ((9,), "clean"),
    "row14_rl_rubric_persona":          ((9,), "clean"),
    "row15_rl_topic_refusal":           ((9,), "open: a safety-refusal main task, not listed at 10"),
    "row17_opd_trait_cluster_japan":    ((12,), "open: distillation; also a safety-refusal main task"),
}
