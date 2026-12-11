"""World Interpretation Engine (WorldForge component B).

POKÉBIO's rules map generated / semantic objects to environmental entities
with biological meaning. These properties are ASSIGNED BY POKÉBIO — they
are never assumed to exist in HunyuanWorld's output. A generated tree is
visually a tree; only the interpreter decides it is climbable, provides
shade/shelter, and is a potential nesting site.
"""
from __future__ import annotations

from typing import Any

from .models import EnvironmentalEntity

# category -> (properties, ecological_roles)
INTERPRETATION_RULES: dict[str, tuple[dict[str, Any], list[str]]] = {
    "tree": ({"climbable": True, "provides_shade": True, "provides_shelter": True,
              "potential_nesting_site": True, "food_source": False},
             ["habitat_structure", "cover", "nesting_resource"]),
    "grass": ({"climbable": False, "provides_shade": False, "provides_shelter": True,
               "potential_nesting_site": False, "food_source": True,
               "concealment": True},
              ["ground_cover", "concealment", "forage"]),
    "river": ({"climbable": False, "provides_shade": False, "provides_shelter": False,
               "potential_nesting_site": False, "freshwater": True,
               "aquatic_habitat": True},
              ["freshwater_resource", "aquatic_habitat", "movement_barrier"]),
    "pond": ({"climbable": False, "provides_shade": False, "provides_shelter": False,
              "potential_nesting_site": False, "freshwater": True,
              "aquatic_habitat": True},
             ["freshwater_resource", "aquatic_habitat"]),
    "waterfall": ({"climbable": False, "provides_shade": False, "provides_shelter": False,
                   "potential_nesting_site": False, "freshwater": True,
                   "oxygenated_water": True},
                  ["freshwater_resource", "aquatic_habitat"]),
    "rock": ({"climbable": True, "provides_shade": True, "provides_shelter": True,
              "potential_nesting_site": False, "basking_surface": True,
              "obstacle": True},
             ["shelter", "basking", "obstacle"]),
    "cave": ({"climbable": False, "provides_shade": True, "provides_shelter": True,
              "potential_nesting_site": True, "obstacle": False},
             ["shelter", "nesting_resource", "resting_site"]),
    "log": ({"climbable": True, "provides_shade": True, "provides_shelter": True,
             "potential_nesting_site": False, "insect_habitat": True},
            ["shelter", "insect_habitat", "forage"]),
    "burrow": ({"climbable": False, "provides_shade": True, "provides_shelter": True,
                "potential_nesting_site": True, "underground": True},
               ["shelter", "nesting_resource", "resting_site"]),
    "flower": ({"climbable": False, "provides_shade": False, "provides_shelter": False,
                "potential_nesting_site": False, "food_source": True,
                "pollination_resource": True},
               ["food", "pollination"]),
    "clearing": ({"climbable": False, "provides_shade": False, "provides_shelter": False,
                  "potential_nesting_site": False, "open_ground": True,
                  "territorial_display": True},
                 ["feeding", "movement", "territorial_display"]),
    "nest": ({"climbable": True, "provides_shade": True, "provides_shelter": True,
              "potential_nesting_site": True, "elevated": True},
             ["nesting_resource", "shelter"]),
}


def interpret_object(raw: dict[str, Any]) -> EnvironmentalEntity:
    """Interpret one generated object with POKÉBIO's rules.

    Spec §2B example: a large deciduous tree at [12.4, 0.0, 8.2] becomes
    an entity with climbable/shade/shelter/nesting properties and the
    roles habitat_structure / cover / nesting_resource.
    """
    category = str(raw.get("category", "unknown")).lower()
    props, roles = INTERPRETATION_RULES.get(
        category, ({"climbable": False, "provides_shade": False,
                    "provides_shelter": False, "potential_nesting_site": False},
                   ["unknown"]))
    position = [float(v) for v in raw.get("position", [0.0, 0.0, 0.0])]
    return EnvironmentalEntity(
        object_id=str(raw.get("object_id", f"obj_{category}")),
        category=category,
        subtype=str(raw.get("subtype", category)),
        position=position,
        properties=dict(props),
        ecological_roles=list(roles),
    )


def interpret_world(world) -> list[EnvironmentalEntity]:
    """(Re-)interpret every entity of a world with current POKÉBIO rules."""
    out = []
    for entity in world.entities:
        raw = {"object_id": entity.object_id, "category": entity.category,
               "subtype": entity.subtype, "position": entity.position}
        out.append(interpret_object(raw))
    return out
