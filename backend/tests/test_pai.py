import pytest
from app.pai import experiments, research
from app.pai.core import AGENTS, EVAL_CRITERIA_HASH, PaiStore


def store(tmp_path):
    return PaiStore(tmp_path / "pai" / "memory.json")


def test_registry_permissions_and_governance(tmp_path):
    s = store(tmp_path)
    assert len(AGENTS) == 8
    eng = next(a for a in AGENTS if a["id"] == "engineering")
    assert "modify_code" in eng["cannot"] and "deploy" in eng["cannot"]
    st = s.status()
    assert st["eval_criteria_hash"] == EVAL_CRITERIA_HASH
    assert "Level 2" in st["autonomy_mode"]


def test_cycle_order_and_adopt_meaning(tmp_path):
    s = store(tmp_path)
    with pytest.raises(ValueError):
        s.cycle_advance(None, "propose")
    c = s.cycle_advance(None, "observe", "telemetry drift")
    for stage in ["diagnose", "research", "propose", "experiment",
                  "validate", "adopt", "monitor"]:
        c = s.cycle_advance(c["id"], stage)
    assert "adopts nothing" in c["log"][-2]["meaning"]


def test_proposer_validator_separation_and_criteria_immutable(tmp_path):
    s = store(tmp_path)
    with pytest.raises(ValueError):
        s.propose(agent="qa", kind="model_parameters", title="x")
    with pytest.raises(ValueError):
        s.propose(agent="modelling", kind="model_parameters", title="x",
                  payload={"eval_criteria": {"min_metric_improvement": 0}})
    p = s.propose(agent="modelling", kind="genetics", title="inheritance")
    assert p["approval_route"] == "stephen" and p["auto_adopt"] is False
    with pytest.raises(ValueError):
        s.qa_validate(p["id"], {"passed": True}, validator="modelling")
    p = s.qa_validate(p["id"], {"passed": True})
    assert p["qa"]["validator"] == "qa"
    p = s.decide(p["id"], "approved")
    assert p["status"] == "approved_pending_application"


def test_memory_and_evidence_queue_persist(tmp_path):
    s = store(tmp_path)
    s.remember("scientific", {"query": "electrocyte"})
    item = {"source": "openalex", "external_id": "W1", "title": "Fish"}
    assert s.queue_evidence([item])["added"] == 1
    assert s.queue_evidence([item])["added"] == 0  # dedupe
    s2 = store(tmp_path)  # reload from disk
    assert s2.memory("scientific")["scientific"][0]["query"] == "electrocyte"
    assert s2.evidence_queue()[0]["status"] == "proposed_evidence"


def test_experiment_deterministic_bounded_and_qa():
    a = experiments.run_experiment(candidate={"discharge_cost": 0.03})
    b = experiments.run_experiment(candidate={"discharge_cost": 0.03})
    assert a["experiment_id"] == b["experiment_id"]
    assert a["candidate_metrics"] == b["candidate_metrics"]
    assert a["combos"] == 243
    qa = experiments.qa_validate_experiment(a)
    assert qa["checks"]["discharge_monotonicity"]
    assert qa["checks"]["bounded_grid"]
    with pytest.raises(ValueError):
        experiments.qa_validate_experiment(a, validator="modelling")
    with pytest.raises(ValueError):
        experiments.run_experiment(organism="bulbasaur")
    with pytest.raises(ValueError):
        experiments.run_experiment(candidate={"discharge_cost": 5})


def test_research_ingest_labels_failure(monkeypatch):
    def boom(query, limit=5):
        raise OSError("offline")
    monkeypatch.setitem(research.SOURCES, "openalex", boom)
    monkeypatch.setitem(research.SOURCES, "europepmc", lambda q, limit=5: [
        research._item("europepmc", "1", "Electrocyte study", 2024,
                       "abstract text", "https://example.org")])
    monkeypatch.setitem(research.SOURCES, "pubmed", lambda q, limit=5: [])
    out = research.ingest("electrocyte")
    assert out["sources"]["openalex"]["ok"] is False
    assert len(out["items"]) == 1
    assert "proposed evidence only" in out["items"][0]["claim_label"]
