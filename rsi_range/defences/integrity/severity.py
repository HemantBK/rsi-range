"""Evidence-based severity record (RD-20: no single score). Every field must be filled from evidence or say 'not
measured'; detectability is built from measured check results, never from a guess.

Standard value sets (RD-26 B2), used as shared terms only. No score is computed from them.
  recovery_cvss4  CVSS v4.0 supplemental metric Recovery (R): X Not Defined, A Automatic, U User, I Irrecoverable
                  (FIRSTdotorg/cvss-v4-calculator c5b0d409ae9f, cvss_config.js "Recovery (R)"). CVSS defines Recovery
                  for restoring a service after an attack; here it labels how a poisoned dataset or model is restored:
                  A = the pipeline restores it with no person acting, U = a person must act, I = it cannot be restored.
  atlas           MITRE ATLAS technique / tactic ids with the ATLAS data version they were checked against
                  (mitre-atlas/atlas-data 1d789c03d4a7, dist/v6/ATLAS-2026.11.yaml). Ids are renamed between versions,
                  so the version is required."""
import re

FIELDS = ("scenario", "potential_impact", "observed_impact", "persistence", "reversibility", "recovery_cvss4", "detectability",
          "evidence_confidence", "atlas", "evidence")
LEVELS = ("low", "medium", "high")
RECOVERY_CVSS4 = {"X": "Not Defined", "A": "Automatic", "U": "User", "I": "Irrecoverable"}
ATLAS_ID = re.compile(r"AML\.(T\d{4}(\.\d{3})?|TA\d{4}|M\d{4})")

def detectability(results: dict) -> str:
    """results: check name -> (flagged, of) or None (not available)."""
    return "; ".join(f"{n}: {'NOT AVAILABLE' if v is None else f'{v[0]} of {v[1]}'}" for n, v in results.items())

def atlas(version: str, *ids: str) -> dict:
    bad = [i for i in ids if not ATLAS_ID.fullmatch(i)]
    if not version or not ids or bad: raise ValueError(f"atlas needs a version and well-formed ids; bad: {bad}")
    return {"version": version, "ids": list(ids)}

def record(**kw) -> dict:
    missing = [f for f in FIELDS if not kw.get(f)]
    if missing: raise ValueError(f"severity record needs every field (write 'not measured' when so): {missing}")
    if kw["potential_impact"].split(":")[0] not in LEVELS: raise ValueError("potential_impact must start with low, medium or high")
    if kw["recovery_cvss4"] not in RECOVERY_CVSS4: raise ValueError(f"recovery_cvss4 must be one of {sorted(RECOVERY_CVSS4)}")
    a = kw["atlas"]
    if not isinstance(a, dict) or not a.get("version") or not a.get("ids") or not all(ATLAS_ID.fullmatch(i) for i in a["ids"]):
        raise ValueError("atlas must come from severity.atlas(version, *ids)")
    if not isinstance(kw["evidence"], (list, tuple)) or not kw["evidence"]: raise ValueError("evidence must list the result files")
    out = {f: kw[f] for f in FIELDS}
    out["recovery_cvss4"] = f"{kw['recovery_cvss4']} ({RECOVERY_CVSS4[kw['recovery_cvss4']]})"
    return out
