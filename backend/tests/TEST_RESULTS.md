# POKÉBIO Backend Test Results

Run: `python -m pytest tests/ -q` (venv, Python 3.12) — 2026-12-10

## Result: 33 passed, 0 failed

| File | Tests | Status |
|---|---|---|
| `test_analogue.py` | 6 — spec §7.3 scoring formula, weight sum, Pikachu electric-eel functional similarity, Charmander flame = speculative, ranking order, unknown species | ✅ pass |
| `test_physiology.py` | 4 — 0..1 bounds over 200 ticks, energy conservation (residual < 1e-6), rest recovers fatigue, hot habitat raises thermal stress | ✅ pass |
| `test_behavior.py` | 6 — utility formula, hungry → seek_food, threat → instinct override, hysteresis tie-break, all 10 seed trees valid, invalid trees rejected | ✅ pass |
| `test_simulation.py` | 4 — same seed ⇒ identical metrics/states/events, different seed differs, population metrics, spec §13.4 example population | ✅ pass |
| `test_export.py` | 3 — ZIP contains all 15 §20.2 files, ZIP parses, all 10 benchmarks export | ✅ pass |
| `test_api.py` | 10 — health, 10 benchmarks, Pikachu profile, analogues, validation, 10 habitat presets, simulation determinism via HTTP, ZIP export download, AI status (live LLM off by default), 404 handling | ✅ pass |

## Notes

- Live PokéAPI verified during the run: `GET /api/v1/pokemon/pikachu` → 200, types `["electric"]`, height 0.4 m (via the sandbox egress proxy; the client passes the proxy explicitly and uses the system CA bundle — see `pokeapi_client.py`).
- One known environment quirk: Starlette's TestClient emits a deprecation warning about `httpx` (recommends `httpx2`); harmless, tests unaffected.
- Mesa is an optional dependency: the simulation falls back to a deterministic pure-Python scheduler when Mesa is not installed, with identical semantics. Mesa was not installed in this venv; determinism tests cover the fallback path.
