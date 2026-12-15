"""RSI Lane 3: parameter genome bounds, evolution determinism,
shadow-only governance (never auto-apply), overlay reversibility."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.telemetry.param_evolution import (  # noqa: E402
    FAMILIES, GENES, PRIOR_BASELINES, ParamEvolutionStore,
    clamp_genome, default_genome, evolve_family, fitness,
    predict_means, smoothness_penalty,
)


def test_genome_bounds_and_defaults():
    assert clamp_genome({}) == default_genome()
    wild = clamp_genome({g: 99.0 for g in GENES})
    for gene, (_d, lo, hi, _s, _desc) in GENES.items():
        assert lo <= wild[gene] <= hi
    bad = clamp_genome({"gait_amplitude_scale": "fast",
                        "spring_zeta": float("nan")})
    assert bad["gait_amplitude_scale"] == 1.0
    assert bad["spring_zeta"] == 0.35
    # defaults inside bounds (shipped constants are legal genomes)
    for gene, (d, lo, hi, _s, _desc) in GENES.items():
        assert lo <= d <= hi


def test_evolution_deterministic_and_bounded():
    a = evolve_family("avian", PRIOR_BASELINES["avian"],
                      default_genome(), seed=42)
    b = evolve_family("avian", PRIOR_BASELINES["avian"],
                      default_genome(), seed=42)
    assert a["best_genome"] == b["best_genome"]
    assert a["history"] == b["history"]
    assert a["best_fitness"] >= a["baseline_fitness"]
    for gene, (_d, lo, hi, _s, _desc) in GENES.items():
        assert lo <= a["best_genome"][gene] <= hi
    c = evolve_family("avian", PRIOR_BASELINES["avian"],
                      default_genome(), seed=7)
    assert c["best_genome"] != a["best_genome"]


def test_fitness_proxy_directions():
    base = dict(PRIOR_BASELINES["bipedal"])
    default = default_genome()
    # easing gait amplitude predicts less foot-slide
    gentler = {**default, "gait_amplitude_scale": 0.8}
    assert predict_means(gentler, base)["foot_slide"] \
        < predict_means(default, base)["foot_slide"]
    # longer blend predicts less snap
    smoother = {**default, "blend_time_scale": 1.5}
    assert predict_means(smoother, base)["snap"] \
        < predict_means(default, base)["snap"]
    # underdamped springs are penalised
    floppy = {**default, "spring_zeta": 0.15}
    assert smoothness_penalty(floppy) > smoothness_penalty(default)
    # visual QA term is bounded
    assert fitness(default, base, 1.0) - fitness(default, base, 0.0) <= 5.0


def test_shadow_run_candidates_never_auto_apply(tmp_path):
    store = ParamEvolutionStore(tmp_path / "evo.json")
    out = store.run_evolution({"species_rows": []}, seed=42,
                              label="test")
    assert out["run"]["families"]
    status = store.status()
    assert status["governance"]["auto_apply"] is False
    assert status["overlay"] == {}
    for cand in status["candidates"]:
        assert cand["approved"] is False
        assert cand["applied"] is False
        # no telemetry -> still collecting evidence, not ready
        assert cand["status"] == "collecting_evidence"
        assert cand["baseline_source"] == "prior"
    # incumbent for every family remains shipped defaults
    for row in status["families"]:
        assert row["overlay_applied"] is False
        assert row["genome"] == default_genome()


def test_approve_overlay_and_revert(tmp_path):
    store = ParamEvolutionStore(tmp_path / "evo.json")
    store.run_evolution({"species_rows": []}, seed=42,
                        families=["bipedal"], label="test")
    cands = store.status()["candidates"]
    assert cands, "expected a candidate from prior-baseline run"
    cand = cands[0]
    result = store.decide_candidate(cand["id"], approve=True)
    assert result["changed"] is True
    assert store.overlay_genome("bipedal") == cand["genome"]
    # double decision is a no-op
    again = store.decide_candidate(cand["id"], approve=True)
    assert again["changed"] is False
    reverted = store.revert_overlay("bipedal")
    assert reverted["reverted"] is True
    assert store.overlay_genome("bipedal") == default_genome()


def test_reject_and_unknown(tmp_path):
    store = ParamEvolutionStore(tmp_path / "evo.json")
    store.run_evolution({"species_rows": []}, seed=42,
                        families=["avian"], label="test")
    cand = store.status()["candidates"][0]
    store.decide_candidate(cand["id"], approve=False)
    assert store.overlay_genome("avian") == default_genome()
    assert store.decide_candidate("nope:parameter_set:0", True) is None


def test_telemetry_evidence_makes_ready(tmp_path):
    store = ParamEvolutionStore(tmp_path / "evo.json")
    rows = [{"species": "pikachu", "states": {"walk": {
        "samples": 500,
        "means": {"foot_slide": 0.4, "snap": 0.6,
                  "ground_error": 0.05, "frame_ms": 20.0}}}}]
    store.run_evolution({"species_rows": rows}, seed=42,
                        families=["bipedal"], label="test")
    cand = store.status()["candidates"][0]
    assert cand["baseline_source"] == "telemetry"
    assert cand["status"] == "ready_for_approval"
    assert cand["approved"] is False and cand["applied"] is False


def test_all_families_covered():
    assert len(FAMILIES) == 10
    assert set(PRIOR_BASELINES) == set(FAMILIES)
