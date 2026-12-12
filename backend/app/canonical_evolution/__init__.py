"""POKÉBIO Evolutionary Intelligence — Milestone 3 Part B:
canonical individual evolution for all Pokémon, including
pre-evolutions and evolutionary stages.

Sibling of backend/app/evolution/ that depends on it (and on
the cached PokéAPI client) — never the reverse, and never on
backend/app/population/: canonical evolution interacts with
the population layer only through shared organism identity.
Chains are canonical_fictional_data, distinct from biological
interpretation (direct / functional / speculative). A canonical
evolution never creates a Darwinian species; an emergent
variant never enters a canonical chain. Eligibility guards
cannot be bypassed (422 on ineligible); evolution is triggered
through the lifecycle (mature stage + trigger), never by a
scheduler. No GPL-licensed code or dependencies are imported
here: the GPL-licensed population-genetics engines stay
external-service-only behind the provider boundary (their names
are deliberately not written in this package, so the
no-GPL-import scan cannot trip on prose).
"""
