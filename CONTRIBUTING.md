# Contributing to POKÉBIO

1. Fork, branch, and open a PR against `main`.
2. Keep canonical Pokémon data and biological interpretation separate —
   every interpreted field needs provenance + a confidence classification
   (`direct` / `functional` / `speculative`).
3. No fabricated performance claims: physiology/behavior figures are
   analytical models; label speculative mechanisms as such.
4. Add/extend tests in `backend/tests/` for any engine change; run
   `python -m pytest backend/tests -q` and `npm run build` in `frontend/`.
5. Do not commit secrets, `.env` files, or Pokémon artwork. Sprites are
   referenced by PokéAPI URL only.
6. Deterministic simulations: any change to the simulation tick pipeline
   must keep same-seed ⇒ same-result (see `test_simulation.py`).
