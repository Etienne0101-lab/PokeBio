import pytest

from app.pasn.core import (INCUBATION_SOURCES, PasnStore,
                           incubation_requirement, lifecycle_stage)


def store(tmp_path):
    return PasnStore(tmp_path / "pasn" / "state.json")


def test_assessment_safeguards(tmp_path):
    a = store(tmp_path).assessment()
    assert a["population"] > 0 and a["assessments"]
    assert a["safeguards"]["forced_extraction"] is False
    assert a["safeguards"]["min_viable_wild"] >= 1
    for c in a["candidates"]:
        assert c["reasons"] and c["population"] > 24


def test_mutual_adoption_and_no_duplicate_identity(tmp_path):
    s = store(tmp_path)
    s.sanctuary("p", "grassland")
    # Sociable context + prior interaction + suitable habitat.
    accepted = None
    for i in range(30):
        r = s.adopt("p", f"eevee-{i}", "eevee",
                    {"energy": 0.95, "stress": 0.0}, interactions=5)
        if r["outcome"] == "accept":
            accepted = r
            break
        assert r["outcome"] in ("approach_cautiously",
                                "require_more_interaction", "decline")
    assert accepted and accepted["adoption"]["status"] == "adopted"
    with pytest.raises(ValueError):
        s.adopt("p", accepted["organism_id"], "eevee", {}, 5)
    out = s.return_to_conservation("p", accepted["organism_id"])
    assert out["status"] == "returned_to_conservation"


def test_adoption_refusal_possible(tmp_path):
    s = store(tmp_path)
    outcomes = {s.adopt("p", f"org-{i}", "eevee",
                        {"energy": 0.1, "stress": 0.95,
                         "sleep_state": "asleep"}, interactions=0)["outcome"]
                for i in range(20)}
    assert outcomes - {"accept"}


def test_egg_incubation_sources_and_hatch(tmp_path):
    s = store(tmp_path)
    egg = s.create_egg("p", "bulbasaur", parents=["a", "b"])
    assert egg["required_steps"] == incubation_requirement("bulbasaur")
    with pytest.raises(ValueError):
        s.hatch(egg["egg_id"])
    for src in INCUBATION_SOURCES:
        r = s.incubate(egg["egg_id"], 2000, src,
                       environment=egg["environment_preference"],
                       incubator_quality=1.0)
    assert r["progress_fraction"] == 1.0 and r["stage"] == "ready_to_hatch"
    hatched = s.hatch(egg["egg_id"])
    ind = hatched["individual"]
    assert ind["lifecycle_stage"] == "newborn" and ind["parents"] == ["a", "b"]
    assert ind["traits"]
    with pytest.raises(ValueError):
        s.hatch(egg["egg_id"])
    grown = s.advance_lifecycle(ind["organism_id"], 5000)
    assert grown["lifecycle_stage"] == "adult"
    assert lifecycle_stage(0, "bulbasaur") == "newborn"


def test_sanctuary_package_and_sync_conflict(tmp_path):
    s = store(tmp_path)
    egg = s.create_egg("p", "squirtle")
    s.incubate(egg["egg_id"], 20000, "exploration")
    oid = s.hatch(egg["egg_id"])["individual"]["organism_id"]
    pkg = s.sanctuary_package("p")
    assert pkg["identity_policy"] == "same_individual_no_duplication"
    assert pkg["residents"][0]["organism_id"] == oid
    assert pkg["residents"][0]["model_policy"] == "url_only_never_bundled"
    html_doc = s.sanctuary_html("p")
    assert "PokeBio Sanctuary" in html_doc and oid in html_doc
    ev = [{"kind": "explore", "at": 1, "organism_id": oid},
          {"kind": "explore", "at": 1, "organism_id": oid},
          {"kind": "feed", "at": 2, "organism_id": "not-a-resident"}]
    out = s.sync("p", client_version=999, events=ev)
    assert out["accepted_events"] == 1 and out["conflict"] is True
    assert out["snapshot"]["residents"][0]["organism_id"] == oid


def test_network_and_status(tmp_path):
    s = store(tmp_path)
    s.create_egg("p", "eevee")
    net = s.network()
    assert net["eggs_incubating"] == 1
    assert s.status()["system"] == "PASN"
