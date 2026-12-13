"""Navigation: navmesh extraction, locomotion pathfinding, API."""
import numpy as np
import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.navigation.build import build_navmesh
from app.navigation.mesh import NavMesh, load_navmesh
from app.navigation.pathfind import find_path

client = TestClient(app)


def _fixture_layers():
    """Synthetic terrain: flat green plain, blue pond strip, steep wall.

    Scene coords span x/z in [-10, 10], y up; build scales to 240 m.
    """
    n = 41
    xs = np.linspace(-10, 10, n)
    verts, colors, idx = [], [], []
    for iz, z in enumerate(xs):
        for ix, x in enumerate(xs):
            y = 0.0
            if x > 6:  # steep eastern wall
                y = (x - 6) * 2.0
            verts.append([x, y, z])
            if -2 < x < 0:  # pond strip, blue
                colors.append([0.1, 0.3, 0.9])
            else:
                colors.append([0.2, 0.7, 0.2])
    for iz in range(n - 1):
        for ix in range(n - 1):
            a = iz * n + ix
            idx.append([a, a + n, a + 1])
            idx.append([a + 1, a + n, a + n + 1])
    return [{"name": "terrain", "positions": np.array(verts),
             "colors": np.array(colors),
             "indices": np.array(idx, dtype=np.uint32)}]


@pytest.fixture(scope="module")
def fixture_mesh():
    artifact = build_navmesh(_fixture_layers(), biome="fixture",
                             grid_n=64, source_name="synthetic")
    return NavMesh(artifact), artifact


def test_fixture_extraction(fixture_mesh):
    mesh, artifact = fixture_mesh
    stats = artifact["stats"]
    assert stats["walkable_cells"] > 0
    assert stats["water_cells"] > 0
    assert stats["largest_component_cells"] > 100
    assert artifact["transform"]["scale"] == pytest.approx(12.0)
    assert "offset" in artifact["transform"]
    assert "axis" in artifact["transform"]
    kinds = {p["kind"] for p in artifact["interaction_points"]}
    assert {"spawn", "food", "rest"} <= kinds


def test_fixture_path_and_locomotion(fixture_mesh):
    mesh, _ = fixture_mesh
    # West plain to east plain: walk must detour around/through pond
    # shore or fail honestly; fly goes straight over.
    walk = find_path(mesh, (-80, 0), (40, 0), "walk")
    fly = find_path(mesh, (-80, 0), (40, 0), "fly")
    assert fly["found"] and fly["length_m"] == pytest.approx(120, abs=5)
    if walk["found"]:
        assert walk["length_m"] >= fly["length_m"]
    # Wall at x>72 sim metres: climb reaches higher than walk allows.
    climb = find_path(mesh, (40, 0), (110, 0), "climb")
    assert climb["found"]
    # Aquatic family resolves to swim; plant is rooted/unknown profile.
    swim = find_path(mesh, (-12, -40), (-12, 40), "aquatic")
    assert swim["profile"] == "swim"
    assert not find_path(mesh, (0, 0), (10, 0), "plant")["found"]
    assert not find_path(mesh, (0, 0), (10, 0), "teleport")["found"]


def test_height_sampling_consistency(fixture_mesh):
    mesh, _ = fixture_mesh
    # Flat plain at scene y=0 -> sim y = (0 - min_y) * scale = 0.
    assert mesh.height_at(-80, 0) == pytest.approx(0.0, abs=1.0)
    # Wall rises to the east.
    assert mesh.height_at(110, 0) > mesh.height_at(40, 0) + 10
    info = mesh.cell_info(-80, 0)
    assert "walkable" in info["flags"]


def test_real_grassland_artifact():
    mesh = load_navmesh("grassland")
    assert mesh is not None, "grassland navmesh artifact missing"
    assert mesh.world_id == "hw-24dbc464315e"
    assert mesh.stats["walkable_cells"] > 500
    assert mesh.stats["largest_component_cells"] > 200
    transform = mesh.artifact["transform"]
    assert transform["scale"] > 0 and len(transform["offset"]) == 3
    assert mesh.artifact["bounds"]["max_x"] == 120.0
    spawns = [p for p in mesh.interaction_points if p["kind"] == "spawn"]
    foods = [p for p in mesh.interaction_points if p["kind"] == "food"]
    assert spawns and foods
    path = find_path(mesh, (spawns[0]["x"], spawns[0]["z"]),
                     (foods[0]["x"], foods[0]["z"]), "walk")
    assert path["found"], path.get("reason")
    assert path["length_m"] > 0
    fly = find_path(mesh, (-100, -100), (100, 100), "avian")
    assert fly["found"] and fly["profile"] == "fly"


def test_navigation_api():
    index = client.get("/api/v1/navigation")
    assert index.status_code == 200
    assert "grassland" in index.json()["available_biomes"]

    summary = client.get("/api/v1/navigation/mesh",
                         params={"summary_only": True})
    assert summary.status_code == 200
    body = summary.json()
    assert body["biome"] == "grassland"
    assert body["transform"]["scale"] > 0
    assert body["stats"]["walkable_cells"] > 0

    full = client.get("/api/v1/navigation/mesh")
    assert full.status_code == 200
    assert "heights_f32_b64" in full.json()["arrays"]

    mesh = load_navmesh("grassland")
    spawn = next(p for p in mesh.interaction_points
                 if p["kind"] == "spawn")
    food = next(p for p in mesh.interaction_points if p["kind"] == "food")
    path = client.get("/api/v1/navigation/path", params={
        "from": f"{spawn['x']},{spawn['z']}",
        "to": f"{food['x']},{food['z']}", "locomotion": "walk"})
    assert path.status_code == 200
    assert path.json()["found"]

    heights = client.post("/api/v1/navigation/height", json={
        "points": [[spawn["x"], spawn["z"]], [0, 0]]})
    assert heights.status_code == 200
    samples = heights.json()["samples"]
    assert len(samples) == 2
    assert samples[0]["height_m"] == pytest.approx(spawn["y"], abs=2.0)

    missing = client.get("/api/v1/navigation/mesh",
                         params={"biome": "volcanic"})
    assert missing.status_code == 404
    bad = client.get("/api/v1/navigation/path",
                     params={"from": "nowhere", "to": "1,2"})
    assert bad.status_code == 422
