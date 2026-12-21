"""Agent-based ecological simulation (spec §13).

Mesa 3 is the preferred foundation; if Mesa is not installed the engine
falls back to a deterministic pure-Python scheduler with identical
semantics (seeded RNG, fixed agent order, same tick pipeline), so
simulations stay reproducible everywhere. Determinism: same seed +
same config => identical metrics.
"""
from __future__ import annotations

import math
import random
from dataclasses import dataclass, field
from typing import Any

try:
    import mesa  # noqa: F401
    MESA_AVAILABLE = True
except ImportError:
    MESA_AVAILABLE = False

from ..models import Habitat, OrganismProfile, PhysiologyParams, PhysiologyState
from ..services.behavior_engine import select_behavior
from ..services.physiology_engine import step_physiology

# Autopoiesis is opt-in: importing it must not change v1.0 behavior.
# lifecycle + mutation_engine import only models/services (no cycle);
# selection imports this module, so it is imported lazily where used.
from ..autopoiesis import lifecycle as _lc
from ..autopoiesis.models import (
    MAX_MUTATIONS_PER_ORGANISM, MAX_POPULATION_MULTIPLIER, LifecycleState,
    Phase, PolicyGenome,
)
from ..autopoiesis.mutation_engine import (
    effective_rules, propose_mutation,
)

# Ecological relations between benchmark species (analytical, configurable).
# predator -> set of prey species
PREDATOR_PREY: dict[str, set[str]] = {
    "gyarados": {"magikarp", "squirtle", "pikachu"},
    "pidgeotto": {"caterpie", "pikachu"},
    "pikachu": {"caterpie"},
}
# Species that compete for the same food resource.
COMPETITION: dict[str, set[str]] = {
    "pikachu": {"bulbasaur", "oddish"},
    "bulbasaur": {"oddish", "pikachu"},
    "oddish": {"bulbasaur", "pikachu"},
}


@dataclass
class Agent:
    id: str
    species: str
    profile: OrganismProfile
    state: PhysiologyState
    params: PhysiologyParams
    x: float
    y: float
    current_behavior: str = "explore_territory"
    memory: list[str] = field(default_factory=list)
    relationships: dict[str, float] = field(default_factory=dict)
    alive: bool = True
    # Autopoiesis (v1.1, opt-in): None unless the model runs with
    # autopoiesis=True. genome = mutable behavioral policy; lc = phase state.
    genome: PolicyGenome | None = None
    lc: LifecycleState | None = None
    lineage_id: str | None = None
    age_ticks: int = 0
    mutation_budget: int = MAX_MUTATIONS_PER_ORGANISM
    recycled: bool = False
    # Evolution M1 (opt-in): None/"adult" unless evolution=True.
    # base_params = adult physiology params; params = stage-scaled.
    sex: str = "unknown"
    dev_stage: str = "adult"
    dev_age: int = 0
    incubation_left: int = 0
    base_params: PhysiologyParams | None = None
    parents: tuple[str, ...] = ()
    care_from: tuple[str, ...] = ()
    learned_weights: dict[str, float] = field(default_factory=dict)
    # Genetics M2 (opt-in, only when evolution=True): the synthetic
    # diploid genome. None unless evolution is on — v1.0/v1.1 runs
    # never carry one.
    synth_genome: Any = None
    # Population M3 (opt-in, only when climate_zones are set): the
    # deme (habitat zone) this organism currently lives in, derived
    # from x. "" when the run has no demes.
    deme: str = ""
    # PPIL 1.2 (opt-in, only when EcosystemModel(personalities=True)):
    # the agent's IndividualPersonality. None by default — behaviour
    # choice is then bit-identical to before.
    personality: Any = None
    # PPIL 1.3 day/night (opt-in, only when day_night=True): fluid
    # SleepState + species chronotype. None by default.
    sleep_state: Any = None
    chronotype: str | None = None
    # Transient per-tick social proximity (tick learning signals).
    tick_social_ids: list[str] = field(default_factory=list)
    # Virtual environments (opt-in, only when environments=True):
    # current compartment id + niche comfort there. ""/None default.
    compartment_id: str = ""
    env_comfort: float | None = None
    # OSIA (opt-in, only when osia=True): SocialState (emotions,
    # emotional memory, socially learned skills). None by default.
    social: Any = None
    # Native mortality/disease (opt-in, 2026-12-21): SIR state.
    health_status: str = "susceptible"  # susceptible|infected|recovered
    infection_ticks: int = 0
    immunity_ticks: int = 0

    def to_dict(self) -> dict[str, Any]:
        d = {"id": self.id, "species": self.species, "x": round(self.x, 2),
             "y": round(self.y, 2), "behavior": self.current_behavior,
             "alive": self.alive,
             "physiology": self.state.model_dump()}
        if self.lc is not None:
            d["lifecycle_phase"] = self.lc.phase
            d["lineage_id"] = self.lineage_id
            d["age_ticks"] = self.age_ticks
        if self.dev_stage != "adult" or self.parents:
            # Offspring only: founders keep the v1.0 DTO byte-identical.
            d["development_stage"] = self.dev_stage
            d["sex"] = self.sex
            d["parents"] = list(self.parents)
        if self.synth_genome is not None:
            d["genotype"] = self.synth_genome.summary()
        if self.personality is not None:
            d["personality"] = {
                "individual_id": self.personality.individual_id,
                "traits": self.personality.traits,
                "emergent_traits": self.personality.emergent_traits,
                "disposition": self.personality.disposition,
                "parent_ids": list(self.personality.parent_ids),
                "experience_count": self.personality.experience_count}
        if self.sleep_state is not None:
            traits = (self.personality.traits
                      if self.personality is not None else None)
            d["chronotype"] = self.chronotype
            d["sleep"] = self.sleep_state.to_dict(traits)
        if self.compartment_id:
            d["compartment_id"] = self.compartment_id
            d["env_comfort"] = self.env_comfort
        if self.social is not None:
            d["social"] = {
                "emotion": self.social.emotion.to_dict(),
                "group_id": self.social.group_id,
                "social_skills": {
                    k: v.to_dict()
                    for k, v in self.social.social_skills.items()},
            }
        return d


class EcosystemModel:
    """Deterministic agent-based model (Mesa-compatible semantics)."""

    def __init__(self, profiles: dict[str, OrganismProfile], habitat: Habitat,
                 population: dict[str, int], seed: int = 42,
                 autopoiesis: bool = False, genome_effects: bool = False,
                 evolution: bool = False,
                 climate_zones: list[dict[str, Any]] | None = None,
                 canonical_evolution: dict[str, dict[str, Any]] | None = None,
                 senescence: bool = False,
                 personalities: bool = False,
                 personality_learning: bool | None = None,
                 learning_fraction: float = 1.0,
                 social_learning_interval: int = 10,
                 day_night: bool | dict[str, Any] = False,
                 cycle_ticks: int = 240,
                 start_hour: float = 8.0,
                 trait_registry: Any = None,
                 environments: bool | dict[str, Any] = False,
                 environment_system: Any = None,
                 communication: bool | dict[str, Any] = False,
                 communication_engine: Any = None,
                 osia: bool = False,
                 social_engine: Any = None,
                 carrying_capacity: int | None = None,
                 biodiversity: bool | dict[str, Any] = False,
                 mortality: bool | dict[str, Any] = False):
        """autopoiesis=True enables the v1.1 lifecycle (phases emerge,
        dormancy throttles, mutations are proposed/evaluated at
        boundaries, reproduction spawns inheriting offspring, deaths
        recycle biomass into the nutrient pool). genome_effects=True
        enables only the genome/state-driven behavior coupling (used by
        shadow sims). evolution=True (M1) implies autopoiesis and
        replaces the reproduce step with the full breeding pipeline:
        autonomous mate selection -> compatibility -> fertilization ->
        incubation -> hatching -> stage-scaled juvenile -> maturation.
        All default False: v1.0 runs are byte-identical. Milestone 2
        (genetics) is part of evolution=True: founders draw synthetic
        genomes and offspring inherit by Mendelian segregation — there
        is no separate genetics flag, because the genotype IS the
        inheritance path (the M1 average-±5% step was deleted).
        climate_zones (M3, optional): [{id, x_min, x_max,
        temperature_c, food_available}] — partitions the x axis into
        demes; each agent's physiology then uses its deme's climate
        and its deme is recorded in the pedigree. None = one deme
        (the base habitat), byte-identical to M2. canonical_evolution
        (M3, optional): {organism_id: trigger_context} — pending
        canonical-evolution triggers, evaluated only when the
        organism is in the lifecycle MATURE phase; never a scheduler.
        senescence (M3, optional): when True, adults die at the
        M1 seed-data lifespan_ticks for their species (AnAge-
        referenced life history) and recycle. This is genotype-
        blind demographic turnover — it applies equally to every
        genotype, never selects, never culls by fitness — and it
        is what lets a multi-generation run keep breeding past
        the 2x population cap instead of saturating and freezing.
        Both default None/False: every earlier run is byte-identical.
        personalities (PPIL 1.2, optional): when True, each agent
        carries a seeded IndividualPersonality and behaviour choice
        runs through the PPIL utility modifier (instinct/physiology
        remain hard constraints). Default False: bit-identical.
        personality_learning (PPIL 1.3, optional): tick-by-tick
        learning + social-learning ticks + offspring inheriting
        personality from sim parents. None (default) = follows
        personalities. learning_fraction: deterministic slice of
        attached agents that learn ("some personalities").
        day_night (PPIL 1.3, optional): fluid circadian cycle —
        light level, chronotype activity drive, sleep/waking
        routines. True or {cycle_ticks, start_hour}. Default
        False: the legacy sinusoidal light is untouched and no
        sleep state exists — bit-identical.
        trait_registry (optional): the PPIL TraitRegistry this
        model owns. Default None + personalities=True = a FRESH
        registry per model, so tick-learning crystallization in one
        run can never leak into another run's generation through
        the process-global REGISTRY (determinism isolation,
        2026-12-12). Pass an explicit registry to share/restore
        one (automation persistence). Unused when personalities
        is False (parity path untouched).
        environments (virtual-environment compartments, optional):
        when True (or a dict {season_ticks, season_phase}), each
        agent lives in a biome compartment with live microclimate
        and resources, roams the adjacency graph toward its species
        niche, and physiology couples to comfort within bounded
        factors (see app/environment). environment_system injects a
        pre-built/restored EnvironmentSystem (automation
        persistence). Default False: bit-identical.
        communication (PUCP, optional): when True (or a dict
        {interval, max_events}), bounded semantic communication
        events are generated from behaviour/social context every
        `interval` ticks (default 10, max 5 events) into a
        model-owned CommunicationEngine. Observational layer: it
        never alters behaviour, physiology or RNG streams.
        Default False: bit-identical.
        osia (Organic Social Intelligence, optional): emotions,
        directional relationships, groups and social learning /
        cultural transmission integrated with PPIL (implies
        personalities). social_engine injects a pre-built/restored
        SocialIntelligenceEngine (automation persistence). Default
        False: bit-identical, no social state exists.
        carrying_capacity (environmental resource reference,
        optional): NOT a population cap — reproduction is never
        gated, paused or culled (Stephen directive 2026-12-13:
        do not inhibit growth/dynamic change/communication).
        It is the population scale at which natural resource
        competition (experienced food, reproductive-drive build-up
        rate) begins to ease in, generously and with floors, so
        the population finds its own equilibrium through the
        resources/comfort/mortality already modelled — alongside
        per-compartment crowding pressure. Default None:
        bit-identical legacy behaviour.
        biodiversity (2026-12-15, Stephen directive): resource
        abundance + niche differentiation + frequency-dependent
        resource access / reproductive-drive build-up (rare-species
        advantage, dominant-species density cost; reproduction is
        never gated or culled) + labelled seed-bank rescue
        reintroduction of founder species below a threshold.
        True or {founder_species, rescue_interval,
        rescue_threshold, rescue_count}. Default False:
        bit-identical.
        mortality (2026-12-21, Stephen directive): native aging,
        natural-cause death and density-dependent disease with a
        per-species soft cap (default 500) that emerges from
        mortality/disease/reproductive pressure — never a hard
        cull, births are never gated. Phase-in ramp prevents an
        instant mass die-off of an over-cap/old cohort. True or
        {species_cap, phase_in_ticks, ...}. Default False:
        bit-identical."""
        # Normalize first: evolution implies the lifecycle, so every
        # later `if autopoiesis:` in this constructor sees it.
        autopoiesis = autopoiesis or evolution
        # OSIA builds on PPIL temperament/disposition; enabling it
        # implies personalities (only when osia is on).
        personalities = personalities or osia
        self.rng = random.Random(seed)
        self.seed = seed
        self.habitat = habitat
        self.profiles = profiles
        self.evolution = evolution
        self.autopoiesis = autopoiesis or evolution
        self.genome_effects = genome_effects or autopoiesis or evolution
        self.agents: list[Agent] = []
        self.step_count = 0
        self.events: list[dict[str, Any]] = []
        self.metrics_history: list[dict[str, Any]] = []
        # Autopoiesis bookkeeping (inert when disabled).
        self.nutrient_pool = 0.0
        self.autopoiesis_events: list[dict[str, Any]] = []
        self.autopoiesis_stats = {"phase_transitions": 0, "mutations_proposed": 0,
                                  "mutations_adopted": 0, "mutations_rejected": 0,
                                  "offspring": 0, "dormancy_ticks": 0,
                                  "recycled_biomass_kg": 0.0}
        self._initial_population = sum(population.values())
        self._agent_counter = 0
        # Population M3 bookkeeping (inert when climate_zones is None).
        self.climate_zones = list(climate_zones) if climate_zones else None
        self.population_events: list[dict[str, Any]] = []
        # Canonical evolution M3 (inert when None): pending trigger
        # contexts keyed by organism id, consumed one-shot.
        self.canonical_evolution = dict(canonical_evolution) if canonical_evolution else None
        self.canonical_evolution_events: list[dict[str, Any]] = []
        # PPIL 1.2 personalities (inert when False).
        self.personalities = personalities
        # Owned trait registry (isolation fix): never the
        # process-global REGISTRY unless a caller passes it in.
        self.trait_registry = trait_registry
        if self.personalities and self.trait_registry is None:
            from ..personality.models.trait_registry import TraitRegistry
            self.trait_registry = TraitRegistry()
        # PPIL 1.3 tick learning / inheritance (inert unless on).
        self.personality_learning = (personalities
                                     if personality_learning is None
                                     else bool(personality_learning)
                                     and personalities)
        self.learning_fraction = max(0.0, min(1.0, learning_fraction))
        self.social_learning_interval = max(1, social_learning_interval)
        self.personality_stats = {"tick_learning_events": 0,
                                  "significant_events": 0,
                                  "crystallizations": 0,
                                  "social_learning_events": 0,
                                  "inherited_personalities": 0}
        # PPIL 1.3 day/night cycle (inert when False).
        if isinstance(day_night, dict):
            cycle_ticks = int(day_night.get("cycle_ticks", cycle_ticks))
            start_hour = float(day_night.get("start_hour", start_hour))
            day_night = True
        self.day_night = bool(day_night)
        self.cycle = None
        if self.day_night:
            from .daynight import DayNightCycle
            self.cycle = DayNightCycle(cycle_ticks=cycle_ticks,
                                       start_hour=start_hour)
        # Senescence M3 (inert when False): genotype-blind
        # demographic turnover at the M1 seed-data lifespan.
        self.senescence = senescence
        self._lifespans: dict[str, int] = {}
        # Virtual environments (inert when False): compartment graph
        # with microclimate/resources; no RNG consumed at build, so
        # enabling it never perturbs founder draws.
        self._env_season_ticks = 240 * 90
        self._env_season_phase = 0.0
        if isinstance(environments, dict):
            self._env_season_ticks = max(
                1, int(environments.get("season_ticks",
                                        self._env_season_ticks)))
            self._env_season_phase = float(
                environments.get("season_phase", 0.0)) % 1.0
            environments = True
        self.environments = bool(environments)
        self.env_system = environment_system if self.environments else None
        if self.environments and self.env_system is None:
            from ..environment import default_environment
            self.env_system = default_environment()
        # OSIA (inert when False): own seeded engine; enabling it
        # never perturbs the sim RNG draws.
        self.osia = bool(osia)
        self.social_engine = social_engine if self.osia else None
        if self.osia and self.social_engine is None:
            from ..social_intelligence import SocialIntelligenceEngine
            self.social_engine = SocialIntelligenceEngine(seed=seed)
        # PUCP communication (inert when False; own engine, no RNG).
        self._communication_interval = 10
        self._communication_max_events = 5
        if isinstance(communication, dict):
            self._communication_interval = max(
                1, int(communication.get("interval", 10)))
            self._communication_max_events = max(
                1, int(communication.get("max_events", 5)))
            communication = True
        # Population regulation (inert when None): soft carrying
        # capacity; see docstring. No RNG consumed at build.
        self.carrying_capacity = (
            max(1, int(carrying_capacity))
            if carrying_capacity is not None else None)
        self.regulation_stats = {"births": 0}
        # Biodiversity rebalance (inert when False).
        self._bio_cfg: dict[str, Any] = {}
        if isinstance(biodiversity, dict):
            self._bio_cfg = dict(biodiversity)
            biodiversity = True
        self.biodiversity = bool(biodiversity)
        self._bio_founder_species = [
            str(x) for x in self._bio_cfg.get("founder_species", [])]
        self._bio_rescue_interval = max(
            1, int(self._bio_cfg.get("rescue_interval", 48)))
        self._bio_rescue_threshold = max(
            0, int(self._bio_cfg.get("rescue_threshold", 4)))
        self._bio_rescue_count = max(
            0, int(self._bio_cfg.get("rescue_count", 2)))
        self.biodiversity_stats = {"reintroductions": 0,
                                   "rescue_events": 0}
        self._last_rescue_step = -self._bio_rescue_interval
        self._species_share: dict[str, float] = {}
        if self.biodiversity and self.env_system is not None:
            self.env_system.biodiversity = True
        self._mort_cfg: dict[str, Any] = {}
        if isinstance(mortality, dict):
            self._mort_cfg = dict(mortality)
            mortality = True
        self.mortality = bool(mortality)
        self.species_cap = max(1, int(self._mort_cfg.get(
            "species_cap", 500)))
        self._mort_phase_in = max(1, int(self._mort_cfg.get(
            "phase_in_ticks", 192)))
        self._mortality_ticks = int(self._mort_cfg.get(
            "elapsed_ticks", 0))
        self.mortality_stats = {
            "deaths_natural": 0, "deaths_senescence": 0,
            "deaths_disease": 0, "deaths_density": 0,
            "infections": 0, "recoveries": 0}
        self._species_counts: dict[str, int] = {}
        self._density_food_factor = 1.0
        self._regulation_factor = 1.0
        self.communication = bool(communication)
        self.communication_engine = (
            communication_engine if self.communication else None)
        if self.communication and self.communication_engine is None:
            from ..communication import CommunicationEngine
            self.communication_engine = CommunicationEngine()
        # Evolution M1 bookkeeping (inert when disabled).
        self.evolution_stats = {"pairings": 0, "pairing_failures": 0,
                                "fertilizations": 0, "hatchings": 0,
                                "maturations": 0, "care_feedings": 0,
                                "juveniles": 0}
        self.evolution_events: list[dict[str, Any]] = []
        self._care: dict[str, Any] = {}
        # Genetics M2 bookkeeping (inert when evolution is off).
        self.genetics_stats = {"births_recorded": 0, "locus_mutations": 0}
        n = 0
        for species, count in population.items():
            profile = profiles.get(species)
            if profile is None:
                continue
            for _ in range(count):
                n += 1
                self._agent_counter += 1
                agent_id = f"{species}_{n:03d}"
                agent = Agent(
                    id=agent_id, species=species, profile=profile,
                    state=profile.physiology.model_copy(deep=True),
                    params=profile.physiology_params.model_copy(deep=True),
                    x=self.rng.uniform(0, 100), y=self.rng.uniform(0, 100))
                # Population M3: deme from position ("" with no zones).
                agent.deme = self._deme_for(agent.x)
                if autopoiesis:
                    agent.genome = PolicyGenome()
                    agent.lc = LifecycleState(organism_id=agent_id, species=species)
                    agent.lineage_id = f"lin_{agent_id}"
                if evolution:
                    from ..evolution.reproduction import assign_sex
                    agent.sex = assign_sex(species, self.rng)
                    # Milestone 2: founders draw a synthetic genome
                    # from the per-species allele-frequency table, and
                    # their adult physiology IS the genotype's
                    # phenotype on the species baseline (the baseline
                    # is the reference, all-recessive genotype's
                    # phenotype). Founders are recorded in the tskit
                    # pedigree as generation 0.
                    from ..genetics import genome as _genome
                    from ..genetics import pedigree as _pedigree
                    from ..genetics import traits as _traits
                    founder = _genome.founder_genotype(
                        species, self.rng, organism_id=agent_id, seed=seed)
                    agent.synth_genome = founder
                    # Personality baseline is the species profile's
                    # (0.6 boldness/sociability for every benchmark) —
                    # the genotype effect applies ON TOP of it, it
                    # does not replace it with the registry's generic
                    # 0.5 reference. (Using 0.5 shifted every founder
                    # 0.1 less bold/sociable than M1 and measurably
                    # changed care counts.)
                    base_pers = (profile.personality.boldness
                                 if profile.personality is not None else 0.5)
                    mapped, personality, _trace = _traits.map_genome_to_params(
                        founder, profile.physiology_params, base_pers)
                    agent.base_params = mapped
                    agent.params = mapped.model_copy(deep=True)
                    if agent.genome is not None:
                        agent.genome.personality.update(personality)
                    _pedigree.PEDIGREE.record_founder(
                        agent_id, species, founder,
                        _traits.trait_values(
                            founder, profile.physiology_params, base_pers),
                        birth_step=0, seed=seed,
                        lineage_id=agent.lineage_id or "",
                        deme=agent.deme)
                self.agents.append(agent)
        if self.personalities:
            # PPIL 1.2 opt-in: seeded personalities for founders
            # (offspring attach lazily at first decision). Lazy import
            # keeps the default path free of personality machinery.
            from ..personality.engines.ecosystem_wiring import (
                attach_personalities)
            attach_personalities(self, registry=self.trait_registry)
        if self.environments and self.env_system is not None:
            for agent in self.agents:
                comp = self.env_system.compartment_at(agent.x, agent.y)
                agent.compartment_id = comp.id
                agent.env_comfort = self.env_system.comfort_for(
                    agent.species, comp)
        if self.osia and self.social_engine is not None:
            self.social_engine.attach_all(self.agents)

    # -- population M3: climate zones / demes --------------------------
    def _zone_for(self, x: float) -> dict[str, Any] | None:
        """The climate zone containing x, or None (no demes)."""
        if not self.climate_zones:
            return None
        for zone in self.climate_zones:
            if zone.get("x_min", 0.0) <= x < zone.get("x_max", 100.0):
                return zone
        return self.climate_zones[-1]

    def _deme_for(self, x: float) -> str:
        zone = self._zone_for(x)
        return str(zone.get("id", "")) if zone else ""

    def _temperature_for(self, agent: "Agent") -> float:
        """The temperature an agent experiences: its deme's climate
        when zones are set, else the base habitat's."""
        zone = self._zone_for(agent.x)
        if zone is not None and "temperature_c" in zone:
            return float(zone["temperature_c"])
        return self.habitat.temperature_c

    def _habitat_for(self, agent: "Agent", tick_habitat: Habitat) -> Habitat:
        """The per-tick habitat an agent experiences: the shared tick
        habitat, with temperature/food overridden by its deme's
        climate when zones are set. Without zones this returns the
        tick habitat unchanged (byte-identical)."""
        zone = self._zone_for(agent.x)
        if zone is None:
            return tick_habitat
        updates: dict[str, Any] = {}
        if "temperature_c" in zone:
            updates["temperature_c"] = float(zone["temperature_c"])
        if "food_available" in zone:
            updates["food_available"] = float(zone["food_available"])
        return tick_habitat.model_copy(update=updates) if updates else tick_habitat

    def _update_deme(self, agent: "Agent") -> None:
        """Re-derive an agent's deme from its position; record a
        migration event when it changes (population measurement
        only — the sim never moves an agent for this)."""
        if not self.climate_zones:
            return
        deme = self._deme_for(agent.x)
        if agent.deme and deme != agent.deme:
            self.population_events.append(
                {"step": self.step_count, "type": "migration",
                 "agent": agent.id, "species": agent.species,
                 "from": agent.deme, "to": deme})
        agent.deme = deme

    def _lifespan_for(self, species: str) -> int:
        """M1 seed-data lifespan_ticks for a species (AnAge-
        referenced); 3000 when the species has no row."""
        if species not in self._lifespans:
            from ..evolution.seed_data import get_species_row
            row = get_species_row(species)
            self._lifespans[species] = row.lifespan_ticks if row else 3000
        return self._lifespans[species]

    def _maybe_canonical_evolve(self, agent: "Agent") -> None:
        """Canonical individual evolution (M3 Part B), triggered
        through the lifecycle only: a pending trigger context is
        evaluated when the organism is in the MATURE phase. The
        context is consumed one-shot either way, so a run cannot
        loop on the same trigger. Not a scheduler: nothing here
        fires on a tick count."""
        if not self.canonical_evolution or agent.lc is None:
            return
        ctx = self.canonical_evolution.get(agent.id)
        if ctx is None or agent.lc.phase != Phase.MATURE.value:
            return
        del self.canonical_evolution[agent.id]
        from ..canonical_evolution.evolution import (
            apply_to_agent, evaluate_eligibility,
        )
        result = evaluate_eligibility(agent, ctx)
        if not result["eligible"]:
            self.canonical_evolution_events.append(
                {"step": self.step_count, "type": "evolution_blocked",
                 "agent": agent.id, "species": agent.species,
                 "reasons": result["reasons"]})
            return
        event = apply_to_agent(agent, result["target_species"], ctx,
                               step=self.step_count)
        self.canonical_evolution_events.append(event)

    # -- one tick: spec §13.3 lifecycle ---------------------------------
    # -- population regulation (carrying capacity, opt-in) -------------
    def living_population(self) -> int:
        return sum(1 for a in self.agents if a.alive)

    def regulation_factor(self, alive: int | None = None) -> float:
        """Resource-competition factor in [0.35, 1]: 1.0 at/below
        80% of the environmental carrying-capacity reference,
        easing to a 0.35 floor at 130% — competition pressure,
        never a reproduction gate and never zero. Always 1.0 when
        unset (parity path)."""
        if self.carrying_capacity is None:
            return 1.0
        if alive is None:
            alive = self.living_population()
        density = alive / self.carrying_capacity
        if density <= 0.8:
            return 1.0
        return max(0.35, 1.0 - 0.65 * min(1.0, (density - 0.8) / 0.5))

    # -- biodiversity rebalance (opt-in) ------------------------------
    def _refresh_species_share(self) -> None:
        counts: dict[str, int] = {}
        for a in self.agents:
            if a.alive:
                counts[a.species] = counts.get(a.species, 0) + 1
        total = max(1, sum(counts.values()))
        self._species_share = {k: v / total for k, v in counts.items()}

    def bio_access_factor(self, species: str) -> float:
        """Frequency-dependent resource access in [0.55, 1.25]:
        rare species forage/drink more successfully (unused niche
        resources), a dominant species faces conspecific
        competition. 1.0 when biodiversity is off."""
        if not self.biodiversity:
            return 1.0
        share = self._species_share.get(species, 0.0)
        return max(0.55, min(1.25, 1.25 - 1.1 * share))

    def bio_drive_factor(self, species: str) -> float:
        """Frequency-dependent reproductive-drive build-up in
        [0.35, 1.3] — density cost borne by the dominant species,
        rare-species advantage. Never zero: reproduction is
        pressured, never gated."""
        if not self.biodiversity:
            return 1.0
        share = self._species_share.get(species, 0.0)
        return max(0.35, min(1.3, 1.3 - 1.2 * share))

    def diversity_index(self) -> float:
        """Shannon diversity (nats) of the living population."""
        if not self._species_share:
            self._refresh_species_share()
        return round(-sum(v * math.log(v)
                          for v in self._species_share.values() if v > 0), 4)

    def _introduce_immigrant(self, species: str) -> Agent | None:
        """Seed-bank rescue: one healthy adult founder of a species
        that has crashed below threshold (or gone extinct in the
        world). Labelled reintroduction, never silent."""
        profile = self.profiles.get(species)
        if profile is None:
            return None
        self._agent_counter += 1
        agent_id = f"{species}_{self._agent_counter:03d}"
        # Place in the best-comfort compartment when environments on.
        x, y = self.rng.uniform(0, 100), self.rng.uniform(0, 100)
        if self.environments and self.env_system is not None:
            best = max(self.env_system.compartments.values(),
                       key=lambda c: self.env_system.comfort_for(species, c))
            cx, cy = best.center
            x = max(0.0, min(100.0, cx + self.rng.uniform(-5, 5)))
            y = max(0.0, min(100.0, cy + self.rng.uniform(-5, 5)))
        agent = Agent(id=agent_id, species=species, profile=profile,
                      state=profile.physiology.model_copy(deep=True),
                      params=profile.physiology_params.model_copy(deep=True),
                      x=x, y=y)
        agent.state.energy = 0.85
        agent.state.hydration = 0.85
        agent.state.hunger = 0.3
        agent.age_ticks = 200
        if self.autopoiesis:
            agent.genome = PolicyGenome()
            agent.lc = LifecycleState(organism_id=agent_id, species=species)
            agent.lc.age_ticks = 200
            agent.lineage_id = f"lin_{agent_id}"
        if self.evolution:
            from ..evolution.reproduction import assign_sex
            agent.sex = assign_sex(species, self.rng)
            from ..genetics import genome as _genome
            from ..genetics import pedigree as _pedigree
            from ..genetics import traits as _traits
            founder = _genome.founder_genotype(
                species, self.rng, organism_id=agent_id, seed=self.seed)
            agent.synth_genome = founder
            base_pers = (profile.personality.boldness
                         if profile.personality is not None else 0.5)
            mapped, personality, _t = _traits.map_genome_to_params(
                founder, profile.physiology_params, base_pers)
            agent.base_params = mapped
            agent.params = mapped.model_copy(deep=True)
            if agent.genome is not None:
                agent.genome.personality.update(personality)
            try:
                _pedigree.PEDIGREE.record_founder(
                    agent_id, species, founder,
                    _traits.trait_values(
                        founder, profile.physiology_params, base_pers),
                    birth_step=self.step_count, seed=self.seed,
                    lineage_id=agent.lineage_id or "", deme="")
            except Exception:
                pass
        self.agents.append(agent)
        if self.environments and self.env_system is not None:
            comp = self.env_system.compartment_at(agent.x, agent.y)
            agent.compartment_id = comp.id
            agent.env_comfort = self.env_system.comfort_for(species, comp)
        if self.osia and self.social_engine is not None:
            self.social_engine.attach(agent)
        self.biodiversity_stats["reintroductions"] += 1
        self.events.append({
            "step": self.step_count, "type": "reintroduction",
            "agent": agent_id, "species": species,
            "mechanism": "seed_bank_rescue",
            "label": "labelled rescue reintroduction (biodiversity)"})
        return agent

    def _biodiversity_rescue(self) -> None:
        if not self.biodiversity or not self._bio_founder_species:
            return
        # Once per interval within a run; automation rebuilds the
        # model each run, so a deficient founder species is topped
        # up once per run until it reaches threshold, then stops.
        if self.step_count - self._last_rescue_step < \
                self._bio_rescue_interval:
            return
        self._last_rescue_step = self.step_count
        counts: dict[str, int] = {}
        for a in self.agents:
            if a.alive:
                counts[a.species] = counts.get(a.species, 0) + 1
        introduced = 0
        # Rotate through founder species (all 151 first-class,
        # 2026-12-21) so the per-run introduction cap does not
        # starve later species in list order.
        founders = self._bio_founder_species
        if founders:
            offset = (self.step_count // self._bio_rescue_interval) \
                % len(founders)
            founders = founders[offset:] + founders[:offset]
        for species in founders:
            if counts.get(species, 0) < self._bio_rescue_threshold:
                for _ in range(self._bio_rescue_count):
                    if introduced >= 6:
                        break
                    if self._introduce_immigrant(species) is not None:
                        introduced += 1
        if introduced:
            self.biodiversity_stats["rescue_events"] += 1
            self._refresh_species_share()


    # -- native mortality / disease / per-species soft cap ----------
    def cap_drive_factor(self, species: str) -> float:
        """Reproductive-drive pressure above the per-species cap:
        1.0 at/below cap, easing with sqrt(cap/count) above it
        (floor 0.05). Pressure, never sterility/gating."""
        if not self.mortality:
            return 1.0
        count = self._species_counts.get(species, 0)
        if count <= self.species_cap:
            return 1.0
        return max(0.05, math.sqrt(self.species_cap / count))

    def _mortality_tick(self) -> None:
        """Aging + natural death + SIR disease + density mortality.

        Modelled parameters (labelled, not canon): per-tick hazards.
        Natural: low adult background, higher juvenile, Gompertz
        senescence past species lifespan, condition multiplier.
        Disease: density-dependent transmission (prevalence x
        crowding vs cap), recovery with waning immunity, disease
        mortality higher for old/young/poor-condition. Density:
        above cap, excess mortality h_max*(1-cap/count) so deaths
        scale with the excess and population converges toward the
        cap emergently. Phase-in ramp over phase_in_ticks scales
        density/disease pressure so enabling on an over-cap world
        is a managed decline, not a cliff."""
        if not self.mortality:
            return
        self._mortality_ticks += 1
        ramp = min(1.0, self._mortality_ticks / self._mort_phase_in)
        counts: dict[str, int] = {}
        infected: dict[str, int] = {}
        for a in self.agents:
            if a.alive:
                counts[a.species] = counts.get(a.species, 0) + 1
                if a.health_status == "infected":
                    infected[a.species] = infected.get(a.species, 0) + 1
        self._species_counts = counts
        beta = float(self._mort_cfg.get("disease_beta", 0.55))
        gamma = float(self._mort_cfg.get("disease_recovery", 0.04))
        delta = float(self._mort_cfg.get("disease_mortality", 0.006))
        h_max = float(self._mort_cfg.get("density_hazard_max", 0.012))
        reservoir = float(self._mort_cfg.get("disease_reservoir", 2e-5))
        for agent in self.agents:
            if not agent.alive:
                continue
            count = counts.get(agent.species, 1)
            crowding = count / self.species_cap
            lifespan = max(1, self._lifespan_for(agent.species))
            age_ratio = agent.age_ticks / lifespan
            condition = 1.0 + 1.5 * max(0.0, 0.4 - agent.state.energy) \
                + 1.5 * max(0.0, 0.35 - agent.state.hydration) \
                + 2.0 * agent.state.injury + 0.5 * agent.state.stress
            # --- disease state transitions ---
            if agent.health_status == "infected":
                agent.infection_ticks += 1
                agent.state.energy = max(
                    0.0, agent.state.energy - 0.004)
                if self.rng.random() < gamma:
                    agent.health_status = "recovered"
                    agent.infection_ticks = 0
                    agent.immunity_ticks = int(
                        self._mort_cfg.get("immunity_ticks", 960))
                    self.mortality_stats["recoveries"] += 1
            elif agent.health_status == "recovered":
                agent.immunity_ticks -= 1
                if agent.immunity_ticks <= 0:
                    agent.health_status = "susceptible"
            else:
                prevalence = infected.get(agent.species, 0) / max(1, count)
                lam = (beta * prevalence * min(3.0, crowding)
                       + reservoir * min(3.0, crowding)) * ramp
                if lam > 0 and self.rng.random() < 1.0 - math.exp(-lam):
                    agent.health_status = "infected"
                    agent.infection_ticks = 0
                    self.mortality_stats["infections"] += 1
            # --- mortality hazards (competing risks) ---
            natural = 0.00006
            if agent.dev_stage in ("juvenile", "embryonic", "incubation"):
                natural += 0.00035
            senescence_h = min(
                0.008, 0.0015 * math.exp(3.0 * (age_ratio - 1.0))) \
                if age_ratio > 0.75 else 0.0
            disease_h = (delta * condition
                         * (1.8 if age_ratio > 1.0 else 1.0)
                         * (1.6 if agent.dev_stage == "juvenile" else 1.0)
                         ) if agent.health_status == "infected" else 0.0
            density_h = (h_max * (1.0 - self.species_cap / count)
                         * ramp * min(2.0, condition)) \
                if count > self.species_cap else 0.0
            hazards = {
                "natural": natural * condition,
                "senescence": senescence_h * ramp,
                "disease": disease_h * ramp,
                "density": density_h,
            }
            total = sum(hazards.values())
            if total > 0 and self.rng.random() < 1.0 - math.exp(-total):
                cause = max(hazards, key=lambda k: hazards[k])
                agent.alive = False
                self.mortality_stats[f"deaths_{cause}"] += 1
                self.events.append({
                    "step": self.step_count, "type": "death",
                    "agent": agent.id, "species": agent.species,
                    "cause": cause,
                    "mechanism": "native_mortality"})
                self._handle_recycle(agent)

    def step(self) -> None:
        self.step_count += 1
        # Per-tick exact cache (step-cost pass): alive species set
        # for the threat-scan short-circuit.
        self._alive_species_cache = {
            a.species for a in self.agents if a.alive}
        hab = self.habitat
        # Recycled biomass feeds back as food (autopoiesis only; v1.0
        # habitat is untouched when disabled).
        food_avail = hab.food_available
        if self.autopoiesis and self.nutrient_pool > 0:
            food_avail = min(1.0, food_avail + min(0.3, self.nutrient_pool * 0.02))
        # Population regulation: resource competition near carrying
        # capacity mildly scales experienced food (floor 0.65x, so
        # competition pressures condition without a starvation
        # cliff). Inert when regulation is off.
        self._density_food_factor = 1.0
        self._regulation_factor = self.regulation_factor()
        if self.biodiversity:
            self._refresh_species_share()
        self._mortality_tick()
        # Per-tick spatial grid (cell 5) for bounded neighbour work:
        # _interact/_move_toward_mate were O(n^2) at 7,031 agents.
        self._tick_grid: dict[tuple[int, int], list[Agent]] = {}
        for _a in self.agents:
            if _a.alive:
                self._tick_grid.setdefault(
                    (int(_a.x // 5.0), int(_a.y // 5.0)), []).append(_a)
        if self.carrying_capacity is not None and not self.biodiversity:
            density = self.living_population() / self.carrying_capacity
            if density > 0.8:
                pressure = min(1.0, (density - 0.8) / 0.2)
                self._density_food_factor = 1.0 - 0.35 * pressure
                food_avail *= self._density_food_factor
        # 1-3. environment / resources / sensory inputs (habitat is static
        #    per-run in v1.0; day/night light varies sinusoidally, deterministic)
        # PPIL 1.3: with day_night on, light comes from the fluid
        # circadian engine instead (smoothstep of solar elevation).
        phase_info = None
        if self.day_night and self.cycle is not None:
            phase_info = self.cycle.phase_at(self.step_count)
            hab_light = phase_info["light_level"]
        else:
            hab_light = 0.3 + 0.4 * (1 + __import__("math").sin(self.step_count / 10.0)) / 2
        tick_habitat = hab.model_copy(update={"light_level": round(hab_light, 3),
                                              "food_available": round(food_avail, 3)})
        # Virtual environments: advance compartment microclimate +
        # resources with the same fluid light the agents experience.
        if self.environments and self.env_system is not None:
            season_phase = (self._env_season_phase
                            + self.step_count / self._env_season_ticks) % 1.0
            self.env_system.tick(self.agents, hab_light,
                                 season_phase=season_phase)
        if self.osia and self.social_engine is not None:
            self.social_engine.begin_tick(self.step_count, self.agents)
        newborns: list[Agent] = []
        for agent in self.agents:
            if not agent.alive:
                continue
            # Population M3: deme from position; a change records a
            # migration event (measurement only).
            self._update_deme(agent)
            # The habitat this agent experiences this tick (its
            # deme's climate when zones are set; the shared tick
            # habitat otherwise — byte-identical without zones).
            agent_hab = self._habitat_for(agent, tick_habitat)
            # Virtual environments: the agent experiences its
            # compartment's microclimate/resources. This overrides
            # deme climate when both are set (compartments are the
            # finer-grained, live state). Comfort is recorded for
            # physiology coupling + DTO.
            env_comp = None
            env_comfort = None
            if self.environments and self.env_system is not None:
                env_comp = self.env_system.compartment_at(agent.x, agent.y)
                agent.compartment_id = env_comp.id
                env_comfort = self.env_system.comfort_for(
                    agent.species, env_comp)
                agent.env_comfort = env_comfort
                # Bounded experienced conditions: organisms buffer
                # microclimate by microhabitat choice (shelter, shade,
                # burrows), so physiology sees a damped version of
                # compartment extremes — true microclimate is still
                # reported and drives comfort/roaming. Without this,
                # a tundra/volcanic compartment is a death trap
                # before roaming can rescue the organism.
                experienced_temp = max(8.0, min(32.0,
                    tick_habitat.temperature_c
                    + (env_comp.temperature_c
                       - tick_habitat.temperature_c) * 0.55))
                agent_hab = agent_hab.model_copy(update={
                    "temperature_c": round(experienced_temp, 2),
                    "humidity": round(env_comp.humidity, 3),
                    "light_level": round(env_comp.light_level, 3),
                    "water_available": round(
                        (0.7 + 0.3 * env_comp.water)
                        if self.biodiversity
                        else 0.4 + 0.6 * env_comp.water, 3),
                    "food_available": round(
                        (0.7 + 0.3 * env_comp.food)
                        if self.biodiversity
                        else (0.45 + 0.55 * env_comp.food)
                        * self._density_food_factor, 3),
                    "shelter_available": round(env_comp.shelter, 3),
                    "vegetation_density": round(
                        env_comp.vegetation_density, 3)})
            # --- autopoiesis: lifecycle phase from physiology guards ----
            dormant = False
            if self.autopoiesis and agent.lc is not None:
                # One age counter: LifecycleState.age_ticks is authoritative
                # (evaluate_transition reads it); Agent.age_ticks mirrors it
                # for the render DTO.
                agent.lc.age_ticks += 1
                agent.age_ticks = agent.lc.age_ticks
                transition = _lc.evaluate_transition(
                    agent.lc, agent.state, self.step_count, agent.mutation_budget)
                if transition is not None:
                    phase, reason = transition
                    agent.lc.record(phase, self.step_count, reason)
                    self.autopoiesis_stats["phase_transitions"] += 1
                    self.autopoiesis_events.append(
                        {"step": self.step_count, "type": "phase_transition",
                         "agent": agent.id, "species": agent.species,
                         "phase": phase, "reason": reason})
                    if phase == Phase.MUTATE.value:
                        self._handle_mutate_boundary(agent)
                    elif phase == Phase.REPRODUCE.value:
                        # Evolution M1 replaces the adult-clone spawn with
                        # the full breeding pipeline (autonomous mate
                        # selection -> compatibility -> fertilization ->
                        # incubation -> stage-scaled juvenile).
                        if self.evolution:
                            child = self._handle_reproduce_evo(agent)
                        else:
                            child = self._handle_reproduce(agent)
                        if child is not None:
                            newborns.append(child)
                if agent.lc.phase == Phase.DORMANCY.value:
                    dormant = True
                    agent.lc.dormancy_ticks += 1
                    self.autopoiesis_stats["dormancy_ticks"] += 1
                # Canonical evolution (M3 Part B): a pending trigger
                # context is evaluated only in the MATURE phase —
                # through the lifecycle, never by a scheduler.
                if not dormant:
                    self._maybe_canonical_evolve(agent)
            # Senescence (M3, opt-in): genotype-blind demographic
            # turnover at the M1 seed-data lifespan. An adult that
            # reaches its lifespan dies and recycles, freeing cap
            # space so the population keeps breeding across
            # generations instead of saturating and freezing.
            if (self.senescence and agent.dev_stage == "adult"
                    and agent.age_ticks >= self._lifespan_for(agent.species)):
                agent.alive = False
                self.events.append({"step": self.step_count, "type": "death",
                                    "agent": agent.id, "species": agent.species,
                                    "cause": "senescence"})
                self._handle_recycle(agent)
                continue
            # --- evolution M1: eggs / embryos do not act ----------------
            # They rest at the nest on minimal physiology until the
            # incubation counter runs out; hatching is a stage event,
            # not a timer in the UI. Juveniles grow through stages.
            if self.evolution and agent.dev_stage in (
                    "fertilization", "embryonic", "incubation"):
                agent.incubation_left -= 1
                agent.dev_age += 1
                agent.state = step_physiology(
                    agent.state, agent.params, agent_hab,
                    intake=0.0, water_intake=0.0, activity=0.0, resting=True)
                if agent.incubation_left <= 0:
                    self._handle_hatching(agent)
                continue
            if self.evolution and agent.dev_stage in ("juvenile", "subadult"):
                self._advance_juvenile(agent)
            # 4. physiology
            threat = self._nearest_threat(agent) is not None
            activity = 0.7 if threat else 0.3
            if dormant:
                activity = 0.0
            # PPIL 1.3 day/night: fluid sleep/waking routine. Drive
            # from the species chronotype; personality persistence /
            # curiosity shape the transition rates. Threat arouses.
            sleep = None
            drive = 1.0
            asleep = False
            prev_injury = agent.state.injury
            prev_energy = agent.state.energy
            agent.tick_social_ids = []
            if self.day_night and self.cycle is not None:
                from .daynight import SleepState, chronotype_for
                if agent.sleep_state is None:
                    agent.sleep_state = SleepState()
                    agent.chronotype = chronotype_for(
                        agent.species).chronotype
                sleep = agent.sleep_state
                drive = self.cycle.activity_multiplier(
                    agent.chronotype or "diurnal", self.step_count)
                traits = (agent.personality.traits
                          if agent.personality is not None else {})
                sleep.update(
                    drive, energy=agent.state.energy,
                    fatigue=agent.state.fatigue,
                    persistence=traits.get("persistence", 0.5),
                    curiosity=traits.get("curiosity", 0.5),
                    threat=threat,
                    dt=240.0 / max(1, self.cycle.cycle_ticks))
                asleep = sleep.is_asleep and not threat
                if asleep:
                    activity = 0.02
                elif not dormant:
                    activity *= (0.15 + 0.85 * sleep.wakefulness) \
                        * (0.4 + 0.6 * drive)
            # OSIA: emotion update + memory recall + social context
            # (pipeline stage before behaviour selection).
            if self.osia and self.social_engine is not None and not dormant:
                self.social_engine.pre_decision(
                    agent, self.agents, self.step_count,
                    threat=threat, env_comfort=env_comfort, asleep=asleep)
            # 5-7. instinct + utility decision
            if self.genome_effects:
                rules = effective_rules(
                    agent.profile.behavior_rules,
                    agent.genome if agent.genome is not None else PolicyGenome(),
                    agent.state, threat=threat)
            else:
                rules = agent.profile.behavior_rules
            if self.personalities:
                # PPIL 1.2 opt-in: behaviour choice through the
                # personality utility modifier (exactly 1.0 for
                # instincts / under physiological constraint).
                from ..personality.engines.ecosystem_wiring import (
                    ensure_personality, personality_adjusted_rules)
                ensure_personality(agent, self.seed,
                                   registry=self.trait_registry)
                rules = personality_adjusted_rules(
                    rules, agent, in_place=self.genome_effects)
            if sleep is not None:
                # Sleep/circadian utility tilt (instincts unscaled).
                from .daynight import sleep_utility_factor
                from ..services.behavior_engine import INSTINCTS
                traits = (agent.personality.traits
                          if agent.personality is not None else None)
                for _i, r in enumerate(rules):
                    if r.behavior not in INSTINCTS:
                        factor = sleep_utility_factor(
                            r.behavior, sleep, drive, traits,
                            hunger=agent.state.hunger,
                            hydration=agent.state.hydration)
                        pref = max(0.0, min(1.0, r.preference * factor))
                        if self.genome_effects:
                            r.preference = pref
                        else:
                            rules[_i] = r.model_copy(
                                update={"preference": pref})
            if env_comfort is not None:
                # Environment utility tilt (instincts unscaled):
                # discomfort drives exploration/investigation toward
                # better habitat; comfort supports rest/social
                # behaviour. Bounded factors, preference only.
                from ..services.behavior_engine import INSTINCTS as _INST
                explore_factor = 1.0 + 0.6 * max(0.0, 0.55 - env_comfort)
                settle_factor = 0.9 + 0.25 * env_comfort
                def _env_factor(behavior: str) -> float:
                    if behavior in ("explore_territory",
                                    "investigate_environment"):
                        return explore_factor
                    if behavior in ("recover_energy", "social", "play",
                                    "groom"):
                        return settle_factor
                    return 1.0
                for _i, r in enumerate(rules):
                    if r.behavior not in _INST:
                        pref = max(0.0, min(1.0,
                            r.preference * _env_factor(r.behavior)))
                        if self.genome_effects:
                            r.preference = pref
                        else:
                            rules[_i] = r.model_copy(
                                update={"preference": pref})
            if self.osia and self.social_engine is not None:
                # OSIA emotion/relationship/facilitation tilt,
                # bounded 0.8..1.25, instincts unscaled.
                from ..services.behavior_engine import INSTINCTS as _INST2
                for _i, r in enumerate(rules):
                    if r.behavior not in _INST2:
                        pref = max(0.0, min(1.0, r.preference
                            * self.social_engine.utility_factor(
                                agent, r.behavior, self.agents)))
                        if self.genome_effects:
                            r.preference = pref
                        else:
                            rules[_i] = r.model_copy(
                                update={"preference": pref})
            if self.evolution and agent.learned_weights:
                # Social learning (M1): learned tendencies nudge the
                # preference of the observed behavior. Learned weights
                # are NOT the genome — they decay, are never inherited,
                # and only ever adjust a preference, never a rule.
                for _i, r in enumerate(rules):
                    pref = min(1.0, r.preference
                               + agent.learned_weights.get(
                                   r.behavior, 0.0) * 0.2)
                    if self.genome_effects:
                        r.preference = pref
                    else:
                        rules[_i] = r.model_copy(
                            update={"preference": pref})
            if asleep:
                # Asleep: rest, reduced responsiveness. Threat above
                # already forced arousal, so instinct still wins.
                decision = {"selected": "recover_energy"}
            else:
                decision = select_behavior(rules, agent.state,
                                           current=agent.current_behavior,
                                           threat=threat)
            agent.current_behavior = decision["selected"]
            if self.genome_effects:
                # Behavior is now load-bearing: intake only when the
                # organism actually forages/drinks — so a genome that
                # changes behavior changes measured fitness.
                intake = 0.10 if (agent.current_behavior == "seek_food"
                                  and agent.state.hunger > 0.5) else 0.0
                water_intake = 0.03 if (agent.current_behavior == "seek_water"
                                        and agent.state.hydration < 0.7) else 0.0
                if self.biodiversity:
                    # Resource abundance + frequency-dependent access
                    # + opportunistic drinking/foraging: recovery
                    # must be achievable in a few bouts, and a
                    # thirsty organism drinks when it finds water
                    # even mid-forage (single-behaviour gating was
                    # pinning mean hydration at 0.18).
                    access = self.bio_access_factor(agent.species)
                    if intake > 0:
                        intake = 0.12 * access
                    elif agent.state.hunger > 0.75 and \
                            agent.current_behavior == "seek_water":
                        intake = 0.08 * access
                    if water_intake > 0:
                        water_intake = 0.06 * access
                    elif agent.state.hydration < 0.45 and \
                            agent.current_behavior == "seek_food":
                        water_intake = 0.045 * access
            else:
                # Intake must exceed the highest per-tick cost (gyarados:
                # basal 0.02 + activity 0.10*0.7 = 0.09) or predators starve
                # in any sustained run. 0.10 intake when hungry is the
                # analytical foraging yield, gated by food availability.
                intake = 0.10 if agent.state.hunger > 0.5 else 0.0
                water_intake = 0.03 if agent.state.hydration < 0.7 else 0.0
            if asleep:
                intake = 0.0
                water_intake = 0.0
            # PPIL 1.3 sleep metabolic suppression: the sim energy
            # economy is tick-scale (basal ~0.01/tick), so a fluid
            # ~100-tick sleep bout at full basal cost would starve
            # any organism. Sleeping metabolism drops toward 15% of
            # basal (torpor-like analytical model), scaling fluidly
            # with wakefulness; water loss scales likewise.
            tick_params = agent.params
            metabolic = 1.0
            if sleep is not None:
                metabolic = 0.15 + 0.85 * sleep.wakefulness
            if metabolic < 0.99 or env_comfort is not None:
                # Sleep suppression and/or bounded environment
                # comfort coupling (basal x0.90..1.15, recovery
                # x0.85..1.20, water loss x0.85..1.20 — see
                # environment.niches.physiology_factors). Comfort
                # modulates at the margins only; intake and sleep
                # suppression remain dominant, so no starvation
                # pathway is introduced.
                updates: dict[str, float] = {}
                basal = agent.params.basal_metabolic_cost * metabolic
                water_loss = agent.params.water_loss_rate * metabolic
                recovery = agent.params.recovery_rate
                if env_comfort is not None:
                    from ..environment.niches import physiology_factors
                    factors = physiology_factors(env_comfort)
                    basal *= factors["basal_cost_factor"]
                    water_loss *= factors["water_loss_factor"]
                    recovery *= factors["recovery_factor"]
                updates["basal_metabolic_cost"] = basal
                updates["water_loss_rate"] = water_loss
                updates["recovery_rate"] = recovery
                tick_params = agent.params.model_copy(update=updates)
            agent.state = step_physiology(
                agent.state, tick_params, agent_hab,
                intake=intake,
                water_intake=water_intake,
                activity=activity,
                specialized_use=0.2 if agent.state.electrical_reserve
                and agent.state.electrical_reserve > 0.8 else 0.0,
                resting=dormant or asleep or activity < 0.1)
            if env_comp is not None and env_comfort is not None:
                # Bounded comfort->stress coupling + resource draw.
                if env_comfort >= 0.7:
                    agent.state.stress = max(
                        0.0, agent.state.stress - 0.002)
                elif env_comfort < 0.35:
                    agent.state.stress = min(
                        1.0, agent.state.stress + 0.004)
                if intake > 0 or water_intake > 0:
                    self.env_system.consume(
                        env_comp, food=intake / 0.10 if intake else 0.0,
                        water=water_intake / 0.03 if water_intake else 0.0)
            if self.autopoiesis and not dormant and agent.state.energy > 0.7 \
                    and (not self.evolution or agent.dev_stage == "adult"):
                # Reproductive drive builds 6x faster under energy surplus:
                # reproduction is surplus-gated, so a well-fed adult becomes
                # reproductively ready within a run instead of never.
                # Evolution M1: only adults build drive — juveniles never
                # enter the reproduce guard, so breeding stays adult-only
                # without a special case in the lifecycle.
                drive_rate = 0.005
                if self.biodiversity:
                    drive_rate *= self.bio_drive_factor(agent.species)
                if self.mortality:
                    drive_rate *= self.cap_drive_factor(agent.species)
                if self.carrying_capacity is not None:
                    # Resource-mediated drive build-up: well above the
                    # environmental reference
                    # organisms become reproductively ready more
                    # slowly (floor 25% of the base rate — pressure,
                    # not sterility).
                    drive_rate *= 0.35 + 0.65 * self._regulation_factor
                agent.state.reproductive_drive = min(
                    1.0, agent.state.reproductive_drive + drive_rate)
            if dormant:
                # Dormant organisms do not move, interact, or hunt.
                if agent.state.energy <= 0.0:
                    agent.alive = False
                    self.events.append({"step": self.step_count, "type": "death",
                                        "agent": agent.id, "species": agent.species})
                    self._handle_recycle(agent)
                continue
            # 8. movement / interactions (asleep agents neither move
            #    nor interact — reduced responsiveness while sleeping)
            if asleep:
                pass
            elif (self.evolution and agent.dev_stage == "adult"
                    and agent.state.reproductive_drive > 0.5):
                # Autonomous mate-seeking (M1): a reproductively ready
                # adult moves toward the nearest mature conspecific
                # instead of wandering — pairing is found by behavior,
                # not by hoping a mate happens to be within radius.
                self._move_toward_mate(agent, activity)
            elif (self.environments and self.env_system is not None
                    and not threat
                    and (agent.current_behavior != "recover_energy"
                         or (agent.env_comfort is not None
                             and agent.env_comfort < 0.5))
                    and self.env_system.roam_step(
                        agent, activity, self.rng)):
                # Preference-driven roaming toward niche-matched
                # compartments (same speed budget as _move). Threat
                # flight and rest keep legacy movement; mate-seeking
                # above still takes precedence.
                pass
            elif (self.environments and agent.env_comfort is not None
                    and agent.env_comfort >= 0.65):
                # Home-range fidelity: settled in good habitat, the
                # organism ranges locally instead of random-walking
                # out of its niche.
                speed = agent.params.max_speed_ms * activity * 0.15
                agent.x = max(0.0, min(100.0,
                    agent.x + self.rng.uniform(-speed, speed)))
                agent.y = max(0.0, min(100.0,
                    agent.y + self.rng.uniform(-speed, speed)))
            else:
                self._move(agent, activity)
            # 9-11. competition / predation / social / memory
            if not asleep:
                self._interact(agent)
                if self.osia and self.social_engine is not None:
                    self.social_engine.post_interaction(
                        agent, self.agents, self.step_count,
                        fed=intake > 0, drank=water_intake > 0,
                        threat=threat)
            # PPIL 1.3 tick-by-tick learning: personality-bearing
            # agents learn from this tick's outcomes (bounded deltas,
            # in place). "Some personalities": learning_fraction
            # selects a deterministic slice of attached agents.
            if (self.personality_learning and agent.alive
                    and agent.personality is not None):
                from ..personality.engines.tick_learning import (
                    TickSignals, apply_tick_learning, learns_this_run)
                if learns_this_run(agent.id, self.learning_fraction):
                    memory = None
                    from ..personality.persistence import data_dir
                    if data_dir() is not None:
                        from ..personality.memory.store import MEMORY
                        memory = MEMORY
                    summary = apply_tick_learning(
                        agent.personality,
                        TickSignals(
                            behavior=agent.current_behavior,
                            fed=intake > 0, drank=water_intake > 0,
                            hungry=agent.state.hunger > 0.5,
                            threat=threat,
                            injured=max(0.0, agent.state.injury
                                        - prev_injury),
                            social_ids=list(agent.tick_social_ids),
                            rested=asleep or agent.current_behavior
                            == "recover_energy",
                            rest_quality=max(0.0, min(1.0, (
                                agent.state.energy - prev_energy) * 20.0))
                            if asleep else 0.0,
                            activity_drive=drive,
                            phase=(phase_info["phase"]
                                   if phase_info else ""),
                            explored=agent.current_behavior in (
                                "investigate_environment",
                                "explore_territory")),
                        tick=self.step_count,
                        registry=self.trait_registry, memory=memory)
                    self.personality_stats["tick_learning_events"] += 1
                    if summary["significant"]:
                        self.personality_stats["significant_events"] += 1
                    self.personality_stats["crystallizations"] += len(
                        summary["crystallized"])
            # 12. population changes (death only when energy exhausted)
            if agent.state.energy <= 0.0:
                agent.alive = False
                self.events.append({"step": self.step_count, "type": "death",
                                    "agent": agent.id, "species": agent.species})
                self._handle_recycle(agent)
        self.agents.extend(newborns)
        if self.environments and self.env_system is not None:
            for child in newborns:
                comp = self.env_system.compartment_at(child.x, child.y)
                child.compartment_id = comp.id
                child.env_comfort = self.env_system.comfort_for(
                    child.species, comp)
        if self.osia and self.social_engine is not None:
            for child in newborns:
                self.social_engine.attach(child)
            # Consolidation: groups / traditions from relationship
            # affinity (periodic inside the engine).
            self.social_engine.consolidate(self.agents, self.step_count)
        # PPIL 1.3 social-learning ticks: periodic companion influence
        # (not every tick — efficiency), nearest conspecific model.
        if (self.personality_learning
                and self.step_count % self.social_learning_interval == 0):
            self._social_learning_tick()
        if (self.communication and self.communication_engine is not None
                and self.step_count % self._communication_interval == 0):
            self._communication_tick()
        self._biodiversity_rescue()
        self.metrics_history.append(self._metrics())

    def _communication_tick(self) -> None:
        """PUCP: bounded semantic events from behaviour context.

        Nearest living neighbour within earshot receives; one nearby
        observer may acquire the convention observationally. Purely
        observational — no behaviour/physiology/RNG effects.
        """
        from ..communication import intent_for_behavior
        alive = [a for a in self.agents if a.alive]
        sent = 0
        for agent in alive:
            if sent >= self._communication_max_events:
                break
            intent = intent_for_behavior(agent.current_behavior)
            if intent is None:
                continue
            neighbours = self._grid_neighbours(agent, 25.0, limit=2)
            if not neighbours or neighbours[0][0] > 25.0:
                continue
            receiver = neighbours[0][1]
            observers = [(o.id, o.species) for dist, o in neighbours[1:2]
                         if dist <= 25.0]
            context: dict[str, Any] = {
                "familiarity": min(1.0, abs(
                    agent.relationships.get(receiver.id, 0.0))),
                "compartment_id": agent.compartment_id or None,
            }
            if intent.target in ("food", "water", "shelter"):
                context["visible_target"] = intent.target
            if agent.personality is not None:
                disposition = getattr(agent.personality, "disposition", {})
                if isinstance(disposition, dict):
                    context["excitement"] = float(
                        disposition.get("excitement", 0.0) or 0.0)
            population = agent.compartment_id or agent.deme or "default"
            self.communication_engine.communicate(
                agent.id, agent.species, receiver.id, receiver.species,
                intent, tick=self.step_count, context=context,
                observers=observers, population=population)
            sent += 1

    def _social_learning_tick(self) -> None:
        from ..personality.engines.social_learning import (
            learn_from_companion)
        from ..personality.engines.tick_learning import learns_this_run
        learners = [a for a in self.agents if a.alive
                    and a.personality is not None
                    and learns_this_run(a.id, self.learning_fraction)]
        for agent in learners:
            best = None
            for dist, other in self._grid_neighbours(
                    agent, 15.0, limit=24):
                if other.species == agent.species \
                        and other.personality is not None:
                    best = other
                    break
            if best is not None:
                result = learn_from_companion(
                    agent.personality, best.personality, strength=0.2,
                    registry=self.trait_registry)
                agent.personality = result["individual"]
                self.personality_stats["social_learning_events"] += 1

    def _inherit_personality(self, child: Agent, parent_a: Agent,
                             parent_b: Agent | None) -> None:
        """PPIL 1.3: offspring inherit personality from sim parents
        (heredity engine; parent genomes read-only for BOLD/SOC
        modulation). Seeded lazy-attach remains the fallback when
        parents carry no personality."""
        if not self.personalities:
            return
        from ..personality.engines.ecosystem_wiring import (
            ensure_personality)
        from ..personality.engines.heredity import inherit_personality
        pa = ensure_personality(parent_a, self.seed,
                                registry=self.trait_registry)
        pb = (ensure_personality(parent_b, self.seed,
                                 registry=self.trait_registry)
              if parent_b is not None else pa)
        if pa is None or pb is None:
            return
        child_personality = inherit_personality(
            pa, pb, seed=self.seed,
            genome_a=getattr(parent_a, "synth_genome", None),
            genome_b=(getattr(parent_b, "synth_genome", None)
                      if parent_b is not None else
                      getattr(parent_a, "synth_genome", None)),
            index=self._agent_counter,
            registry=self.trait_registry)
        child_personality.individual_id = child.id
        child_personality.parent_ids = (
            [parent_a.id, parent_b.id] if parent_b is not None
            else [parent_a.id])
        child.personality = child_personality
        self.personality_stats["inherited_personalities"] += 1

    # -- autopoiesis helpers (only invoked when autopoiesis=True) --------
    def _handle_mutate_boundary(self, agent: Agent) -> None:
        """Propose one mutation, evaluate it in a shadow sim, adopt only
        on measured fitness improvement. Lazy import avoids a module
        cycle (selection imports this module)."""
        from ..autopoiesis.selection import evaluate_mutation
        if agent.lc is None or agent.genome is None or agent.mutation_budget <= 0:
            return
        # Bounded shadow-sim evaluations per tick (scale guard):
        # each evaluation runs two 60-step shadow sims; at 7,031
        # agents 59/tick cost ~10s. Excess proposals defer.
        if len(self.agents) <= 300:
            budget = [self.step_count, 100000]
            self._mutate_eval_budget = budget
        budget = getattr(self, "_mutate_eval_budget", None)
        if budget is None or budget[0] != self.step_count:
            budget = [self.step_count, 8]
            self._mutate_eval_budget = budget
        if budget[1] <= 0:
            return
        budget[1] -= 1
        patch, source = propose_mutation(agent.genome, agent.state, self.rng,
                                         source="rule_based")
        proposal_id = f"mut_{agent.id}_{self.step_count}"
        agent.lc.mutations_proposed += 1
        self.autopoiesis_stats["mutations_proposed"] += 1
        verdict = evaluate_mutation(agent.profile, agent.genome, patch,
                                    steps=60, seed=self.seed + self.step_count)
        if verdict["adopted"]:
            agent.genome = patch.apply_to(agent.genome)
            agent.lc.mutations_adopted += 1
            self.autopoiesis_stats["mutations_adopted"] += 1
            status = "adopted"
        else:
            agent.lc.mutations_rejected += 1
            self.autopoiesis_stats["mutations_rejected"] += 1
            status = "rejected"
        agent.mutation_budget -= 1
        self.autopoiesis_events.append(
            {"step": self.step_count, "type": "mutation_evaluated",
             "agent": agent.id, "species": agent.species,
             "proposal_id": proposal_id, "source": source, "status": status,
             "patch": patch.model_dump(), "fitness_delta": verdict["fitness_delta"],
             "reason": verdict["reason"]})

    def _handle_reproduce(self, agent: Agent) -> Agent | None:
        """Spawn one offspring with a recombined + mutated genome, capped
        by population multiplier and cooldown. Returns the newborn or None."""
        from ..autopoiesis.lineage import spawn_offspring_genome
        alive_now = self._alive_count_cached()
        if alive_now >= int(self._initial_population * MAX_POPULATION_MULTIPLIER):
            return None
        if agent.lc is None or agent.genome is None:
            return None
        child_genome, _patches = spawn_offspring_genome(agent.genome, self.rng)
        self._agent_counter += 1
        child_id = f"{agent.species}_{self._agent_counter:03d}"
        child = Agent(
            id=child_id, species=agent.species, profile=agent.profile,
            state=agent.profile.physiology.model_copy(deep=True),
            params=agent.profile.physiology_params.model_copy(deep=True),
            x=max(0.0, min(100.0, agent.x + self.rng.uniform(-5, 5))),
            y=max(0.0, min(100.0, agent.y + self.rng.uniform(-5, 5))),
            genome=child_genome,
            lc=LifecycleState(organism_id=child_id, species=agent.species),
            lineage_id=f"{agent.lineage_id}.c{self.step_count}",
            mutation_budget=MAX_MUTATIONS_PER_ORGANISM)
        # PPIL 1.3: single-parent (clone) inheritance.
        self._inherit_personality(child, agent, None)
        agent.state.reproductive_drive = 0.2  # spent; must rebuild
        agent.lc.last_repro_step = self.step_count
        agent.lc.offspring += 1
        self.autopoiesis_stats["offspring"] += 1
        self.regulation_stats["births"] += 1
        self.autopoiesis_events.append(
            {"step": self.step_count, "type": "reproduction",
             "agent": agent.id, "species": agent.species,
             "offspring": child_id, "lineage_id": child.lineage_id})
        return child

    def _handle_reproduce_evo(self, agent: Agent) -> Agent | None:
        """Milestone 1 breeding pipeline, run ONLY from the autopoiesis
        reproduce phase (never from a scheduler, cron, or UI timer).

        Autonomous mate selection (utility) -> compatibility guard ->
        fertilization -> an embryo that incubates at the nest and
        hatches into a stage-scaled juvenile. No pairing is ever
        forced: no viable mate, or a failed compatibility check,
        means no offspring and a recorded pairing failure.
        """
        from ..autopoiesis.lineage import create_lineage, recombine
        from ..autopoiesis.selection import random_mutation
        from ..evolution import development as _dev
        from ..evolution.models import OrganismDescriptor
        from ..evolution.parental_care import new_care_record
        from ..evolution.reproduction import (
            assign_sex, check_compatibility, genome_distance, inherit_params,
            select_mate,
        )
        from ..evolution.seed_data import get_species_row

        if agent.dev_stage != "adult":
            return None
        alive_now = self._alive_count_cached()
        if alive_now >= int(self._initial_population * MAX_POPULATION_MULTIPLIER):
            return None
        if agent.lc is None or agent.genome is None:
            return None
        row = get_species_row(agent.species)
        maturation = row.maturation_ticks if row else 40

        def _desc(other: Agent) -> OrganismDescriptor:
            from ..genetics.pedigree import PEDIGREE
            # Pair IBD lives on the CANDIDATE descriptor: ibd(seeker,
            # candidate). The seeker's own descriptor carries None —
            # ibd(seeker, seeker) is 1.0 (self), which must never be
            # read as a pair value (it blocked every pairing before
            # this guard: check_compatibility reads the pair IBD).
            return OrganismDescriptor(
                id=other.id, species=other.species, sex=other.sex,
                age_ticks=other.age_ticks, mature=other.age_ticks >= maturation,
                energy=other.state.energy, injury=other.state.injury,
                reproductive_drive=other.state.reproductive_drive,
                lineage_id=other.lineage_id,
                genome_distance=genome_distance(
                    agent.genome.utility_weights, other.genome.utility_weights)
                if agent.genome is not None and other.genome is not None else None,
                ibd=None if other is agent else PEDIGREE.ibd(agent.id, other.id),
                temperature_c=self._temperature_for(other),
                temp_tolerance_c=other.params.temp_tolerance_c,
                shelter_available=self.habitat.shelter_available)

        # Bounded mate candidates: nearest 24 eligible conspecifics
        # (was full-population scan + per-candidate IBD at scale).
        candidates: list[tuple[Agent, float]] = []
        for dist, other in self._grid_neighbours(agent, 25.0, limit=96):
            if other.species != agent.species or other.dev_stage != "adult":
                continue
            if other.age_ticks < maturation:
                continue
            if other.state.energy < 0.5 or other.state.reproductive_drive < 0.5:
                continue
            if (agent.sex not in ("unknown",) and other.sex not in ("unknown",)
                    and agent.sex == other.sex):
                continue
            candidates.append((other, dist))
            if len(candidates) >= 24:
                break
        seeker = _desc(agent)
        picked = select_mate(seeker, [(_desc(o), d) for o, d in candidates], self.rng)
        if picked is None:
            # A failed courtship still costs time: the cooldown applies
            # so the organism does not retry every tick (and the run
            # does not drown in pairing-failure events).
            agent.lc.last_repro_step = self.step_count
            self.evolution_stats["pairing_failures"] += 1
            self.evolution_events.append(
                {"step": self.step_count, "type": "pairing_failed",
                 "agent": agent.id, "species": agent.species,
                 "reason": "no candidate cleared the mate-utility floor"})
            return None
        mate = next(o for o, _ in candidates if o.id == picked.candidate_id)
        compat = check_compatibility(seeker, _desc(mate))
        if not compat.compatible:
            agent.lc.last_repro_step = self.step_count
            self.evolution_stats["pairing_failures"] += 1
            self.evolution_events.append(
                {"step": self.step_count, "type": "pairing_failed",
                 "agent": agent.id, "species": agent.species,
                 "mate": mate.id, "blocks": compat.blocks})
            return None
        # Fertilization (M2): the synthetic genotype segregates
        # (Mendelian, seeded) and the trait map computes the
        # offspring's physiology parameters; the policy genome is
        # recombined exactly as in v1.1, with the genotype's
        # boldness/sociability overrides applied afterwards (the
        # genotype never writes utility weights or behavior costs).
        # Defensive: a parent without a recorded genome (e.g. a
        # lineage created outside the sim) gets a founder draw.
        if agent.synth_genome is None:
            from ..genetics import genome as _founder_genome
            agent.synth_genome = _founder_genome.founder_genotype(
                agent.species, self.rng, organism_id=agent.id, seed=self.seed)
        if mate.synth_genome is None:
            from ..genetics import genome as _founder_genome
            mate.synth_genome = _founder_genome.founder_genotype(
                mate.species, self.rng, organism_id=mate.id, seed=self.seed)
        child_params, child_synth, locus_events, pers_overrides, _trace = inherit_params(
            agent.synth_genome, mate.synth_genome,
            agent.base_params or agent.params,
            mate.base_params or mate.params,
            self.rng, mode="sexual",
            personality_a=agent.genome.personality if agent.genome else None,
            personality_b=mate.genome.personality if mate.genome else None)
        child_genome = recombine(agent.genome, mate.genome, self.rng)
        for _ in range(2):
            child_genome = random_mutation(
                self.rng, reason="inherited variation").apply_to(child_genome)
        child_genome.personality.update(pers_overrides)
        self._agent_counter += 1
        child_id = f"{agent.species}_{self._agent_counter:03d}"
        child_synth.organism_id = child_id
        # M3: the pedigree generation is the depth (max parent
        # generation + 1), not a hardcoded 1 — multi-generation
        # runs need real generations for allele-frequency
        # trajectories, selection response, and divergence. (M1/M2
        # never read the sim's generation depth, so this changes
        # no earlier gate: heritability regresses on parent links,
        # not on the generation number.)
        from ..genetics import pedigree as _pedigree_gen
        _agent_rec = _pedigree_gen.PEDIGREE.get(agent.id)
        _mate_rec = _pedigree_gen.PEDIGREE.get(mate.id)
        child_generation = max(
            _agent_rec.generation if _agent_rec is not None else 0,
            _mate_rec.generation if _mate_rec is not None else 0) + 1
        child_synth.generation = child_generation
        incubation = row.incubation_ticks if row else 20
        child = Agent(
            id=child_id, species=agent.species, profile=agent.profile,
            state=agent.profile.physiology.model_copy(deep=True),
            params=_dev.apply_stage_scaling(child_params, "embryonic"),
            x=max(0.0, min(100.0, agent.x + self.rng.uniform(-5, 5))),
            y=max(0.0, min(100.0, agent.y + self.rng.uniform(-5, 5))),
            genome=child_genome,
            lc=LifecycleState(organism_id=child_id, species=agent.species),
            lineage_id="",
            mutation_budget=MAX_MUTATIONS_PER_ORGANISM,
            sex=assign_sex(agent.species, self.rng),
            dev_stage="embryonic", incubation_left=incubation,
            base_params=child_params, parents=(agent.id, mate.id),
            care_from=(agent.id, mate.id),
            synth_genome=child_synth, deme=agent.deme)
        rec = create_lineage(child_id, agent.species, child_genome,
                             step=self.step_count,
                             parent_lineage_id=agent.lineage_id,
                             generation=child_generation)
        child.lineage_id = rec.lineage_id
        # Pedigree: record the birth (genotype, trait values, mutation
        # events) in the tskit store — the tree sequence is the pedigree.
        from ..genetics import pedigree as _pedigree
        from ..genetics import traits as _traits
        from ..genetics.models import BirthRecord
        base_pers = (agent.profile.personality.boldness
                     if agent.profile.personality is not None else 0.5)
        _pedigree.PEDIGREE.record_birth(BirthRecord(
            organism_id=child_id, species=agent.species,
            parents=[agent.id, mate.id], lineage_id=rec.lineage_id,
            generation=child_generation, birth_step=self.step_count, seed=self.seed,
            genotype=child_synth,
            trait_values=_traits.trait_values(
                child_synth, agent.profile.physiology_params, base_pers),
            parent_traits={
                agent.id: _traits.trait_values(
                    agent.synth_genome, agent.profile.physiology_params,
                    base_pers),
                mate.id: _traits.trait_values(
                    mate.synth_genome, mate.profile.physiology_params,
                    base_pers)},
            mutation_events=locus_events, mode="sexual",
            deme=agent.deme))
        self.genetics_stats["births_recorded"] += 1
        self.genetics_stats["locus_mutations"] += len(locus_events)
        care_level = {"none": 0.0, "low": 0.3, "moderate": 0.6, "high": 0.9}.get(
            row.parental_care if row else "moderate", 0.5)
        self._care[child_id] = new_care_record(
            child_id, [agent.id, mate.id], care_level)
        agent.state.reproductive_drive = 0.2
        mate.state.reproductive_drive = 0.2
        agent.lc.last_repro_step = self.step_count
        if mate.lc is not None:
            mate.lc.last_repro_step = self.step_count
        agent.lc.offspring += 1
        self.autopoiesis_stats["offspring"] += 1
        self.regulation_stats["births"] += 1
        self.evolution_stats["pairings"] += 1
        self.evolution_stats["fertilizations"] += 1
        self.evolution_events.append(
            {"step": self.step_count, "type": "pairing",
             "agent": agent.id, "mate": mate.id, "species": agent.species,
             "mate_utility": picked.utility})
        self.evolution_events.append(
            {"step": self.step_count, "type": "fertilization",
             "agent": agent.id, "mate": mate.id, "species": agent.species,
             "offspring": child_id, "lineage_id": child.lineage_id,
             "incubation_ticks": incubation, "sex": child.sex,
             "genotype": child_synth.summary(),
             "locus_mutations": len(locus_events),
             "inherited_temp_tolerance_c": round(child_params.temp_tolerance_c, 2),
             "seed": self.seed})
        # PPIL 1.3: offspring inherit personality from both sim parents.
        self._inherit_personality(child, agent, mate)
        return child

    def _handle_hatching(self, agent: Agent) -> None:
        """Embryo -> juvenile: stage-scaled physiology, never adult."""
        from ..evolution import development as _dev
        agent.dev_stage = "juvenile"
        agent.dev_age = 0
        agent.state = _dev.juvenile_state(agent.state)
        agent.params = _dev.apply_stage_scaling(
            agent.base_params or agent.profile.physiology_params, "juvenile")
        self.evolution_stats["hatchings"] += 1
        self.evolution_stats["juveniles"] += 1
        self.evolution_events.append(
            {"step": self.step_count, "type": "hatching",
             "agent": agent.id, "species": agent.species,
             "parents": list(agent.parents),
             "stage_physiology": {"energy": round(agent.state.energy, 2),
                                  "max_speed_ms": round(agent.params.max_speed_ms, 2),
                                  "temp_tolerance_c": round(agent.params.temp_tolerance_c, 2)}})

    def _advance_juvenile(self, agent: Agent) -> None:
        """Juvenile growth: parental care + stage advance by age."""
        from ..evolution import development as _dev
        from ..evolution.parental_care import tick_care
        from ..evolution.seed_data import get_species_row
        row = get_species_row(agent.species)
        maturation = row.maturation_ticks if row else 60
        care = self._care.get(agent.id)
        if care is not None and care.active:
            parent = next((a for a in self.agents
                           if a.id in agent.care_from and a.alive), None)
            if parent is not None:
                dist = abs(parent.x - agent.x) + abs(parent.y - agent.y)
                report = tick_care(care, agent.state, parent.state.energy,
                                   parent_near=dist <= 15.0,
                                   parent_behavior=parent.current_behavior)
                if report["fed"]:
                    parent.state.energy = max(0.0, parent.state.energy - 0.08)
                    self.evolution_stats["care_feedings"] += 1
                if report["learned"]:
                    agent.learned_weights[report["learned"]] = \
                        care.learned_weights.get(report["learned"], 0.0)
        if agent.dev_stage == "juvenile" and agent.age_ticks >= maturation - 10:
            agent.dev_stage = "subadult"
            agent.params = _dev.apply_stage_scaling(agent.base_params, "subadult")
            self.evolution_events.append(
                {"step": self.step_count, "type": "development",
                 "agent": agent.id, "species": agent.species, "stage": "subadult"})
        elif agent.dev_stage == "subadult" and agent.age_ticks >= maturation:
            agent.dev_stage = "adult"
            agent.params = (agent.base_params.model_copy(deep=True)
                            if agent.base_params is not None else agent.params)
            self.evolution_stats["maturations"] += 1
            self.evolution_events.append(
                {"step": self.step_count, "type": "maturation",
                 "agent": agent.id, "species": agent.species,
                 "note": "reproductive maturity reached; adult physiology restored"})

    def _handle_recycle(self, agent: Agent) -> None:
        """Return a dead organism's biomass to the nutrient pool."""
        if not self.autopoiesis or agent.recycled or agent.lc is None:
            return
        agent.recycled = True
        weight = agent.profile.canonical_data.weight_kg
        biomass = _lc.recycled_biomass_kg(weight, agent.state.energy)
        self.nutrient_pool += biomass
        agent.lc.recycled_biomass_kg = biomass
        agent.lc.record(Phase.RECYCLE.value, self.step_count,
                        f"recycled {biomass} kg biomass to nutrient pool")
        self.autopoiesis_stats["recycled_biomass_kg"] = round(
            self.autopoiesis_stats["recycled_biomass_kg"] + biomass, 3)
        self.autopoiesis_events.append(
            {"step": self.step_count, "type": "recycle", "agent": agent.id,
             "species": agent.species, "biomass_kg": biomass,
             "nutrient_pool_kg": round(self.nutrient_pool, 3)})

    # prey species -> predator species (exact inverse of
    # PREDATOR_PREY; step-cost pass 2026-12-15: species with no
    # predators — the bulk of the living world — previously scanned
    # every agent every tick to learn that).
    _PREY_PREDATORS: dict[str, set[str]] = {}
    for _pred, _prey in PREDATOR_PREY.items():
        for _p in _prey:
            _PREY_PREDATORS.setdefault(_p, set()).add(_pred)



    def _alive_count_cached(self) -> int:
        cache = getattr(self, "_alive_count_cache", None)
        if cache is not None and cache[0] == self.step_count:
            return cache[1]
        count = sum(1 for a in self.agents if a.alive)
        self._alive_count_cache = (self.step_count, count)
        return count

    def _grid_neighbours(self, agent: Agent, radius: float,
                         limit: int | None = None
                         ) -> list[tuple[float, Agent]]:
        """Nearest neighbours via per-tick grid (bounded work at
        scale; deterministic (distance, id) order). Falls back to
        exact scan when no tick grid exists (direct calls)."""
        grid = getattr(self, "_tick_grid", None)
        if grid is None:
            found = [(abs(o.x - agent.x) + abs(o.y - agent.y), o)
                     for o in self.agents
                     if o is not agent and o.alive
                     and abs(o.x - agent.x) + abs(o.y - agent.y) <= radius]
        else:
            cell = 5.0
            cx, cy = int(agent.x // cell), int(agent.y // cell)
            found = []
            max_ring = int(radius // cell) + 1
            for ring in range(max_ring + 1):
                for dx in range(-ring, ring + 1):
                    for dy in range(-ring, ring + 1):
                        if max(abs(dx), abs(dy)) != ring:
                            continue
                        for o in grid.get((cx + dx, cy + dy), ()):
                            if o is agent or not o.alive:
                                continue
                            dist = abs(o.x - agent.x) + abs(o.y - agent.y)
                            if dist <= radius:
                                found.append((dist, o))
                if limit is not None and len(found) >= limit:
                    kth = sorted(d for d, _o in found)[limit - 1]
                    if kth <= max(0.0, ring * cell - cell):
                        break
        if len(self.agents) <= 300:
            # Legacy exact semantics/order at small scale (parity).
            order = {a.id: i for i, a in enumerate(self.agents)}
            found.sort(key=lambda t: order[t[1].id])
            return found
        found.sort(key=lambda t: (t[0], t[1].id))
        return found[:limit] if limit is not None else found

    def _nearest_threat(self, agent: Agent) -> Agent | None:
        predator_species = self._PREY_PREDATORS.get(agent.species)
        if not predator_species:
            return None
        alive_species = getattr(self, "_alive_species_cache", None)
        if alive_species is not None and \
                predator_species.isdisjoint(alive_species):
            return None
        for _dist, other in self._grid_neighbours(agent, 30.0, limit=32):
            if other.species in predator_species and \
                    abs(other.x - agent.x) < 15 and \
                    abs(other.y - agent.y) < 15:
                return other
        return None

    def _move_toward_mate(self, agent: Agent, activity: float) -> None:
        """Directed movement toward the nearest mature conspecific.

        Same speed budget as _move; only the direction is purposeful.
        Falls back to the random walk when no conspecific is near
        enough to be worth pursuing (60 units).
        """
        target = None
        best = 61.0
        grid = getattr(self, "_tick_grid", None)
        if grid is None:
            pool = self.agents
            for other in pool:
                if other is agent or not other.alive:
                    continue
                if other.species != agent.species or other.dev_stage != "adult":
                    continue
                d = abs(other.x - agent.x) + abs(other.y - agent.y)
                if d < best:
                    best, target = d, other
        else:
            cx, cy = int(agent.x // 5.0), int(agent.y // 5.0)
            for ring in range(13):
                for dx in range(-ring, ring + 1):
                    for dy in range(-ring, ring + 1):
                        if max(abs(dx), abs(dy)) != ring:
                            continue
                        for other in grid.get((cx + dx, cy + dy), ()):
                            if other is agent or not other.alive:
                                continue
                            if other.species != agent.species \
                                    or other.dev_stage != "adult":
                                continue
                            d = abs(other.x - agent.x) + abs(other.y - agent.y)
                            if d < best:
                                best, target = d, other
                if target is not None and best <= max(0.0, ring * 5.0 - 5.0):
                    break
        if target is None:
            self._move(agent, activity)
            return
        speed = agent.params.max_speed_ms * activity * 0.5
        dx = target.x - agent.x
        dy = target.y - agent.y
        norm = max(1e-6, (abs(dx) + abs(dy)))
        agent.x = max(0.0, min(100.0, agent.x + speed * dx / norm))
        agent.y = max(0.0, min(100.0, agent.y + speed * dy / norm))

    def _move(self, agent: Agent, activity: float) -> None:
        speed = agent.params.max_speed_ms * activity * 0.5
        agent.x = max(0.0, min(100.0, agent.x + self.rng.uniform(-speed, speed)))
        agent.y = max(0.0, min(100.0, agent.y + self.rng.uniform(-speed, speed)))

    def _interact(self, agent: Agent) -> None:
        # Bounded neighbours via per-tick grid (was O(n^2): every
        # agent scanned all 7,031). Nearest 16 within radius 5.
        grid = getattr(self, "_tick_grid", None)
        if grid is None:
            candidates = self.agents
        else:
            cx, cy = int(agent.x // 5.0), int(agent.y // 5.0)
            candidates = []
            for dx in (-1, 0, 1):
                for dy in (-1, 0, 1):
                    candidates.extend(grid.get((cx + dx, cy + dy), ()))
        near = []
        for other in candidates:
            if other is agent or not other.alive:
                continue
            dist = abs(other.x - agent.x) + abs(other.y - agent.y)
            if dist <= 5:
                near.append((dist, other.id, other))
        if len(self.agents) <= 300:
            order = {a.id: i for i, a in enumerate(self.agents)}
            near.sort(key=lambda t: order[t[2].id])
            near = near[:100000]
        else:
            near.sort(key=lambda t: (t[0], t[1]))
            near = near[:16]
        for _dist, _oid, other in near:
            # Predation: agent is prey of other (other is the predator).
            if agent.species in PREDATOR_PREY.get(other.species, set()):
                agent.state.injury = min(1.0, agent.state.injury + 0.3)
                other.state.energy = min(1.0, other.state.energy + 0.1)
                other.state.hunger = max(0.0, other.state.hunger - 0.2)
                self.events.append({"step": self.step_count, "type": "predation",
                                    "predator": other.id, "prey": agent.id})
                if agent.state.injury >= 1.0:
                    agent.alive = False
                    self.events.append({"step": self.step_count, "type": "death",
                                        "agent": agent.id, "species": agent.species})
                    self._handle_recycle(agent)
                    return
            elif other.species == agent.species:
                key = other.id
                agent.relationships[key] = min(
                    1.0, agent.relationships.get(key, 0.3) + 0.05)
                agent.state.social_need = max(0.0, agent.state.social_need - 0.05)
                if self.personality_learning:
                    agent.tick_social_ids.append(other.id)
        if len(agent.relationships) > 48:
            agent.relationships = dict(sorted(
                agent.relationships.items(),
                key=lambda kv: -kv[1])[:32])

    def _metrics(self) -> dict[str, Any]:
        alive = [a for a in self.agents if a.alive]
        by_species: dict[str, int] = {}
        for a in alive:
            by_species[a.species] = by_species.get(a.species, 0) + 1
        def avg(attr: str) -> float:
            return round(sum(getattr(a.state, attr) for a in alive) / len(alive), 4) \
                if alive else 0.0
        metrics = {"step": self.step_count, "population": len(alive),
                "by_species": by_species,
                "avg_energy": avg("energy"), "avg_stress": avg("stress"),
                "avg_hunger": avg("hunger"), "avg_fatigue": avg("fatigue"),
                "predation_events": sum(1 for e in self.events
                                        if e["type"] == "predation")}
        if self.day_night and self.cycle is not None:
            phase = self.cycle.phase_at(self.step_count)
            metrics["day_night"] = {
                "phase": phase["phase"], "hour": phase["hour"],
                "light_level": phase["light_level"],
                "asleep": sum(1 for a in alive
                              if a.sleep_state is not None
                              and a.sleep_state.is_asleep)}
        if self.environments and self.env_system is not None:
            summary = self.env_system.summary(alive)
            metrics["environment"] = {
                "mean_comfort": summary["mean_comfort"],
                "migrations": summary["stats"]["migrations"],
                "occupied_compartments": len(summary["occupancy"])}
        if self.carrying_capacity is not None:
            metrics["regulation"] = {
                "carrying_capacity": self.carrying_capacity,
                "density": round(len(alive) / self.carrying_capacity, 4),
                "factor": round(self.regulation_factor(len(alive)), 4),
                "births": self.regulation_stats["births"]}
        if self.biodiversity:
            self._refresh_species_share()
            metrics["biodiversity"] = {
                "shannon_index": self.diversity_index(),
                "species_present": len(by_species),
                "dominant_share": round(
                    max(self._species_share.values(), default=0.0), 4),
                "shares": {k: round(v, 4) for k, v in
                           sorted(self._species_share.items())},
                "reintroductions":
                    self.biodiversity_stats["reintroductions"],
                "mechanism": "resource abundance + niche "
                             "differentiation + frequency-dependent "
                             "access/drive + seed-bank rescue",
            }
        if self.mortality:
            metrics["mortality"] = {
                "species_cap": self.species_cap,
                "elapsed_ticks": self._mortality_ticks,
                "phase_in_ticks": self._mort_phase_in,
                "stats": dict(self.mortality_stats),
                "infected": sum(1 for a in alive
                                if a.health_status == "infected"),
                "over_cap": {sp: c for sp, c in sorted(by_species.items())
                             if c > self.species_cap},
                "mechanism": "aging + natural death + density-dependent "
                             "disease + per-species soft cap (emergent, "
                             "no hard cull, births never gated)"}
        if self.osia and self.social_engine is not None:
            social = self.social_engine.summary()
            metrics["social"] = {
                "relationships": social["relationships"],
                "groups": len(social["groups"]),
                "traditions": len(social["traditions"]),
                "stats": social["stats"]}
        return metrics

    def run(self, steps: int) -> dict[str, Any]:
        for _ in range(steps):
            self.step()
        out: dict[str, Any] = {"steps_run": self.step_count,
                "metrics": self.metrics_history[-1] if self.metrics_history else {},
                "metrics_history": self.metrics_history,
                "events": self.events,
                "final_states": [a.to_dict() for a in self.agents]}
        if self.autopoiesis:
            out["autopoiesis"] = {
                "stats": self.autopoiesis_stats,
                "events": self.autopoiesis_events,
                "nutrient_pool_kg": round(self.nutrient_pool, 3),
                "final_phases": {a.id: a.lc.phase for a in self.agents if a.lc},
            }
        if self.evolution:
            out["evolution"] = {
                "stats": self.evolution_stats,
                "events": self.evolution_events,
                "final_development": {
                    a.id: {"species": a.species, "stage": a.dev_stage,
                           "sex": a.sex, "parents": list(a.parents)}
                    for a in self.agents if a.parents or a.dev_stage != "adult"},
            }
            # Genetics M2: births recorded in the tskit pedigree,
            # locus mutations, and the final genotypes.
            from ..genetics.pedigree import PEDIGREE
            out["genetics"] = {
                "stats": dict(self.genetics_stats),
                "pedigree": PEDIGREE.stats(),
                "final_genotypes": {
                    a.id: a.synth_genome.summary()
                    for a in self.agents if a.synth_genome is not None},
            }
        if self.personalities:
            out["personality_learning"] = {
                "enabled": self.personality_learning,
                "learning_fraction": self.learning_fraction,
                "stats": dict(self.personality_stats),
            }
        if self.day_night and self.cycle is not None:
            out["day_night"] = {
                "cycle_ticks": self.cycle.cycle_ticks,
                "start_hour": self.cycle.start_hour,
                "current": self.cycle.phase_at(self.step_count),
                "chronotypes": {a.id: a.chronotype for a in self.agents
                                if a.chronotype},
            }
        if self.environments and self.env_system is not None:
            out["environment"] = self.env_system.summary(self.agents)
        if self.osia and self.social_engine is not None:
            out["social"] = self.social_engine.summary()
        return out
