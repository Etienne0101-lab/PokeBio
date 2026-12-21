"""Reproductive Compatibility Engine (Milestone 1, Engine A).

Determines whether two organisms can reproduce, and — inside the
simulation — which mate an organism autonomously chooses. Every
decision is a deterministic rule plus seeded RNG. No AI decides
pairings; no scheduler or UI timer triggers breeding: breeding only
happens when the autopoiesis lifecycle's reproduce guard fires, and
the user-initiated /breed endpoint passes through these same guards
(an override can never force an incompatible or immature pairing).

Mating systems are distinct models, not interchangeable labels:
each one constrains partner count and competition differently.

Utility (spec §9.2, same formula as the behavior engine):
    U = Need x Relevance x Opportunity x Preference x Context
        - Cost - Risk
"""
from __future__ import annotations

import random
from typing import Any, Optional

from ..models import PhysiologyParams
from .canonical import get_breeding_rules
from .models import CompatibilityResult, MateScore, OrganismDescriptor
from .seed_data import get_species_row

# Hard guards (analytical, documented in docs/EVOLUTION_M1.md).
MIN_ENERGY_TO_BREED = 0.5
MAX_INJURY_TO_BREED = 0.5
MIN_DRIVE_TO_BREED = 0.5
MATE_SEARCH_RADIUS = 25.0
MIN_MATE_UTILITY = 0.10
# Policy-genome distance below this is flagged as an inbreeding risk
# (same lineage / parent-child). It lowers the score; it hard-blocks
# only for direct parent/offspring pairs.
INBREEDING_DISTANCE = 0.05

MATING_SYSTEMS: dict[str, dict[str, Any]] = {
    "monogamy": {"partners_per_season": 1, "pair_bond": True,
                 "description": "One partner per breeding season; pair bond persists."},
    "polygyny": {"partners_per_season": 5, "pair_bond": False,
                 "description": "One male mates with several females; male-male competition."},
    "polyandry": {"partners_per_season": 5, "pair_bond": False,
                  "description": "One female mates with several males."},
    "promiscuity": {"partners_per_season": 10, "pair_bond": False,
                    "description": "Multiple partners; no pair bond."},
    "asexual": {"partners_per_season": 0, "pair_bond": False,
                "description": "No partner: budding / fission. Offspring genome = parent + mutations."},
    "hermaphroditic": {"partners_per_season": 2, "pair_bond": False,
                       "description": "Each individual can act as either sex; role negotiated per pairing."},
    "sequential_hermaphroditism": {"partners_per_season": 2, "pair_bond": False,
                                   "description": "Sex role changes with age/size; role is a function of life stage."},
    "parthenogenesis": {"partners_per_season": 0, "pair_bond": False,
                        "description": "Unfertilised offspring from one parent; genome = parent + mutations."},
}


def universal_breeder_species(rules: Optional[dict[str, Any]] = None) -> set[str]:
    """Canonical-layer data: species that can breed with any breedable
    partner. Base engine reads this set; it never names a species."""
    rules = rules or get_breeding_rules()["rules"]
    return {str(x).lower() for x in
            (rules.get("ditto_compatibility") or {}).get(
                "universal_breeder_species", [])}


def mating_system_for(species: str) -> str:
    row = get_species_row(species)
    return row.mating_system if row else "promiscuity"


def _egg_groups_compatible(a_groups: list[str], b_groups: list[str],
                           a_species: str, b_species: str) -> tuple[bool, str]:
    """Canonical egg-group compatibility (game fact, not biology)."""
    if a_species == b_species:
        return True, "same species"
    shared = set(a_groups) & set(b_groups)
    if shared:
        return True, f"shared egg group(s): {', '.join(sorted(shared))}"
    return False, "no shared egg group"


def check_compatibility(a: OrganismDescriptor, b: OrganismDescriptor,
                        egg_groups_a: Optional[list[str]] = None,
                        egg_groups_b: Optional[list[str]] = None,
                        rules: Optional[dict[str, Any]] = None) -> CompatibilityResult:
    """Compatibility check. Returns reasons for every verdict — a
    rejection always names its block(s), so the Studio can show why."""
    rules = rules or get_breeding_rules()["rules"]
    blocks: list[str] = []
    reasons: list[str] = []
    # Species independence: universal breeders are canonical-layer
    # DATA (rules.ditto_compatibility.universal_breeder_species), not
    # a species name hard-coded in the base compatibility engine.
    universal = universal_breeder_species(rules)
    ditto = False
    a_ditto = a.species.lower() in universal
    b_ditto = b.species.lower() in universal

    # --- canonical layer: species / egg group / Ditto / genderless ---
    if a_ditto or b_ditto:
        ditto = True
        other = b if a_ditto else a
        if a_ditto and b_ditto:
            blocks.append("universal breeders (Ditto) cannot breed with each other (canonical rule)")
        elif other.sex == "genderless" and other.species.lower() not in universal:
            # Genderless breedable species can breed with Ditto.
            reasons.append("universal breeder with genderless breedable partner (canonical rule)")
        else:
            reasons.append("universal-breeder compatibility (canonical rule)")
    else:
        groups_a = egg_groups_a if egg_groups_a is not None else _seed_groups(a.species)
        groups_b = egg_groups_b if egg_groups_b is not None else _seed_groups(b.species)
        ok, why = _egg_groups_compatible(groups_a, groups_b, a.species, b.species)
        if ok:
            reasons.append(f"egg-group compatible: {why}")
        else:
            blocks.append(f"egg-group incompatible: {why}")
        # Genderless without Ditto cannot breed (canonical).
        if a.sex == "genderless" or b.sex == "genderless":
            blocks.append("genderless organism requires a universal-breeder partner (canonical rule)")

    # --- sex compatibility (biological layer) ---
    row_a = get_species_row(a.species)
    strategy = row_a.reproductive_strategy if row_a else "sexual"
    if strategy in ("asexual", "parthenogenesis"):
        reasons.append(f"{strategy} reproduction needs no partner")
    elif strategy == "hermaphroditic":
        reasons.append("hermaphroditic: either partner can take either role")
    elif strategy == "sequential_hermaphroditism":
        reasons.append("sequential hermaphrodite: role follows life stage")
    else:
        if a.sex not in ("unknown",) and b.sex not in ("unknown",) and a.sex == b.sex:
            blocks.append(f"same sex ({a.sex}/{b.sex}) under sexual reproduction")
        elif a.sex == "unknown" or b.sex == "unknown":
            reasons.append("sex unknown — compatibility assumed, flagged speculative")
        else:
            reasons.append(f"opposite sexes ({a.sex}/{b.sex})")

    # --- maturity / health (physiology guards — never bypassed) ---
    if not a.mature or not b.mature:
        blocks.append("one or both organisms are immature")
    if a.energy < MIN_ENERGY_TO_BREED or b.energy < MIN_ENERGY_TO_BREED:
        blocks.append(f"energy below {MIN_ENERGY_TO_BREED} — reproduction needs surplus")
    if a.injury > MAX_INJURY_TO_BREED or b.injury > MAX_INJURY_TO_BREED:
        blocks.append("injury too severe to breed")
    if a.reproductive_drive < MIN_DRIVE_TO_BREED or b.reproductive_drive < MIN_DRIVE_TO_BREED:
        blocks.append("reproductive drive below threshold — not in a fertility window")
    if abs(a.temperature_c - b.temperature_c) > max(a.temp_tolerance_c, b.temp_tolerance_c):
        blocks.append("thermal environments too far apart for a shared breeding site")
    if a.shelter_available < 0.2 and b.shelter_available < 0.2:
        reasons.append("low shelter — nesting will be exposed (risk, not a block)")

    # --- genetic compatibility via lineage + pedigree IBD (M2) ---
    # IBD is the coancestry from the recorded pedigree (full sibs
    # 0.5, parent-offspring 0.5, half sibs 0.25, first cousins
    # 0.125). The pair IBD lives on the CANDIDATE descriptor (b):
    # the sim's _desc builds ibd(seeker, candidate) on the candidate
    # and None on the seeker (self-IBD is 1.0, not a pair value).
    # Fall back to a.ibd for API callers that carry it on the first
    # descriptor. IBD > 0.25 blocks (direct parent/offspring and
    # closer); 0.125-0.25 reduces the score and is flagged, never
    # hidden. The M1 policy-genome distance is the fallback when no
    # pedigree exists for the pair.
    pair_ibd = b.ibd if b.ibd is not None else a.ibd
    if a.lineage_id and a.lineage_id == b.lineage_id:
        blocks.append("same lineage — direct parent/offspring pairing blocked")
    elif pair_ibd is not None:
        if pair_ibd > 0.25:
            blocks.append(f"inbreeding: pedigree IBD {pair_ibd:.3f} > 0.25")
        elif pair_ibd >= 0.125:
            reasons.append(f"elevated pedigree IBD {pair_ibd:.3f} — inbreeding risk flagged (score reduced)")
    elif a.genome_distance is not None and a.genome_distance < INBREEDING_DISTANCE:
        reasons.append("very low genome distance — inbreeding risk flagged (score reduced)")

    # --- score: 1.0 when clean, reduced by risks, 0.0 when blocked ---
    score = 1.0
    if "low shelter" in " ".join(reasons):
        score -= 0.1
    if pair_ibd is not None and 0.125 <= pair_ibd <= 0.25:
        score -= 0.3
    elif a.genome_distance is not None and a.genome_distance < INBREEDING_DISTANCE:
        score -= 0.3
    if a.sex == "unknown" or b.sex == "unknown":
        score -= 0.1
    compatible = not blocks
    if not compatible:
        score = 0.0
        reasons.extend(blocks)
    return CompatibilityResult(compatible=compatible, score=round(max(0.0, score), 3),
                               reasons=reasons, blocks=blocks,
                               classification="functional", ditto_involved=ditto)


def _seed_groups(species: str) -> list[str]:
    row = get_species_row(species)
    return list(row.egg_group) if row else []


def fertility_window(desc: OrganismDescriptor, step: int,
                     season_length_ticks: int = 0) -> tuple[bool, str]:
    """Is this organism in a fertility window? Physiology-gated.

    season_length_ticks = 0 means no seasonality (always in season);
    otherwise the window opens for the first half of each season.
    Seasonality is a hook, not a clock that forces breeding.
    """
    if not desc.mature:
        return False, "immature"
    if desc.energy < MIN_ENERGY_TO_BREED:
        return False, "energy below breeding surplus"
    if desc.reproductive_drive < MIN_DRIVE_TO_BREED:
        return False, "reproductive drive below threshold"
    if season_length_ticks > 0 and (step % season_length_ticks) >= season_length_ticks // 2:
        return False, "out of season"
    return True, "fertility window open (energy + drive + maturity)"


def mate_utility(seeker: OrganismDescriptor, candidate: OrganismDescriptor,
                 distance: float, competition: int = 0) -> MateScore:
    """Utility of one candidate mate (spec §9.2 formula).

    Need = seeker's reproductive drive; Relevance = species/egg-group
    match; Opportunity = proximity; Preference = personality fit
    (sociability) and trait preference (thermal tolerance match);
    Context = shelter/thermal environment; Cost = distance +
    competition; Risk = inbreeding + injury.
    """
    need = seeker.reproductive_drive
    relevance = 1.0 if seeker.species == candidate.species else 0.6
    opportunity = max(0.0, 1.0 - distance / MATE_SEARCH_RADIUS)
    # Preference: social organisms value conspecifics; thermal match
    # (a cold-adapted seeker prefers a cold-tolerant mate) is the
    # sexual-selection signal in this model.
    thermal_match = 1.0 - min(
        1.0, abs(seeker.temp_tolerance_c - candidate.temp_tolerance_c) / 20.0)
    preference = round(0.5 + 0.5 * thermal_match, 3)
    context = 0.5 + 0.5 * min(seeker.shelter_available, candidate.shelter_available)
    cost = round(0.02 * distance / MATE_SEARCH_RADIUS + 0.05 * competition, 3)
    risk = 0.0
    if candidate.genome_distance is not None and candidate.genome_distance < INBREEDING_DISTANCE:
        risk += 0.3
    if candidate.ibd is not None and candidate.ibd >= 0.125:
        risk += 0.3
    risk += candidate.injury * 0.2
    utility = round(need * relevance * opportunity * preference * context - cost - risk, 4)
    return MateScore(
        candidate_id=candidate.id, species=candidate.species, utility=utility,
        components={"need": round(need, 3), "relevance": relevance,
                    "opportunity": round(opportunity, 3),
                    "preference": preference, "context": round(context, 3),
                    "cost": cost, "risk": round(risk, 3)},
        compatible=utility >= MIN_MATE_UTILITY,
        reasons=[f"utility {utility:.3f}"] + (
            ["below minimum mate utility"] if utility < MIN_MATE_UTILITY else []))


def select_mate(seeker: OrganismDescriptor,
                candidates: list[tuple[OrganismDescriptor, float]],
                rng: random.Random, competition: int = 0) -> MateScore | None:
    """Autonomous mate selection: highest utility wins; seeded
    tie-break keeps it deterministic. Returns None when no candidate
    clears the utility floor — no pairing is forced."""
    scored = [mate_utility(seeker, c, d, competition) for c, d in candidates]
    viable = [s for s in scored if s.compatible]
    if not viable:
        return None
    best = max(s.utility for s in viable)
    top = [s for s in viable if s.utility == best]
    return top[0] if len(top) == 1 else rng.choice(top)


def inherit_params(genome_a: "SyntheticGenome", genome_b: "SyntheticGenome",
                   params_a: PhysiologyParams, params_b: PhysiologyParams,
                   rng: random.Random, mode: str = "sexual",
                   personality_a: dict | None = None,
                   personality_b: dict | None = None
                   ) -> tuple[PhysiologyParams, "SyntheticGenome",
                              list[dict], dict, dict]:
    """Genotype-based inheritance (Milestone 2).

    REPLACES the M1 average-±5% step (deleted, not kept as a
    fallback — two inheritance paths is how numbers drift). The
    synthetic genotype segregates (Mendelian, seeded), the trait
    map computes the offspring's physiology parameters, and the
    policy genome continues to be recombined exactly as in v1.1.
    One inheritance path, not two competing ones.

    Modes: "sexual" (segregation from both parents), "universal" (the
    non-universal-breeder parent supplies both allele sets — genome_b is the
    partner), "clonal" (asexual / parthenogenesis: parent's
    genotype + mutation draws only).
    Returns (child_params, child_genome, mutation_events,
    personality_overrides, trace). The caller sets
    child_genome.organism_id and applies the personality overrides
    to the recombined policy genome (boldness/sociability only —
    the genotype never writes utility weights or behavior costs).
    """
    from ..genetics import genome as _genome
    from ..genetics import traits as _traits
    from ..genetics.models import SyntheticGenome

    if mode == "clonal":
        child_genome, events = _genome.clone_genotype(genome_a, rng)
        pa = pb = genome_a
        ppa = ppb = params_a
        pers_a = pers_b = personality_a
    elif mode in ("universal", "ditto"):  # legacy mode alias
        child_genome, events = _genome.universal_breeder_genotype(genome_b, rng)
        pa = pb = genome_b
        ppa = ppb = params_b
        pers_a = pers_b = personality_b
    else:
        child_genome, events = _genome.segregate(genome_a, genome_b, rng)
        pa, pb = genome_a, genome_b
        ppa, ppb = params_a, params_b
        pers_a, pers_b = personality_a, personality_b
    child_params, personality, trace = _traits.inherit_from_genomes(
        child_genome, pa, pb, ppa, ppb, pers_a, pers_b)
    return child_params, child_genome, events, personality, trace


def genome_distance(a: dict[str, float], b: dict[str, float]) -> float:
    """Mean absolute distance between two policy-genome weight tables
    (0 = identical, larger = more different). Used for the inbreeding
    flag only — M1 does not track alleles (that is Milestone 2)."""
    keys = set(a) | set(b)
    if not keys:
        return 1.0
    return round(sum(abs(a.get(k, 1.0) - b.get(k, 1.0)) for k in keys) / len(keys), 4)


def assign_sex(species: str, rng: random.Random) -> str:
    """Seeded sex assignment from the curated sex ratio (seed_data).

    The ratio is a reference value (labelled speculative in the seed
    rows); the assignment itself is deterministic per seed.
    """
    row = get_species_row(species)
    p_male = row.sex_ratio_male if row and row.sex_ratio_male is not None else 0.5
    return "male" if rng.random() < p_male else "female"
