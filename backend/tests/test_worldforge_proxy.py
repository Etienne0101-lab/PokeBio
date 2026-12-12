"""WorldForge generated-world proxy: same-origin, Range, honest errors."""
import httpx
from fastapi.testclient import TestClient

from app.main import app
from app.routers import worldforge_proxy

client = TestClient(app)
BASE = "/api/v1/worldforge/generated"


def _mock(handler):
    worldforge_proxy._transport = httpx.MockTransport(handler)


def teardown_function():
    worldforge_proxy._transport = None


def test_health_proxied_with_provenance():
    _mock(lambda req: httpx.Response(
        200, json={"ok": True, "provider": "hunyuanworld"}))
    r = client.get(f"{BASE}/health")
    assert r.status_code == 200
    assert r.json()["ok"] is True
    assert r.json()["proxy"] == "pokebio-backend"


def test_world_metadata_asset_urls_rewritten_to_proxy():
    def handler(req):
        assert req.url.path == "/worlds/hw-1"
        return httpx.Response(200, json={
            "world_id": "hw-1",
            "assets": {"panorama": "/worlds/hw-1/assets/panorama.png",
                       "mesh": "/worlds/hw-1/assets/scene.glb"}})
    _mock(handler)
    r = client.get(f"{BASE}/worlds/hw-1")
    assert r.status_code == 200
    assert r.json()["assets"]["mesh"] == \
        f"{BASE}/worlds/hw-1/assets/scene.glb"


def test_asset_range_passthrough():
    def handler(req):
        assert req.headers.get("range") == "bytes=0-3"

        async def body():
            yield b"glTF"
        return httpx.Response(
            206, content=body(),
            headers={"content-range": "bytes 0-3/100",
                     "content-type": "model/gltf-binary"})
    _mock(handler)
    r = client.get(f"{BASE}/worlds/hw-1/assets/scene.glb",
                   headers={"Range": "bytes=0-3"})
    assert r.status_code == 206
    assert r.content == b"glTF"
    assert r.headers["content-range"] == "bytes 0-3/100"


def test_upstream_404_passes_through():
    _mock(lambda req: httpx.Response(404, json={"detail": "world not found"}))
    r = client.get(f"{BASE}/worlds/hw-nope")
    assert r.status_code == 404
    assert r.json()["detail"] == "world not found"


def test_transport_failure_is_502():
    def handler(req):
        raise httpx.ConnectError("boom", request=req)
    _mock(handler)
    r = client.get(f"{BASE}/health")
    assert r.status_code == 502
    assert "unreachable" in r.json()["detail"]


def test_worlds_list_honest_when_upstream_has_none():
    _mock(lambda req: httpx.Response(404, json={"detail": "Not Found"}))
    r = client.get(f"{BASE}/worlds")
    assert r.status_code == 200
    assert r.json()["list_supported"] is False
    assert r.json()["worlds"]


def test_bad_segment_rejected():
    r = client.get(f"{BASE}/worlds/..%2Fsecret")
    assert r.status_code in (400, 404)
