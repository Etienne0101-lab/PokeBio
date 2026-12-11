import io
import zipfile
from app.services.export_service import build_organism_package, package_file_list
from app.services.organism_store import STORE

def test_zip_contains_all_spec_files():
    profile = STORE.get("pikachu")
    data = build_organism_package(profile)
    names = zipfile.ZipFile(io.BytesIO(data)).namelist()
    for expected in package_file_list():
        assert expected in names, expected

def test_zip_is_valid_and_parseable():
    profile = STORE.get("bulbasaur")
    data = build_organism_package(profile)
    zf = zipfile.ZipFile(io.BytesIO(data))
    import json
    org = json.loads(zf.read("organism.json"))
    assert org["pokemon"] == "bulbasaur"
    assert "canonical_data" in org
    assert "behavior_tree" in org

def test_all_benchmarks_export():
    for p in STORE.list():
        assert len(build_organism_package(p)) > 1000
