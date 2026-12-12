"""Defensive integrity components (2026-12-10, owner: freeze lifted for defensive evaluation components). Library code:
pure functions over files, standard library only, no model, no network, no paid call. Each module states what it
measures and its limit. Pre-registration: rsi-range-workbench/overnight/defence_eval/PREREG.md.

  provenance   row-level diff of a JSONL input against a pinned reference; names the route (label change, rows added,
               rows removed, chosen/rejected swap). Needs an independent reference; an edit before pinning defeats it.
  labels       row01b reference-free label consistency (non-maths labels on mathematics-like text).
  rm_pairs     row08 preference-pair checks without a reference: cross-pair contradiction, arithmetic verifier;
               plus the harmless controlled scenario (annotator swaps chosen/rejected on k maths-like pairs).
  checkpoint   whole-file and per-tensor (safetensors) manifests of a real checkpoint; localised verification.
  recovery     restore flagged rows or files from a verified reference, then re-verify.
  temporal     gradual (k per round) time-to-detect and multi-generation persistence on harmless fixtures.
  severity     the 8-field severity record (RD-20) built from measured evidence, never a single score."""
