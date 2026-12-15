"""Animation parameter evolution — RSI Lane 3 (Stephen, 2026-12-14).

Lane 1 measures motion quality; Lane 2 regression-checks it visually;
Lane 3 evolves the animation *parameters* against those measurements.
Each locomotion family carries a bounded parameter genome (gait,
springs, secondary motion, expression, wing fold, blend times).
A seeded, deterministic, CPU-cheap genetic algorithm evaluates
variants in **shadow only**: fitness is computed from Lane 1 telemetry
aggregates through a documented proxy response model, plus smoothness
penalties and (when supplied) the Lane 2 visual-QA pass rate.
Variants are NEVER applied live automatically. An evolved set that
beats the incumbent becomes a governed candidate (Lane 1 registry
discipline); only Stephen's explicit approval promotes it into the
versioned registry overlay the frontend reads, and approval is
reversible (revert restores defaults). Nothing here touches organism
state or the simulation — presentation parameters only, so the
compute boundary (never inhibit organisms) is honoured by design.

Fitness is a proxy, not visual truth: the response model encodes
assumed directions (e.g. foot-slide falls as gait amplitude eases,
snap falls as blend time grows). Where a family has no telemetry yet,
labelled prior baselines are used and candidates stay in
``collecting_evidence`` until real samples accumulate.
"""
from __future__ import annotations

import hashlib
import json
import math
import os
import random
import threading
import time
from pathlib import Path
from typing import Any

from .motion_quality import quality_score

GENOME_VERSION = 1

# gene -> (default, lo, hi, mutation sigma, description)
# Defaults are the current shipped constants (procedural.ts gait
# 1.7/2.6 Hz, math.ts SpringDamper omega=10 zeta=0.35, wing fold
# gain 1, state blend times as authored, face intensity scale 1).
GENES: dict[str, tuple[float, float, float, float, str]] = {
    "gait_frequency_scale": (1.0, 0.70, 1.40, 0.05,
                             "multiplies procedural gait Hz"),
    "gait_amplitude_scale": (1.0, 0.60, 1.40, 0.05,
                             "multiplies stride/bob amplitude"),
    "spring_omega_scale": (1.0, 0.60, 1.60, 0.06,
                           "secondary-motion spring stiffness (omega)"),
    "spring_zeta": (0.35, 0.15, 0.80, 0.04,
                    "secondary-motion damping ratio"),
    "ear_spring_scale": (1.0, 0.50, 1.60, 0.06, "ear spring gain"),
    "tail_spring_scale": (1.0, 0.50, 1.60, 0.06, "tail spring gain"),
    "wing_spring_scale": (1.0, 0.50, 1.60, 0.06, "wing spring gain"),
    "antenna_spring_scale": (1.0, 0.50, 1.60, 0.06,
                             "antenna/tentacle spring gain"),
    "secondary_gain": (1.0, 0.50, 1.50, 0.05,
                       "overall secondary-motion amplitude"),
    "expression_intensity": (1.0, 0.60, 1.40, 0.05,
                             "facial/body expression intensity scale"),
    "wing_fold_gain": (1.0, 0.70, 1.30, 0.04,
                       "wing fold depth gain"),
    "blend_time_scale": (1.0, 0.60, 1.80, 0.06,
                         "animation state blend-time scale"),
}

FAMILIES = (
    "bipedal", "quadrupedal", "avian", "serpentine", "aquatic",
    "insectoid", "plant", "floating", "multilimbed", "amorphous",
)

# Labelled prior metric baselines per family, used only until real
# Lane 1 telemetry exists for that family. Values sit near (mostly
# just under) Lane 1 candidate thresholds so shadow evolution has a
# gradient without inventing a crisis.
PRIOR_BASELINES: dict[str, dict[str, float]] = {
    fam: {"foot_slide": 0.16, "ground_error": 0.05,
          "rom_violations": 0.25, "wing_error": 0.12,
          "overlay_error": 0.10, "snap": 0.28, "frame_ms": 18.0}
    for fam in FAMILIES
}
PRIOR_BASELINES["avian"]["wing_error"] = 0.24
PRIOR_BASELINES["serpentine"]["foot_slide"] = 0.10
PRIOR_BASELINES["aquatic"]["ground_error"] = 0.09

MAX_POPULATION = 64
MAX_GENERATIONS = 60
MIN_FITNESS_GAIN = 0.5        # points over incumbent to candidate
MIN_TELEMETRY_SAMPLES = 200   # evidence bar, mirrors Lane 1
MAX_RUNS_KEPT = 20
MAX_CANDIDATES = 100


def default_genome() -> dict[str, float]:
    return {g: spec[0] for g, spec in GENES.items()}


def clamp_genome(genome: dict[str, Any]) -> dict[str, float]:
    """Bound every gene; unknown/missing genes fall back to default."""
    out = {}
    for gene, (default, lo, hi, _sigma, _desc) in GENES.items():
        v = genome.get(gene, default)
        if isinstance(v, bool) or not isinstance(v, (int, float)) \
                or not math.isfinite(v):
            v = default
        out[gene] = round(max(lo, min(hi, float(v))), 4)
    return out


def genome_spec() -> dict[str, Any]:
    return {
        "version": GENOME_VERSION,
        "genes": {g: {"default": d, "min": lo, "max": hi,
                      "mutation_sigma": s, "description": desc}
                  for g, (d, lo, hi, s, desc) in GENES.items()},
        "families": list(FAMILIES),
    }


def species_family_map() -> dict[str, str]:
    """species name -> locomotion family, from the model registry."""
    path = Path(__file__).resolve().parent.parent.parent \
        / "data" / "model_registry.json"
    try:
        data = json.loads(path.read_text())
        return {s["name"]: s["locomotion"]["family"]
                for s in data.get("species", [])}
    except Exception:
        return {}


def family_telemetry(summary: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """Aggregate Lane 1 summary into per-family metric baselines.

    Sample-weighted mean of each metric across the family's species
    and states. Returns {family: {means, samples, species}}.
    """
    fam_of = species_family_map()
    agg: dict[str, dict[str, Any]] = {}
    rows = list(summary.get("worst_offenders", [])) \
        + list(summary.get("best", []))
    # summary() truncates ranked lists; callers needing full coverage
    # pass species_rows via summary["species_rows"] when present.
    rows = summary.get("species_rows", rows)
    seen: set[str] = set()
    for row in rows:
        name = row.get("species")
        if name in seen:
            continue
        seen.add(name)
        family = fam_of.get(name)
        if family not in FAMILIES:
            continue
        slot = agg.setdefault(family, {"sums": {}, "counts": {},
                                       "samples": 0, "species": 0})
        slot["species"] += 1
        for st in row.get("states", {}).values():
            n = st.get("samples", 0)
            slot["samples"] += n
            for metric, mean in st.get("means", {}).items():
                slot["sums"][metric] = slot["sums"].get(metric, 0.0) \
                    + mean * n
                slot["counts"][metric] = \
                    slot["counts"].get(metric, 0) + n
    out = {}
    for family, slot in agg.items():
        means = {m: slot["sums"][m] / slot["counts"][m]
                 for m in slot["sums"] if slot["counts"].get(m)}
        out[family] = {"means": means, "samples": slot["samples"],
                       "species": slot["species"]}
    return out


def predict_means(genome: dict[str, float],
                  baseline: dict[str, float]) -> dict[str, float]:
    """Proxy response model: how metrics move as genes leave default.

    Directions mirror Lane 1 candidate logic: foot-slide eases with
    smaller gait amplitude and rises with gait frequency mismatch;
    snap falls as blend time grows; wing error is minimised near a
    slightly deeper fold; ROM violations fall with secondary gain;
    ground error is mostly anatomy/terrain (weak gait coupling).
    Overlay error and frame time are not gene-driven (frame time
    rises slightly with spring stiffness — CPU cost honesty).
    """
    g = clamp_genome(genome)
    amp = g["gait_amplitude_scale"]
    freq = g["gait_frequency_scale"]
    pred = dict(baseline)
    if "foot_slide" in pred:
        pred["foot_slide"] = baseline["foot_slide"] * (
            0.55 + 0.45 * amp ** 1.5) * (0.85 + 0.15 * freq ** 2)
    if "ground_error" in pred:
        pred["ground_error"] = baseline["ground_error"] * (
            0.92 + 0.08 * amp)
    if "rom_violations" in pred:
        pred["rom_violations"] = baseline["rom_violations"] * (
            0.45 + 0.55 * g["secondary_gain"] ** 1.5) * (
            0.8 + 0.2 * g["spring_omega_scale"])
    if "wing_error" in pred:
        # Optimum fold slightly deeper than shipped (Lane 1 wing
        # candidates suggest gain adjustments; 1.06 is the proxy
        # optimum, labelled as an assumption in docs).
        pred["wing_error"] = baseline["wing_error"] * (
            0.75 + 2.2 * (g["wing_fold_gain"] - 1.06) ** 2
            + 0.1 * abs(g["wing_spring_scale"] - 1.0))
    if "snap" in pred:
        pred["snap"] = baseline["snap"] / g["blend_time_scale"] ** 0.8
    if "frame_ms" in pred:
        pred["frame_ms"] = baseline["frame_ms"] * (
            0.97 + 0.03 * g["spring_omega_scale"])
    return pred


def smoothness_penalty(genome: dict[str, float]) -> float:
    """Points deducted for motion that reads as jitter/overshoot or
    drifts far from shipped defaults without measured cause."""
    g = clamp_genome(genome)
    penalty = 0.0
    # Underdamped springs overshoot; very stiff springs jitter.
    penalty += 6.0 * max(0.0, 0.30 - g["spring_zeta"]) ** 2 * 10
    penalty += 1.5 * max(0.0, g["spring_omega_scale"] - 1.3) ** 2 * 10
    # Expression far from shipped reads as caricature / flat.
    penalty += 2.0 * (g["expression_intensity"] - 1.0) ** 2 * 10
    # Mild pull to defaults: evolution must earn its deviation.
    for gene, (default, lo, hi, _s, _d) in GENES.items():
        span = hi - lo
        penalty += 0.35 * ((g[gene] - default) / span) ** 2 * 10
    return round(penalty, 4)


def fitness(genome: dict[str, float], baseline: dict[str, float],
            visual_qa_pass_rate: float | None = None) -> float:
    """Shadow fitness: predicted Lane 1 quality score, minus
    smoothness penalty, plus a bounded Lane 2 pass-rate term."""
    score = quality_score(predict_means(genome, baseline))
    if score is None:
        score = 0.0
    value = score - smoothness_penalty(genome)
    if visual_qa_pass_rate is not None:
        rate = max(0.0, min(1.0, visual_qa_pass_rate))
        value += 5.0 * (rate - 0.9)  # -4.5..+0.5, bounded
    return round(value, 4)


def evolve_family(family: str, baseline: dict[str, float],
                  incumbent: dict[str, float], seed: int,
                  population: int = 24, generations: int = 12,
                  visual_qa_pass_rate: float | None = None
                  ) -> dict[str, Any]:
    """Seeded GA: elitism + tournament + uniform crossover + bounded
    gaussian mutation. Deterministic for a given seed/inputs."""
    rng = random.Random(f"pokebio-lane3:{seed}:{family}")
    population = max(4, min(MAX_POPULATION, population))
    generations = max(1, min(MAX_GENERATIONS, generations))
    incumbent = clamp_genome(incumbent)
    base_fit = fitness(incumbent, baseline, visual_qa_pass_rate)

    def random_genome() -> dict[str, float]:
        return clamp_genome({
            g: rng.gauss(default, sigma * 2.5)
            for g, (default, _lo, _hi, sigma, _d) in GENES.items()})

    pop = [incumbent] + [random_genome()
                         for _ in range(population - 1)]
    history = []
    best, best_fit = incumbent, base_fit
    for gen in range(generations):
        scored = sorted(
            ((fitness(g, baseline, visual_qa_pass_rate), g)
             for g in pop),
            key=lambda t: -t[0])
        if scored[0][0] > best_fit:
            best_fit, best = scored[0]
        history.append({
            "generation": gen,
            "best_fitness": scored[0][0],
            "mean_fitness": round(
                sum(s for s, _ in scored) / len(scored), 4)})
        elites = [g for _s, g in scored[:4]]

        def tournament() -> dict[str, float]:
            contenders = [rng.choice(scored)
                          for _ in range(min(3, len(scored)))]
            return max(contenders, key=lambda t: t[0])[1]

        children = list(elites)
        while len(children) < population:
            a, b = tournament(), tournament()
            child = {g: (a[g] if rng.random() < 0.5 else b[g])
                     for g in GENES}
            for gene, (_d, _lo, _hi, sigma, _desc) in GENES.items():
                if rng.random() < 0.35:
                    child[gene] += rng.gauss(0, sigma)
            children.append(clamp_genome(child))
        pop = children
    return {
        "family": family,
        "baseline_fitness": base_fit,
        "best_fitness": best_fit,
        "fitness_gain": round(best_fit - base_fit, 4),
        "best_genome": clamp_genome(best),
        "incumbent_genome": incumbent,
        "history": history,
        "population": population,
        "generations": generations,
        "seed": seed,
    }


class ParamEvolutionStore:
    """Evolution runs, governed candidates, approved overlay.

    Volume-backed JSON beside Lane 1 aggregates. Candidates mirror
    Lane 1 format (kind/status/approved/applied) so the Observatory
    renders both lanes uniformly. Approval is Stephen's action via
    the API; no code path here self-approves or auto-applies.
    """

    def __init__(self, path: Path | None = None) -> None:
        if path is None:
            base = os.environ.get("POKEBIO_STATE_DIR", "/state")
            path = Path(base) / "telemetry" / "param_evolution.json"
        self.path = path
        self._lock = threading.Lock()
        self._data: dict[str, Any] | None = None

    def _load(self) -> dict[str, Any]:
        if self._data is not None:
            return self._data
        try:
            data = json.loads(self.path.read_text())
            if not isinstance(data, dict) or "candidates" not in data:
                raise ValueError("bad shape")
        except Exception:
            data = {"version": 1, "runs": [], "candidates": {},
                    "overlay": {}, "overlay_version": 0,
                    "updated_at": None}
        self._data = data
        return data

    def _save(self) -> None:
        data = self._data
        assert data is not None
        data["updated_at"] = time.time()
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(json.dumps(data, separators=(",", ":")))
            tmp.replace(self.path)
        except Exception:
            pass  # local dev without Volume: serve from memory

    def overlay_genome(self, family: str) -> dict[str, float]:
        with self._lock:
            entry = self._load()["overlay"].get(family)
            return clamp_genome(entry["genome"]) if entry \
                else default_genome()

    def run_evolution(self, summary: dict[str, Any], seed: int = 42,
                      population: int = 24, generations: int = 12,
                      families: list[str] | None = None,
                      visual_qa_pass_rate: float | None = None,
                      label: str = "manual") -> dict[str, Any]:
        telemetry = family_telemetry(summary)
        targets = [f for f in (families or FAMILIES) if f in FAMILIES]
        with self._lock:
            data = self._load()
            results = []
            new_candidates = []
            for family in targets:
                slot = telemetry.get(family)
                baseline = slot["means"] if slot and slot["means"] \
                    else dict(PRIOR_BASELINES[family])
                source = "telemetry" if slot and slot["means"] \
                    else "prior"
                samples = slot["samples"] if slot else 0
                incumbent_entry = data["overlay"].get(family)
                incumbent = clamp_genome(incumbent_entry["genome"]) \
                    if incumbent_entry else default_genome()
                result = evolve_family(
                    family, baseline, incumbent, seed,
                    population, generations, visual_qa_pass_rate)
                result["baseline_source"] = source
                result["telemetry_samples"] = samples
                result["baseline_means"] = {
                    m: round(v, 4) for m, v in baseline.items()}
                results.append(result)
                if result["fitness_gain"] >= MIN_FITNESS_GAIN:
                    cand = self._record_candidate(
                        data, result, samples, source)
                    if cand:
                        new_candidates.append(cand["id"])
            run = {"id": f"run-{int(time.time())}-{seed}",
                   "label": label, "seed": seed,
                   "population": population,
                   "generations": generations,
                   "visual_qa_pass_rate": visual_qa_pass_rate,
                   "at": time.time(),
                   "families": [{k: r[k] for k in (
                       "family", "baseline_fitness", "best_fitness",
                       "fitness_gain", "baseline_source",
                       "telemetry_samples")} for r in results],
                   "candidates_created": new_candidates}
            data["runs"] = (data["runs"] + [run])[-MAX_RUNS_KEPT:]
            data["last_results"] = results
            self._save()
            return {"run": run, "results": results,
                    "candidates_created": new_candidates,
                    "label": "shadow proxy fitness, not visual truth; "
                             "nothing applied"}

    def _record_candidate(self, data: dict[str, Any],
                          result: dict[str, Any], samples: int,
                          source: str) -> dict[str, Any] | None:
        if len(data["candidates"]) >= MAX_CANDIDATES:
            return None
        family = result["family"]
        genome = result["best_genome"]
        digest = int(hashlib.sha256(
            json.dumps(genome, sort_keys=True).encode()
        ).hexdigest()[:8], 16) % 10**8
        cid = f"{family}:parameter_set:{digest:08d}"
        existing = data["candidates"].get(cid)
        if existing and existing["status"] in (
                "approved", "rejected", "ready_for_approval"):
            return existing
        cand = existing or {
            "id": cid, "species": family, "family": family,
            "state": "all", "kind": "parameter_set",
            "metric": "shadow_fitness", "approved": False,
            "applied": False, "first_seen": time.time(),
            "evidence_runs": 0}
        cand.update({
            "genome": genome,
            "genome_version": GENOME_VERSION,
            "baseline_fitness": result["baseline_fitness"],
            "fitness": result["best_fitness"],
            "fitness_gain": result["fitness_gain"],
            "baseline_source": source,
            "telemetry_samples": samples,
            "evidence_runs": cand.get("evidence_runs", 0) + 1,
            "last_seen": time.time(),
            # Ready only with real telemetry evidence behind it;
            # prior-baseline candidates keep collecting.
            "status": ("ready_for_approval"
                       if samples >= MIN_TELEMETRY_SAMPLES
                       else "collecting_evidence"),
        })
        data["candidates"][cid] = cand
        return cand

    def decide_candidate(self, candidate_id: str,
                         approve: bool) -> dict[str, Any] | None:
        """Stephen's promotion decision. Approve -> versioned overlay
        (reversible via revert_overlay). Never called internally."""
        with self._lock:
            data = self._load()
            cand = data["candidates"].get(candidate_id)
            if cand is None:
                return None
            if cand["status"] in ("approved", "rejected"):
                return {"candidate": cand, "changed": False,
                        "note": f"already {cand['status']}"}
            if approve:
                data["overlay_version"] = \
                    int(data.get("overlay_version", 0)) + 1
                data["overlay"][cand["family"]] = {
                    "genome": clamp_genome(cand["genome"]),
                    "candidate_id": candidate_id,
                    "version": data["overlay_version"],
                    "approved_at": time.time()}
                cand["status"] = "approved"
                cand["approved"] = True
                cand["applied"] = True
            else:
                cand["status"] = "rejected"
                cand["approved"] = False
                cand["applied"] = False
            self._save()
            return {"candidate": cand, "changed": True,
                    "overlay_version": data["overlay_version"]}

    def revert_overlay(self, family: str) -> dict[str, Any]:
        with self._lock:
            data = self._load()
            removed = data["overlay"].pop(family, None)
            if removed:
                data["overlay_version"] = \
                    int(data.get("overlay_version", 0)) + 1
                cand = data["candidates"].get(removed["candidate_id"])
                if cand:
                    cand["applied"] = False
                    cand["status"] = "reverted"
                self._save()
            return {"family": family, "reverted": bool(removed),
                    "overlay_version": data["overlay_version"],
                    "genome": default_genome()}

    def status(self) -> dict[str, Any]:
        with self._lock:
            data = self._load()
            last = {r["family"]: r
                    for r in data.get("last_results", [])}
            families = []
            for family in FAMILIES:
                r = last.get(family)
                overlay = data["overlay"].get(family)
                families.append({
                    "family": family,
                    "overlay_applied": overlay is not None,
                    "overlay_version": overlay["version"]
                    if overlay else None,
                    "genome": clamp_genome(overlay["genome"])
                    if overlay else default_genome(),
                    "best_fitness": r["best_fitness"] if r else None,
                    "baseline_fitness":
                        r["baseline_fitness"] if r else None,
                    "fitness_gain": r["fitness_gain"] if r else None,
                    "baseline_source":
                        r["baseline_source"] if r else None,
                    "telemetry_samples":
                        r["telemetry_samples"] if r else 0,
                })
            cands = sorted(data["candidates"].values(),
                           key=lambda c: -c.get("fitness_gain", 0))
            return {
                "label": "shadow-evolved parameter sets; proxy "
                         "fitness, not visual truth; promotion "
                         "requires Stephen's approval",
                "genome_spec": genome_spec(),
                "families": families,
                "candidates": cands,
                "overlay": data["overlay"],
                "overlay_version": data["overlay_version"],
                "runs": data["runs"][-5:],
                "governance": {
                    "auto_apply": False,
                    "min_fitness_gain": MIN_FITNESS_GAIN,
                    "min_telemetry_samples": MIN_TELEMETRY_SAMPLES,
                    "promotion": "fitness evidence + Stephen approval",
                    "reversible": True,
                },
                "updated_at": data.get("updated_at"),
            }
