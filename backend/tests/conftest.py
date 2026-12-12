import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))


@pytest.fixture(autouse=True)
def _isolate_trait_registry():
    """Snapshot/restore the process-wide PPIL trait REGISTRY per test.

    The registry is a governed, mutable singleton by design (candidates
    register, promote, and then get expressed by the generator). Without
    isolation, emergent traits registered by one test leak into later
    tests and change seeded generation/encounter outcomes — observed
    2026-12-12: test_demo_five_pikachu_five_responses passed alone but
    failed in full-suite order. Snapshot before, restore after, so
    every test sees the registry state it started with.
    """
    try:
        from app.personality.models.trait_registry import REGISTRY
    except Exception:
        yield
        return
    snapshot = REGISTRY.to_dict()
    yield
    REGISTRY.load_dict(snapshot)
