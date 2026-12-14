"""RSI Lane 1: motion telemetry scoring, bounds, candidate governance."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.telemetry.motion_quality import (  # noqa: E402
    MotionQualityStore, quality_score, validate_batch,
)


def _batch(species="pikachu", state="walk", samples=100, **means):
    base = {"foot_slide": 0.05, "ground_error": 0.02, "ground_bias": 0.01,
            "rom_violations": 0.0, "snap": 0.05, "frame_ms": 16.0}
    base.update(means)
    return {"source": "viewer", "entries": [
        {"species": species, "state": state, "samples": samples,
         "means": base}]}


def test_score_perfect_and_worst():
    assert quality_score({"foot_slide": 0, "ground_error": 0}) == 100.0
    assert quality_score({"foot_slide": 9, "ground_error": 9}) == 0.0
    assert quality_score({}) is None
    # frame_ms at 60fps = no penalty; renormalised weights
    assert quality_score({"frame_ms": 16.7}) == 100.0
    mid = quality_score({"foot_slide": 0.25})  # half of 0.5 scale
    assert mid == 50.0


def test_validate_bounds():
    entries, err = validate_batch(_batch())
    assert not err and len(entries) == 1
    for bad in [
        {"entries": []},
        {"entries": [{"species": "Bad Species!", "state": "walk",
                      "samples": 1, "means": {"snap": 0.1}}]},
        {"entries": [{"species": "pikachu", "state": "moonwalk",
                      "samples": 1, "means": {"snap": 0.1}}]},
        {"entries": [{"species": "pikachu", "state": "walk",
                      "samples": 0, "means": {"snap": 0.1}}]},
        {"entries": [{"species": "pikachu", "state": "walk",
                      "samples": 1, "means": {"snap": 999}}]},
        {"entries": [{"species": "pikachu", "state": "walk",
                      "samples": 1, "means": {"evil": 0.1}}]},
        {"source": "nope", "entries": [
            {"species": "pikachu", "state": "walk", "samples": 1,
             "means": {"snap": 0.1}}]},
        {"entries": [{"species": "pikachu", "state": "walk",
                      "samples": 1, "means": {"snap": 0.1}}] * 65},
    ]:
        entries, err = validate_batch(bad)
        assert err and not entries, bad


def test_aggregation_and_summary(tmp_path):
    store = MotionQualityStore(tmp_path / "mq.json")
    for _ in range(2):
        entries, err = validate_batch(_batch())
        assert not err
        store.ingest(entries)
    entries, _ = validate_batch(_batch(
        species="pidgeotto", state="idle", wing_error=0.6,
        ground_error=0.2, ground_bias=0.18))
    store.ingest(entries)
    summary = store.summary()
    assert summary["species_tracked"] == 2
    assert summary["worst_offenders"][0]["species"] == "pidgeotto"
    pika = store.species_view("pikachu")
    assert pika["states"]["walk"]["samples"] == 200
    assert pika["states"]["walk"]["score"] > 90
    assert store.species_view("mew") is None
    # persisted + reloadable
    store2 = MotionQualityStore(tmp_path / "mq.json")
    assert store2.summary()["species_tracked"] == 2


def test_candidate_governance_never_auto_applies(tmp_path):
    store = MotionQualityStore(tmp_path / "mq.json")
    # One breaching batch: collecting only.
    entries, _ = validate_batch(_batch(
        species="sandshrew", state="idle", samples=50,
        overlay_error=0.4, ground_error=0.2, ground_bias=-0.15))
    store.ingest(entries)
    cands = store.summary()["candidates"]
    assert cands and all(c["status"] == "collecting_evidence"
                         for c in cands)
    # Repeated evidence: ready for approval, still not approved/applied.
    for _ in range(3):
        entries, _ = validate_batch(_batch(
            species="sandshrew", state="idle", samples=100,
            overlay_error=0.4, ground_error=0.2, ground_bias=-0.15))
        store.ingest(entries)
    cands = {c["kind"]: c for c in store.summary()["candidates"]}
    assert cands["eye_line_shift"]["status"] == "ready_for_approval"
    assert cands["grounding_offset"]["suggested_delta"] > 0  # lift up
    assert all(c["approved"] is False and c["applied"] is False
               for c in cands.values())
    gov = store.summary()["candidate_governance"]
    assert gov["auto_apply"] is False


def test_species_cap(tmp_path):
    store = MotionQualityStore(tmp_path / "mq.json")
    entries = []
    for i in range(230):
        e, err = validate_batch(_batch(species=f"sp{i}"))
        assert not err
        entries += e
    result = store.ingest(entries[:64])
    for chunk_start in range(64, len(entries), 64):
        result = store.ingest(entries[chunk_start:chunk_start + 64])
    assert store.summary()["species_tracked"] <= 220
    assert result["dropped"] >= 0
