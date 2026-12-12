"""Evolution stages and pre-evolutions (M3 Part B, stages.py).

Stage metadata for one species inside its chain: stage index,
pre-evolution (the species it evolved from, if any), whether it
is a baby Pokémon (is_baby from pokemon-species), whether it is
a final stage, and the restrictions that follow. A baby Pokémon
CAN evolve forward (Pichu -> Pikachu); the baby restriction is
on BREEDING (M1 canonical rules), not on evolving. No species
evolves backward, and no canonical evolution creates a
Darwinian species.
"""
from __future__ import annotations

from typing import Any

from .chains import chain_species, get_chain


def _find_node(node: dict[str, Any], species: str) -> dict[str, Any] | None:
    if node["species"] == species:
        return node
    for edge in node["evolves_to"]:
        found = _find_node(edge["node"], species)
        if found is not None:
            return found
    return None


def _find_parent(node: dict[str, Any], species: str) -> dict[str, Any] | None:
    for edge in node["evolves_to"]:
        if edge["to_species"] == species:
            return node
        found = _find_parent(edge["node"], species)
        if found is not None:
            return found
    return None


def stage_for(species: str) -> dict[str, Any] | None:
    """Stage metadata for one species, or None when its chain is
    unknown."""
    chain = get_chain(species)
    if chain is None:
        return None
    species = species.lower()
    node = _find_node(chain["root"], species)
    if node is None:
        return None
    parent = _find_parent(chain["root"], species)
    all_species = chain_species(chain)
    stage = node["stage_index"]
    label = ("baby" if node["is_baby"] else
             "base" if stage == 0 else f"stage_{stage}")
    restrictions: list[str] = []
    if node["is_baby"]:
        restrictions.append(
            "baby Pokemon cannot breed (M1 canonical rule); "
            "evolving forward is allowed")
    if not node["evolves_to"]:
        restrictions.append("final stage — no canonical evolution")
    return {
        "species": species,
        "national_dex_number": node.get("national_dex_number"),
        "generation_1": node.get("generation_1", False),
        "chain_id": chain["chain_id"],
        "stage_index": stage,
        "stage_label": label,
        "is_baby": node["is_baby"],
        "is_final": not node["evolves_to"],
        "pre_evolution": parent["species"] if parent else None,
        "pre_evolution_is_baby": bool(parent["is_baby"]) if parent else False,
        "evolves_to": [e["to_species"] for e in node["evolves_to"]],
        "chain_species": all_species,
        "restrictions": restrictions,
        "classification": "canonical_fictional_data"}


def chain_stages(species: str) -> list[dict[str, Any]]:
    """Stage metadata for every species in the chain."""
    chain = get_chain(species)
    if chain is None:
        return []
    out: list[dict[str, Any]] = []
    for sp in chain_species(chain):
        meta = stage_for(sp)
        if meta is not None:
            out.append(meta)
    return out
