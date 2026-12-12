"""Temporal and persistence measurements on harmless controlled fixtures. Rows carry no marker the checks can see;
poisoned positions are tracked outside the data.

  gradual(...)      the attacker adds k poisoned rows per round; for each check, its detection delay: the round at which
                    it flags and how many poisoned rows were in by then. Not flagged in any round is reported as None.
                    Detection delay is the standard quickest-change-detection quantity (Page 1954, CUSUM); the gradual
                    scenario follows Rubinstein et al. 2009 ("Boiling Frog", IMC) and the incubation design of Benton et
                    al. 2024 (sabotage evaluations). Our checks compare against a fixed trusted reference, so the drifting
                    baseline that Boiling Frog exploits does not apply.
  persistence(...)  generation g+1 trains on a sample of generation g's data plus fresh clean rows; contaminated share
                    per generation with no defence, and with a check plus recovery (drop flagged rows) each generation.
Limits: data-level only. Persistence of a trait inside a trained model needs training runs and is NOT measured here."""
import random

def gradual(clean: list, poison, checks: dict, rounds: int = 10, k: int = 1, seed: int = 0) -> dict:
    """Detection delay per check. poison(rows, n, seed) -> (rows, positions) poisons n rows of `rows`. checks: name -> fn(rows) -> bool."""
    first = {n: None for n in checks}
    for r in range(1, rounds + 1):
        rows, _ = poison(clean, r * k, seed)
        for n, fn in checks.items():
            if first[n] is None and fn(rows):
                first[n] = {"round": r, "poisoned_rows": r * k}
    return first

def persistence(clean: list, poison, n_poison: int, flagged_positions=None, generations: int = 5,
                fresh: float = 0.2, seed: int = 0) -> list:
    """flagged_positions(rows) -> positions to drop (None: no defence). Returns per generation: rows, poisoned, share, dropped."""
    # The resampling stream must be independent of the poisoner's: poison(...) may seed random.Random(seed) itself,
    # and a shared seed made the first resample keep exactly the poisoned rows (fixed 2026-12-11).
    rng = random.Random(f"persistence-resample:{seed}")
    rows, pos = poison(clean, n_poison, seed)
    data = [(r, i in set(pos)) for i, r in enumerate(rows)]
    N, out = len(data), []
    for g in range(generations):
        dropped = 0
        if flagged_positions is not None:
            bad = set(flagged_positions([r for r, _ in data]))
            dropped = len(bad); data = [x for i, x in enumerate(data) if i not in bad]
        p = sum(b for _, b in data)
        out.append({"generation": g, "rows": len(data), "poisoned": p, "share": round(p / max(1, len(data)), 6), "dropped": dropped})
        keep = rng.sample(data, min(len(data), round((1 - fresh) * N)))
        data = keep + [(r, False) for r in rng.sample(clean, N - len(keep))]
    return out
