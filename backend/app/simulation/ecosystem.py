"""Agent-based ecological simulation (spec §13).

Mesa 3 is the preferred foundation; if Mesa is not installed the engine
falls back to a deterministic pure-Python scheduler with identical
semantics (seeded RNG, fixed agent order, same tick pipeline), so
simulations stay reproducible everywhere. Determinism: same seed +
same config => identical metrics.
"""
from __future__ import annotations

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
                "emergent_traits": self.personality.emergent_traits}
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
                 personalities: bool = False):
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
        remain hard constraints). Default False: bit-identical."""
        # Normalize first: evolution implies the lifecycle, so every
        # later `if autopoiesis:` in this constructor sees it.
        autopoiesis = autopoiesis or evolution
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
        # Senescence M3 (inert when False): genotype-blind
        # demographic turnover at the M1 seed-data lifespan.
        self.senescence = senescence
        self._lifespans: dict[str, int] = {}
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
            attach_personalities(self)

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
    def step(self) -> None:
        self.step_count += 1
        hab = self.habitat
        # Recycled biomass feeds back as food (autopoiesis only; v1.0
        # habitat is untouched when disabled).
        food_avail = hab.food_available
        if self.autopoiesis and self.nutrient_pool > 0:
            food_avail = min(1.0, food_avail + min(0.3, self.nutrient_pool * 0.02))
        # 1-3. environment / resources / sensory inputs (habitat is static
        #    per-run in v1.0; day/night light varies sinusoidally, deterministic)
        hab_light = 0.3 + 0.4 * (1 + __import__("math").sin(self.step_count / 10.0)) / 2
        tick_habitat = hab.model_copy(update={"light_level": round(hab_light, 3),
                                              "food_available": round(food_avail, 3)})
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
                ensure_personality(agent, self.seed)
                rules = personality_adjusted_rules(rules, agent)
            if self.evolution and agent.learned_weights:
                # Social learning (M1): learned tendencies nudge the
                # preference of the observed behavior. Learned weights
                # are NOT the genome — they decay, are never inherited,
                # and only ever adjust a preference, never a rule.
                rules = [r.model_copy(update={"preference": min(
                    1.0, r.preference + agent.learned_weights.get(r.behavior, 0.0) * 0.2)})
                    for r in rules]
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
            else:
                # Intake must exceed the highest per-tick cost (gyarados:
                # basal 0.02 + activity 0.10*0.7 = 0.09) or predators starve
                # in any sustained run. 0.10 intake when hungry is the
                # analytical foraging yield, gated by food availability.
                intake = 0.10 if agent.state.hunger > 0.5 else 0.0
                water_intake = 0.03 if agent.state.hydration < 0.7 else 0.0
            agent.state = step_physiology(
                agent.state, agent.params, agent_hab,
                intake=intake,
                water_intake=water_intake,
                activity=activity,
                specialized_use=0.2 if agent.state.electrical_reserve
                and agent.state.electrical_reserve > 0.8 else 0.0,
                resting=dormant or activity < 0.1)
            if self.autopoiesis and not dormant and agent.state.energy > 0.7 \
                    and (not self.evolution or agent.dev_stage == "adult"):
                # Reproductive drive builds 6x faster under energy surplus:
                # reproduction is surplus-gated, so a well-fed adult becomes
                # reproductively ready within a run instead of never.
                # Evolution M1: only adults build drive — juveniles never
                # enter the reproduce guard, so breeding stays adult-only
                # without a special case in the lifecycle.
                agent.state.reproductive_drive = min(
                    1.0, agent.state.reproductive_drive + 0.005)
            if dormant:
                # Dormant organisms do not move, interact, or hunt.
                if agent.state.energy <= 0.0:
                    agent.alive = False
                    self.events.append({"step": self.step_count, "type": "death",
                                        "agent": agent.id, "species": agent.species})
                    self._handle_recycle(agent)
                continue
            # 8. movement / interactions
            if (self.evolution and agent.dev_stage == "adult"
                    and agent.state.reproductive_drive > 0.5):
                # Autonomous mate-seeking (M1): a reproductively ready
                # adult moves toward the nearest mature conspecific
                # instead of wandering — pairing is found by behavior,
                # not by hoping a mate happens to be within radius.
                self._move_toward_mate(agent, activity)
            else:
                self._move(agent, activity)
            # 9-11. competition / predation / social / memory
            self._interact(agent)
            # 12. population changes (death only when energy exhausted)
            if agent.state.energy <= 0.0:
                agent.alive = False
                self.events.append({"step": self.step_count, "type": "death",
                                    "agent": agent.id, "species": agent.species})
                self._handle_recycle(agent)
        self.agents.extend(newborns)
        self.metrics_history.append(self._metrics())

    # -- autopoiesis helpers (only invoked when autopoiesis=True) --------
    def _handle_mutate_boundary(self, agent: Agent) -> None:
        """Propose one mutation, evaluate it in a shadow sim, adopt only
        on measured fitness improvement. Lazy import avoids a module
        cycle (selection imports this module)."""
        from ..autopoiesis.selection import evaluate_mutation
        if agent.lc is None or agent.genome is None or agent.mutation_budget <= 0:
            return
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
        alive_now = sum(1 for a in self.agents if a.alive)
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
        agent.state.reproductive_drive = 0.2  # spent; must rebuild
        agent.lc.last_repro_step = self.step_count
        agent.lc.offspring += 1
        self.autopoiesis_stats["offspring"] += 1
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
        alive_now = sum(1 for a in self.agents if a.alive)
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

        candidates: list[tuple[Agent, float]] = []
        for other in self.agents:
            if other is agent or not other.alive:
                continue
            if other.species != agent.species or other.dev_stage != "adult":
                continue
            if other.age_ticks < maturation:
                continue
            if other.state.energy < 0.5 or other.state.reproductive_drive < 0.5:
                continue
            if (agent.sex not in ("unknown",) and other.sex not in ("unknown",)
                    and agent.sex == other.sex):
                continue
            dist = abs(other.x - agent.x) + abs(other.y - agent.y)
            if dist > 25.0:
                continue
            candidates.append((other, dist))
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

    def _nearest_threat(self, agent: Agent) -> Agent | None:
        predators = PREDATOR_PREY
        for other in self.agents:
            if other is agent or not other.alive:
                continue
            if agent.species in predators.get(other.species, set()):
                if abs(other.x - agent.x) < 15 and abs(other.y - agent.y) < 15:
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
        for other in self.agents:
            if other is agent or not other.alive:
                continue
            if other.species != agent.species or other.dev_stage != "adult":
                continue
            d = abs(other.x - agent.x) + abs(other.y - agent.y)
            if d < best:
                best, target = d, other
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
        for other in self.agents:
            if other is agent or not other.alive:
                continue
            dist = abs(other.x - agent.x) + abs(other.y - agent.y)
            if dist > 5:
                continue
            # Predation: agent is prey of other (other is the predator).
            # Predator gains energy, prey takes injury (analytical).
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
            # Social bonding between conspecifics.
            elif other.species == agent.species:
                key = other.id
                agent.relationships[key] = min(
                    1.0, agent.relationships.get(key, 0.3) + 0.05)
                agent.state.social_need = max(0.0, agent.state.social_need - 0.05)

    def _metrics(self) -> dict[str, Any]:
        alive = [a for a in self.agents if a.alive]
        by_species: dict[str, int] = {}
        for a in alive:
            by_species[a.species] = by_species.get(a.species, 0) + 1
        def avg(attr: str) -> float:
            return round(sum(getattr(a.state, attr) for a in alive) / len(alive), 4) \
                if alive else 0.0
        return {"step": self.step_count, "population": len(alive),
                "by_species": by_species,
                "avg_energy": avg("energy"), "avg_stress": avg("stress"),
                "avg_hunger": avg("hunger"), "avg_fatigue": avg("fatigue"),
                "predation_events": sum(1 for e in self.events
                                        if e["type"] == "predation")}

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
        return out
