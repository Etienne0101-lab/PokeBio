"""Rule-based + curated biological analogue generation (Gen 1 scale-up).

The original 10 benchmark species keep their hand-seeded analogues in
analogue_engine.SEEDED_ANALOGUES (sourced summaries, high evidence
quality). This module extends coverage to the other 141 Gen 1 species
with HONEST LABELLING on every row:

  * provenance: "curated" (hand-checked body-plan/ecology mapping
    written for this scale-up) or "rule_based_inference" (derived
    mechanically from type / genus / habitat keywords).
  * confidence: "moderate" or "low". Nothing here is presented as
    established science; scores are ranking aids with deliberately
    modest evidence_quality, well below the seeded originals.
  * rationale: one clause saying why the mapping was made.
  * classification: direct | functional | speculative, per
    characteristic. Fantastical mechanisms (open flame, psychic
    powers, ghosthood, dragonhood) are speculative or explicitly
    recorded as having no analogue.

Species with no sensible biological analogue are recorded in
NO_ANALOGUE with a reason instead of being forced into a mapping.

Generation is deterministic: same canonical metadata in, same rows
out. backend/scripts/generate_analogues.py materialises the rows to
backend/data/generated_analogues.json, which analogue_engine loads.
"""
from __future__ import annotations

from typing import Any

# Species that already carry hand-seeded analogues; never regenerated.
SEEDED_SPECIES = {"pikachu", "bulbasaur", "charmander", "squirtle",
                  "pidgeotto", "caterpie", "gyarados", "machop",
                  "oddish", "abra"}

# Explicit no-analogue records: forcing a mapping would be dishonest.
NO_ANALOGUE: dict[str, str] = {
    "porygon": ("Artificial digital organism (canonical 'Virtual "
                "Pokémon'); no biological analogue. Computer viruses "
                "are not organisms and are not mapped as one."),
    "mewtwo": ("Engineered clone of Mew (canonical 'Genetic "
               "Pokémon'); no natural analogue. Artificial selection "
               "and genetic engineering are human processes, not a "
               "biological analogue organism."),
}

# Score templates by (provenance, classification). Deliberately
# modest evidence_quality: these rows are inference, not literature.
_SCORES: dict[tuple[str, str], dict[str, float]] = {
    ("curated", "direct"): {"functional": 0.85, "physiological": 0.80,
                            "morphological": 0.85, "behavioral": 0.75,
                            "ecological": 0.75, "evidence": 0.60},
    ("curated", "functional"): {"functional": 0.80, "physiological": 0.70,
                                "morphological": 0.60, "behavioral": 0.65,
                                "ecological": 0.65, "evidence": 0.55},
    ("curated", "speculative"): {"functional": 0.55, "physiological": 0.45,
                                 "morphological": 0.40, "behavioral": 0.50,
                                 "ecological": 0.45, "evidence": 0.35},
    ("rule_based_inference", "functional"): {
        "functional": 0.70, "physiological": 0.60, "morphological": 0.50,
        "behavioral": 0.55, "ecological": 0.55, "evidence": 0.40},
    ("rule_based_inference", "speculative"): {
        "functional": 0.50, "physiological": 0.40, "morphological": 0.35,
        "behavioral": 0.45, "ecological": 0.40, "evidence": 0.30},
}
_CONFIDENCE = {("curated", "direct"): "moderate",
               ("curated", "functional"): "moderate",
               ("curated", "speculative"): "low",
               ("rule_based_inference", "functional"): "low",
               ("rule_based_inference", "speculative"): "low"}

# Curated body-plan / ecology mappings:
#   species -> (characteristic, organism, trait, classification, rationale)
# Hand-checked against each species' canonical genus, types, habitat
# and design basis. Moderate confidence at best; see module docstring.
CURATED: dict[str, tuple[str, str, str, str, str]] = {
    "ivysaur": ("photosynthetic_bulb", "Plantae / flowering plants", "photosynthesis", "functional", "Bud-bearing quadruped; plant partner photosynthesises as in bulbasaur line."),
    "venusaur": ("photosynthetic_flower", "Rafflesia / large-flowered plants", "photosynthesis_and_flowering", "functional", "Large flower on quadruped body; floral display + photosynthesis."),
    "charmeleon": ("ectotherm_thermoregulation", "Varanus (monitor lizards)", "behavioral_thermoregulation", "functional", "Bipedal lizard body plan; reptile thermal biology."),
    "charizard": ("large_flying_reptile", "Pterosauria (pterosaurs)", "powered_flight_large_reptile", "functional", "Winged reptile body plan; pterosaurs are the real large flying reptiles. Fire breath has no analogue (see mechanism rule)."),
    "wartortle": ("semi_aquatic_adaptation", "Testudines (turtles)", "semi_aquatic_locomotion", "direct", "Turtle body plan with shell defence."),
    "blastoise": ("armoured_aquatic_defence", "Chelydridae (snapping turtles)", "shell_defence", "functional", "Heavy shell; water cannons are canonical fiction, shell defence is real."),
    "metapod": ("pupal_stage", "Lepidoptera pupae (chrysalis)", "metamorphosis_pupa", "direct", "Immobile pupal stage between larva and butterfly."),
    "butterfree": ("pollinator_flight", "Lepidoptera (butterflies)", "powered_flight_pollination", "direct", "Butterfly body plan, wing scales, flower visiting."),
    "weedle": ("hairy_larva", "Lepidoptera larvae (hairy caterpillars)", "larval_herbivory_defence", "direct", "Hairy caterpillar; urticating hairs are a real larval defence."),
    "kakuna": ("pupal_stage", "Hymenoptera pupae (wasp cocoon)", "metamorphosis_pupa", "direct", "Cocoon stage of a wasp-like line."),
    "beedrill": ("social_wasp_predation", "Vespidae (social wasps)", "venom_sting_predation", "functional", "Wasp body plan with stings; venom delivery is real, drill arms are not."),
    "pidgey": ("small_bird_foraging", "Columbidae / passerines", "ground_foraging_flight", "functional", "Small seed-eating bird body plan."),
    "pidgeot": ("avian_flight_predation", "Falco / Accipiter (raptors)", "powered_flight_hunting", "functional", "Large raptor-like bird; mach-speed flight is canonical fiction."),
    "rattata": ("small_mammal_body_plan", "Rattus (rats)", "small_mammal_morphology", "direct", "Rat body plan, incisors, generalist foraging."),
    "raticate": ("small_mammal_body_plan", "Rattus / large rodents", "small_mammal_morphology", "direct", "Larger rodent; gnawing dentition."),
    "spearow": ("small_bird_aggression", "Passerines (sparrows/starlings)", "territorial_flight", "functional", "Small aggressive territorial bird."),
    "fearow": ("long_beak_predation", "Ciconiidae / Anhingidae (storks, darters)", "spear_beak_hunting", "functional", "Long neck and spear beak for striking prey."),
    "ekans": ("snake_body_plan", "Serpentes (snakes)", "limbless_locomotion_constriction", "direct", "Snake body plan and locomotion."),
    "arbok": ("cobra_display", "Naja (cobras)", "hood_display_venom", "direct", "Cobra hood display; patterning as warning signal."),
    "raichu": ("small_mammal_body_plan", "Rodentia (rodents)", "small_mammal_morphology", "functional", "Rodent body plan; electrical mechanism covered by type rule."),
    "sandshrew": ("armoured_burrower", "Dasypodidae (armadillos) / pangolins", "armour_burrowing", "functional", "Scaled armour + burrowing, arid habitat."),
    "sandslash": ("armoured_burrower", "Manis (pangolins)", "armour_burrowing", "functional", "Keratin scales/spines, burrowing, insectivory."),
    "nidoran-f": ("small_mammal_body_plan", "Lagomorpha / small mammals", "small_mammal_morphology", "functional", "Small quadruped mammal; venom spines covered by type rule."),
    "nidorina": ("small_mammal_body_plan", "Lagomorpha / small mammals", "small_mammal_morphology", "functional", "Quadruped mammal body plan."),
    "nidoqueen": ("large_mammal_defence", "Large terrestrial mammals", "maternal_defence", "functional", "Bulky bipedal mammal; maternal defence behaviour."),
    "nidoran-m": ("small_mammal_body_plan", "Lagomorpha / small mammals", "small_mammal_morphology", "functional", "Small quadruped mammal; horn/spines as defence."),
    "nidorino": ("horned_mammal_defence", "Rhinocerotidae / horned mammals", "horn_defence", "functional", "Horned quadruped; charging defence."),
    "nidoking": ("large_mammal_defence", "Large terrestrial mammals", "territorial_defence", "functional", "Bulky bipedal mammal with horn and tail."),
    "clefairy": ("small_mammal_body_plan", "Small nocturnal mammals", "nocturnal_foraging", "speculative", "Fairy mechanism has no analogue; small nocturnal mammal is the closest body plan."),
    "clefable": ("small_mammal_body_plan", "Small nocturnal mammals", "nocturnal_foraging", "speculative", "As clefairy; fairy traits speculative."),
    "vulpix": ("canid_body_plan", "Vulpes (foxes)", "canid_morphology", "direct", "Fox body plan; multiple tails are canonical fiction."),
    "ninetales": ("canid_body_plan", "Vulpes (foxes)", "canid_morphology", "functional", "Fox body plan; nine tails and longevity are folklore, not biology."),
    "jigglypuff": ("balloon_body_plan", "Inflating animals (pufferfish, frogs)", "body_inflation", "speculative", "Inflatable round body; song-induced sleep has no analogue."),
    "wigglytuff": ("balloon_body_plan", "Inflating animals (pufferfish, frogs)", "body_inflation", "speculative", "As jigglypuff."),
    "zubat": ("bat_echolocation", "Chiroptera (bats)", "echolocation_flight", "direct", "Bat body plan, cave roosting, echolocation."),
    "golbat": ("bat_echolocation", "Chiroptera (bats)", "echolocation_flight", "direct", "Larger bat; blood-feeding echoes vampire bats."),
    "gloom": ("plant_like_physiology", "Rafflesia / carrion flowers", "photosynthesis_and_odour", "functional", "Carrion-flower odour attracts pollinators in real plants."),
    "vileplume": ("carrion_flower", "Rafflesia arnoldii", "carrion_mimicry_pollination", "functional", "Giant carrion flower; pollen/spore release."),
    "paras": ("fungal_parasitism", "Ophiocordyceps (entomopathogenic fungi)", "host_parasitism", "functional", "Fungus growing on an insect host is real parasitism."),
    "parasect": ("fungal_parasitism", "Ophiocordyceps (entomopathogenic fungi)", "host_parasitism", "functional", "Host fully overtaken by fungus, as in zombie-ant fungi."),
    "venonat": ("insect_larva_senses", "Lepidoptera larvae / compound eyes", "compound_eye_vision", "functional", "Insect body with large compound eyes."),
    "venomoth": ("moth_flight_scales", "Lepidoptera (moths)", "nocturnal_flight", "direct", "Moth body plan, scaled wings, nocturnal."),
    "diglett": ("burrowing_mammal", "Talpidae (moles)", "fossorial_locomotion", "functional", "Subterranean burrower surfacing from soil."),
    "dugtrio": ("burrowing_mammal", "Talpidae (moles)", "fossorial_locomotion", "functional", "Three-headed form is fiction; mole burrowing is real."),
    "meowth": ("felid_body_plan", "Felis (small cats)", "felid_morphology", "direct", "Cat body plan, nocturnal, object play."),
    "persian": ("felid_body_plan", "Large Felidae (panthers)", "felid_predation", "functional", "Large sleek felid predator."),
    "psyduck": ("waterfowl_body_plan", "Anatidae (ducks)", "aquatic_bird_locomotion", "functional", "Duck body plan; headache/psychic traits speculative."),
    "golduck": ("semi_aquatic_predator", "Lutrinae (otters) / platypus", "semi_aquatic_hunting", "functional", "Streamlined semi-aquatic swimmer with bill."),
    "mankey": ("primate_body_plan", "Primates (monkeys)", "arboreal_agility", "functional", "Monkey body plan, social aggression."),
    "primeape": ("primate_body_plan", "Primates (baboons)", "social_aggression", "functional", "Baboon-like social aggression and strength."),
    "growlithe": ("canid_body_plan", "Canis (dogs)", "canid_morphology", "direct", "Dog body plan, loyalty, scent tracking."),
    "arcanine": ("canid_body_plan", "Large Canidae (wolves)", "cursorial_predation", "functional", "Large running canid; extreme speed is canonical fiction."),
    "poliwag": ("tadpole_stage", "Anuran larvae (tadpoles)", "aquatic_larva", "direct", "Tadpole body plan with spiral gut visible."),
    "poliwhirl": ("amphibian_metamorphosis", "Anura (frogs, metamorphosing)", "metamorphosis", "functional", "Tadpole-to-frog transition body plan."),
    "poliwrath": ("frog_body_plan", "Anura (frogs)", "jumping_swimming", "functional", "Muscular frog; martial-arts behaviour is fiction."),
    "kadabra": ("sensory_cognitive_specialization", "Corvidae / cephalopods (cognition analogues)", "advanced_cognition", "speculative", "Psychic powers speculative; cognition analogue only, as abra."),
    "alakazam": ("sensory_cognitive_specialization", "Corvidae / cephalopods (cognition analogues)", "advanced_cognition", "speculative", "As kadabra; spoon-bending has no analogue."),
    "machoke": ("muscular_terrestrial_locomotion", "Primates / cursorial mammals", "musculoskeletal_power", "functional", "Humanoid musculature; strength scaling as machop."),
    "machamp": ("muscular_terrestrial_locomotion", "Primates / cursorial mammals", "musculoskeletal_power", "functional", "Four arms are fiction; muscle physiology is real."),
    "bellsprout": ("carnivorous_plant", "Nepenthes (pitcher plants)", "carnivory_trap", "functional", "Plant that traps and digests insects."),
    "weepinbell": ("carnivorous_plant", "Nepenthes (pitcher plants)", "carnivory_trap", "functional", "Pitcher-plant trap body plan."),
    "victreebel": ("carnivorous_plant", "Nepenthes (pitcher plants)", "carnivory_trap", "functional", "Large pitcher plant; vertebrate prey is exaggeration."),
    "tentacool": ("jellyfish_body_plan", "Scyphozoa (jellyfish)", "cnidarian_drift_sting", "direct", "Jellyfish bell and tentacles; stinging cells real."),
    "tentacruel": ("jellyfish_body_plan", "Scyphozoa (large jellyfish)", "cnidarian_drift_sting", "functional", "Large jellyfish; many tentacles."),
    "geodude": ("mineral_camouflage", "Stone-mimic animals / lithophiles", "crypsis", "speculative", "Living rock has no analogue; rock mimicry (stonefish, lithops) is closest."),
    "graveler": ("mineral_camouflage", "Stone-mimic animals", "crypsis_rolling", "speculative", "Rolling locomotion echoes pangolins/armadillos; mineral body speculative."),
    "golem": ("mineral_camouflage", "Stone-mimic animals", "crypsis", "speculative", "As geodude line."),
    "ponyta": ("equid_body_plan", "Equus (horses)", "cursorial_locomotion", "direct", "Horse body plan and running gait; flame mane speculative."),
    "rapidash": ("equid_body_plan", "Equus (horses)", "cursorial_locomotion", "functional", "Horse body plan; extreme speed canonical fiction."),
    "slowpoke": ("semi_aquatic_slowness", "Salamanders / slow ectotherms", "low_metabolic_rate", "functional", "Slow, waterside ectotherm-like behaviour."),
    "slowbro": ("symbiosis_shell", "Hermit crabs (Paguroidea)", "shell_symbiosis", "functional", "Animal carrying a shelled partner, as hermit crabs do."),
    "magnemite": ("magnetoreception", "Magnetotactic bacteria", "magnetite_sensing", "functional", "Magnetite-based magnetic sensing is real in bacteria and some animals; levitating magnet body is not."),
    "magneton": ("magnetoreception", "Magnetotactic bacteria", "magnetite_sensing", "functional", "As magnemite; clustered units echo colonial organisms."),
    "farfetchd": ("waterfowl_body_plan", "Anatidae (ducks)", "aquatic_bird_locomotion", "functional", "Duck body plan; tool use (leek) echoes real avian tool use."),
    "doduo": ("flightless_bird_running", "Struthioniformes (ratites)", "cursorial_bipedalism", "functional", "Flightless running bird; two heads are fiction."),
    "dodrio": ("flightless_bird_running", "Struthioniformes (ratites)", "cursorial_bipedalism", "functional", "As doduo; three heads fiction."),
    "seel": ("pinniped_body_plan", "Phocidae (seals)", "aquatic_mammal_locomotion", "direct", "Seal body plan, aquatic mammal."),
    "dewgong": ("pinniped_body_plan", "Phocidae (seals) / dugongs", "aquatic_mammal_locomotion", "functional", "Seal/dugong-like aquatic mammal."),
    "grimer": ("microbial_mat", "Slime moulds / microbial mats", "amoeboid_growth", "functional", "Amorphous sludge organism; slime moulds are the closest real analogue."),
    "muk": ("microbial_mat", "Slime moulds / microbial mats", "amoeboid_growth", "functional", "As grimer, larger."),
    "shellder": ("bivalve_body_plan", "Bivalvia (clams/oysters)", "filter_feeding_shell", "direct", "Bivalve shell body plan."),
    "cloyster": ("bivalve_body_plan", "Bivalvia (spiny oysters)", "filter_feeding_shell", "functional", "Spiny bivalve shell defence."),
    "gastly": ("gas_body_plan", "No biological analogue (gas ghost)", "none", "speculative", "Ghost/gas body has no analogue; decomposition gases are chemistry, not an organism."),
    "haunter": ("gas_body_plan", "No biological analogue (ghost)", "none", "speculative", "As gastly."),
    "gengar": ("shadow_body_plan", "No biological analogue (ghost)", "none", "speculative", "Shadow/ghost body has no analogue."),
    "onix": ("snake_body_plan", "Serpentes (large snakes)", "limbless_locomotion", "functional", "Giant snake body plan; rock composition speculative."),
    "drowzee": ("mammal_body_plan", "Tapiridae (tapirs)", "herbivore_morphology", "functional", "Tapir-like trunked mammal; dream-eating speculative."),
    "hypno": ("mammal_body_plan", "Tapiridae (tapirs)", "herbivore_morphology", "speculative", "Tapir-like body; hypnosis mechanism speculative."),
    "krabby": ("crab_body_plan", "Brachyura (true crabs)", "decapod_locomotion", "direct", "Crab body plan, claws, sideways walking."),
    "kingler": ("crab_body_plan", "Brachyura (fiddler crabs)", "asymmetric_claw", "functional", "Oversized claw echoes fiddler-crab asymmetry."),
    "voltorb": ("mimicry_sphere", "Batesian mimicry (mimic organisms)", "mimicry", "speculative", "Object mimicry is real; living Poké Ball is not."),
    "electrode": ("mimicry_sphere", "Batesian mimicry (mimic organisms)", "mimicry", "speculative", "As voltorb; self-detonation echoes autothysis in ants/termites only loosely."),
    "exeggcute": ("seed_cluster", "Plant seeds / eggs", "seed_dormancy", "speculative", "Seed-like cluster; psychic link speculative."),
    "exeggutor": ("palm_tree_body_plan", "Arecaceae (palm trees)", "arborescent_growth", "functional", "Walking palm echoes Socratea 'walking palms' only loosely; locomotion speculative."),
    "cubone": ("small_mammal_body_plan", "Small terrestrial mammals", "small_mammal_morphology", "functional", "Small bipedal mammal; skull-wearing echoes hermit-crab shell use."),
    "marowak": ("small_mammal_body_plan", "Small terrestrial mammals", "tool_use", "functional", "Bone tool use echoes real animal tool use."),
    "hitmonlee": ("kicking_locomotion", "Macropodidae (kangaroos)", "saltatorial_kicking", "functional", "Powerful hind-leg kicking, kangaroo-like."),
    "hitmonchan": ("primate_body_plan", "Primates", "forelimb_striking", "functional", "Humanoid striking; boxing behaviour is fiction."),
    "lickitung": ("long_tongue_feeding", "Myrmecophaga (anteaters) / chameleons", "tongue_projection", "functional", "Elongated tongue for feeding is real in anteaters and chameleons."),
    "koffing": ("gas_producing_microbes", "Methanogenic archaea / gas microbes", "gas_production", "speculative", "Floating gas body speculative; microbial gas production is real chemistry."),
    "weezing": ("gas_producing_microbes", "Methanogenic archaea / gas microbes", "gas_production", "speculative", "As koffing."),
    "rhyhorn": ("horned_mammal_defence", "Rhinocerotidae (rhinos)", "horn_defence_charging", "functional", "Rhino body plan, charging, thick hide."),
    "rhydon": ("horned_mammal_defence", "Rhinocerotidae (rhinos)", "horn_defence", "functional", "Bipedal rhino-like form; drill horn fiction."),
    "chansey": ("egg_carrying_care", "Egg-carrying animals (seahorses, midwife toads)", "parental_care", "functional", "Carrying an egg externally is real parental care."),
    "tangela": ("vine_body_plan", "Climbing vines (lianas)", "photosynthesis_climbing", "functional", "Tangled vine body; locomotion speculative."),
    "kangaskhan": ("marsupial_pouch", "Macropodidae (kangaroos)", "marsupial_care", "direct", "Pouch-carrying marsupial parental care."),
    "horsea": ("seahorse_body_plan", "Hippocampus (seahorses)", "seahorse_morphology", "direct", "Seahorse body plan, curled tail, upright swimming."),
    "seadra": ("seahorse_body_plan", "Hippocampus (seahorses)", "seahorse_morphology", "functional", "Larger spiny seahorse."),
    "goldeen": ("freshwater_fish", "Cyprinidae (goldfish/koi)", "fish_locomotion", "direct", "Goldfish body plan."),
    "seaking": ("freshwater_fish", "Cyprinidae (koi)", "fish_locomotion", "functional", "Larger koi-like fish with horn."),
    "staryu": ("starfish_body_plan", "Asteroidea (starfish)", "radial_symmetry_regeneration", "direct", "Starfish radial body; regeneration is real."),
    "starmie": ("starfish_body_plan", "Asteroidea (starfish)", "radial_symmetry_regeneration", "functional", "Starfish body; psychic core speculative."),
    "mr-mime": ("primate_body_plan", "Primates", "gestural_communication", "speculative", "Humanoid mime; invisible barriers speculative."),
    "scyther": ("mantis_predation", "Mantodea (mantises)", "raptorial_predation", "functional", "Mantis body plan, raptorial arms; blade arms exaggeration."),
    "jynx": ("humanoid_body_plan", "Primates", "bipedal_morphology", "speculative", "Human-shaped body; ice/psychic mechanisms speculative."),
    "electabuzz": ("mammal_body_plan", "Large terrestrial mammals", "bipedal_morphology", "functional", "Bulky bipedal mammal; electrical mechanism by type rule."),
    "magmar": ("avian_reptile_body_plan", "Large birds / reptiles", "bipedal_morphology", "speculative", "Duck-billed biped; magma body speculative."),
    "pinsir": ("stag_beetle_body_plan", "Lucanidae (stag beetles)", "mandible_gripping", "direct", "Stag beetle mandibles and body plan."),
    "tauros": ("bovid_body_plan", "Bos (bulls)", "bovid_morphology_charging", "direct", "Bull body plan, horns, charging."),
    "magikarp": ("freshwater_fish", "Cyprinidae (carp)", "fish_locomotion", "direct", "Carp body plan; weak swimming, jumping."),
    "lapras": ("marine_reptile_body_plan", "Plesiosauria / sea turtles", "marine_swimming", "functional", "Long-necked marine swimmer; plesiosaurs extinct, sea turtles living analogue."),
    "ditto": ("amoeboid_transformation", "Amoebozoa / slime moulds", "amoeboid_shape_change", "functional", "Amorphous shape-changing cell mass; perfect mimicry of other species is fiction."),
    "eevee": ("small_mammal_body_plan", "Small canid/felid mammals", "small_mammal_morphology", "functional", "Small quadruped mammal; branching evolution is canonical fiction."),
    "vaporeon": ("semi_aquatic_mammal", "Lutrinae (otters)", "semi_aquatic_locomotion", "functional", "Otter-like semi-aquatic mammal; dissolving into water speculative."),
    "jolteon": ("small_mammal_body_plan", "Small canid mammals", "small_mammal_morphology", "functional", "Spiky quadruped mammal; electrical mechanism by type rule."),
    "flareon": ("small_mammal_body_plan", "Small canid mammals", "small_mammal_morphology", "functional", "Fluffy quadruped mammal; flame mechanism speculative."),
    "omanyte": ("ammonite_body_plan", "Ammonoidea (ammonites, extinct)", "shelled_cephalopod", "functional", "Spiral-shelled cephalopod; extinct taxon, nautilus is living relative."),
    "omastar": ("ammonite_body_plan", "Ammonoidea (ammonites, extinct)", "shelled_cephalopod", "functional", "As omanyte, larger."),
    "kabuto": ("horseshoe_crab_body_plan", "Xiphosura (horseshoe crabs)", "armoured_benthic", "functional", "Armoured benthic arthropod; trilobite-like form."),
    "kabutops": ("horseshoe_crab_body_plan", "Eurypterida (sea scorpions, extinct)", "armoured_predation", "functional", "Blade-armed aquatic arthropod; extinct analogue."),
    "aerodactyl": ("pterosaur_body_plan", "Pterosauria (pterosaurs, extinct)", "powered_flight_large_reptile", "functional", "Pterosaur body plan; extinct taxon."),
    "snorlax": ("large_mammal_hibernation", "Ursidae (bears)", "hibernation_fat_storage", "functional", "Large fat-storing mammal with prolonged sleep, bear-like."),
    "articuno": ("large_bird_flight", "Large soaring birds", "powered_flight", "speculative", "Legendary ice bird; flight real, ice mechanism speculative."),
    "zapdos": ("large_bird_flight", "Large soaring birds", "powered_flight", "speculative", "Legendary electric bird; mechanism by type rule, speculative."),
    "moltres": ("large_bird_flight", "Large soaring birds", "powered_flight", "speculative", "Legendary fire bird; flame body speculative."),
    "dratini": ("serpentine_aquatic", "Anguilliformes (eels) / sea snakes", "serpentine_swimming", "functional", "Serpentine aquatic body; dragon traits speculative."),
    "dragonair": ("serpentine_aquatic", "Anguilliformes (eels) / sea snakes", "serpentine_swimming", "functional", "As dratini; weather control speculative."),
    "dragonite": ("large_flying_reptile", "Pterosauria (pterosaurs)", "powered_flight_large_reptile", "speculative", "Winged bipedal dragon; pterosaur flight is closest real analogue."),
    "mew": ("stem_cell_pluripotency", "Pluripotent stem cells", "cellular_pluripotency", "speculative", "Ancestral all-moves species; pluripotency is a loose functional metaphor, not an organism analogue."),
}

# Type-mechanism rules: a second, rule-derived analogue for the
# fantastical mechanism a type implies. Added only when the curated
# row does not already cover that characteristic. All speculative
# except where a real mechanism exists (electric discharge, venom,
# photosynthesis, antifreeze proteins).
TYPE_MECHANISM_RULES: dict[str, tuple[str, str, str, str, str]] = {
    # type -> (characteristic, organism, trait, classification, rationale)
    "electric": ("electrical_discharge", "Electrophorus / electric fish",
                 "electric_discharge", "functional",
                 "Type rule: real electric fish discharge via electrocytes; "
                 "voltage/scale in canon exceed any real fish."),
    "fire": ("biological_flame", "Thermogenic organisms (Arum spp., brown adipose tissue)",
             "biological_heat_production", "speculative",
             "Type rule: no animal sustains open flame; thermogenesis is "
             "the closest functional analogue. Flame is SPECULATIVE."),
    "ice": ("cold_adaptation", "Notothenioids (antarctic fish) / freeze-tolerant insects",
            "antifreeze_proteins", "functional",
            "Type rule: antifreeze proteins and freeze tolerance are real; "
            "projecting ice beams is not."),
    "poison": ("venom_delivery", "Venomous animals (snakes, wasps, jellyfish)",
               "venom_production_delivery", "functional",
               "Type rule: venom glands and delivery structures are widespread "
               "and documented."),
    "psychic": ("psychic_mechanism", "Corvidae / cephalopods (cognition analogues)",
                "advanced_cognition", "speculative",
                "Type rule: telekinesis/telepathy have no real analogue; "
                "animal cognition is the closest functional comparison. SPECULATIVE."),
    "ghost": ("ghost_mechanism", "No biological analogue (ghost)",
              "none", "speculative",
              "Type rule: ghosthood has no biological analogue. SPECULATIVE."),
    "dragon": ("dragon_mechanism", "No biological analogue (dragon)",
               "none", "speculative",
               "Type rule: dragons are mythical; no organism analogue. SPECULATIVE."),
    "fairy": ("fairy_mechanism", "No biological analogue (fairy)",
              "none", "speculative",
              "Type rule: fairy traits are folklore; no organism analogue. SPECULATIVE."),
    "grass": ("photosynthesis", "Plantae (general)",
              "photosynthesis", "functional",
              "Type rule: photosynthetic tissue converts light/water/CO2 "
              "to chemical energy."),
}

# Genus-keyword fallback for species without a curated row (future
# generations / rule-only generation). Keyword -> (organism, trait).
GENUS_RULES: list[tuple[str, str, str]] = [
    ("mouse", "Rodentia (rodents)", "small_mammal_morphology"),
    ("bird", "Aves (birds)", "powered_flight"),
    ("snake", "Serpentes (snakes)", "limbless_locomotion"),
    ("cobra", "Naja (cobras)", "hood_display_venom"),
    ("turtle", "Testudines (turtles)", "semi_aquatic_locomotion"),
    ("butterfly", "Lepidoptera (butterflies)", "powered_flight_pollination"),
    ("moth", "Lepidoptera (moths)", "nocturnal_flight"),
    ("bee", "Hymenoptera (bees/wasps)", "venom_sting"),
    ("bat", "Chiroptera (bats)", "echolocation_flight"),
    ("fox", "Vulpes (foxes)", "canid_morphology"),
    ("cat", "Felidae (cats)", "felid_morphology"),
    ("duck", "Anatidae (ducks)", "aquatic_bird_locomotion"),
    ("dog", "Canidae (dogs)", "canid_morphology"),
    ("puppy", "Canidae (dogs)", "canid_morphology"),
    ("mole", "Talpidae (moles)", "fossorial_locomotion"),
    ("jellyfish", "Scyphozoa (jellyfish)", "cnidarian_drift_sting"),
    ("crab", "Brachyura (true crabs)", "decapod_locomotion"),
    ("flower", "Plantae (flowering plants)", "photosynthesis_and_flowering"),
    ("weed", "Plantae (herbaceous plants)", "photosynthesis"),
    ("seed", "Plantae (seed plants)", "photosynthesis"),
    ("mushroom", "Fungi (mushrooms)", "fungal_growth"),
    ("fish", "Actinopterygii (ray-finned fishes)", "fish_locomotion"),
    ("goldfish", "Cyprinidae (goldfish/koi)", "fish_locomotion"),
    ("seahorse", "Hippocampus (seahorses)", "seahorse_morphology"),
    ("star", "Asteroidea (starfish)", "radial_symmetry_regeneration"),
    ("mantis", "Mantodea (mantises)", "raptorial_predation"),
    ("beetle", "Coleoptera (beetles)", "insect_morphology"),
    ("bull", "Bos (bulls)", "bovid_morphology_charging"),
    ("horse", "Equus (horses)", "cursorial_locomotion"),
    ("lizard", "Lacertilia (lizards)", "behavioral_thermoregulation"),
    ("worm", "Annelida / insect larvae", "larval_herbivory"),
    ("cocoon", "Lepidoptera pupae", "metamorphosis_pupa"),
    ("tadpole", "Anuran larvae (tadpoles)", "aquatic_larva"),
    ("sea lion", "Phocidae (seals)", "aquatic_mammal_locomotion"),
    ("bivalve", "Bivalvia (clams/oysters)", "filter_feeding_shell"),
    ("egg", "Egg-laying animals", "oviparity"),
    ("vine", "Climbing vines (lianas)", "photosynthesis_climbing"),
    ("magnet", "Magnetotactic bacteria", "magnetite_sensing"),
    ("sludge", "Slime moulds / microbial mats", "amoeboid_growth"),
    ("gas", "Gas-producing microbes", "gas_production"),
    ("rock", "Stone-mimic animals", "crypsis"),
    ("ball", "Batesian mimicry (mimic organisms)", "mimicry"),
    ("dragon", "No biological analogue (dragon)", "none"),
]


def _row(pokemon: str, characteristic: str, organism: str, trait: str,
         classification: str, rationale: str, provenance: str) -> dict[str, Any]:
    key = (provenance, classification)
    return {
        "pokemon": pokemon,
        "characteristic": characteristic,
        "organism": organism,
        "trait": trait,
        "classification": classification,
        "scores": dict(_SCORES[key]),
        "evidence": (f"{'Curated' if provenance == 'curated' else 'Rule-based'} "
                     f"analogue inference for {pokemon} ({characteristic}); "
                     "not established science. See analogue_rules.py."),
        "source": organism,
        "provenance": provenance,
        "confidence": _CONFIDENCE[key],
        "rationale": rationale,
    }


def generate_analogues(meta: list[dict[str, Any]]) -> dict[str, Any]:
    """Generate analogue rows for species metadata dicts with keys
    name/dex/types/genus/habitat. Seeded originals and NO_ANALOGUE
    species produce no rows (the latter are reported explicitly).
    Deterministic: input order preserved (callers pass dex order)."""
    rows: list[dict[str, Any]] = []
    no_analogue: list[dict[str, str]] = []
    for m in meta:
        name = m["name"].lower()
        if name in SEEDED_SPECIES:
            continue
        if name in NO_ANALOGUE:
            no_analogue.append({"pokemon": name,
                                "national_dex_number": m.get("dex"),
                                "reason": NO_ANALOGUE[name],
                                "classification": "no_biological_analogue"})
            continue
        covered: set[str] = set()
        if name in CURATED:
            char, organism, trait, classification, rationale = CURATED[name]
            rows.append(_row(name, char, organism, trait, classification,
                             rationale, "curated"))
            covered.add(char)
        else:
            genus = (m.get("genus") or "").lower()
            for keyword, organism, trait in GENUS_RULES:
                if keyword in genus:
                    classification = ("speculative" if trait == "none"
                                      else "functional")
                    char = f"genus_{keyword.replace(' ', '_')}_body_plan"
                    rows.append(_row(
                        name, char, organism, trait, classification,
                        f"Genus rule: canonical genus '{m.get('genus')}' "
                        f"matches keyword '{keyword}'.",
                        "rule_based_inference"))
                    covered.add(char)
                    break
        for type_name in m.get("types", []):
            rule = TYPE_MECHANISM_RULES.get(type_name)
            if rule is None or rule[0] in covered:
                continue
            rows.append(_row(name, rule[0], rule[1], rule[2], rule[3],
                             rule[4], "rule_based_inference"))
            covered.add(rule[0])
    return {"analogues": rows, "no_analogue": no_analogue}
