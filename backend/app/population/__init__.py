"""POKÉBIO Evolutionary Intelligence — Milestone 3: Evolution and
Speciation (population half).

Sibling of backend/app/genetics/ and backend/app/evolution/ that
depends on them (and through them on autopoiesis) — never the
reverse. Allele frequencies from the tskit pedigree, breeder's
equation selection response with measured heritability,
Wright-Fisher drift with pedigree-measured Ne, Weir-Cockerham
FST, divergence / speciation-candidate reports, and the bounded
emergent-variant path.

Mitigations (design): population statistics are measurements
that never feed back into a run; no selection inside this
package; no artificial culling or breeder pick lists; social
learning stays non-genetic; determinism preserved (seeded RNG);
caps preserved (2x population, 50-tick cooldown, variant budget
counted separately). No linkage in M3 (deferred to M3.x). No
GPL-licensed code or dependencies are imported here: the
GPL-licensed population-genetics engines stay external-service-
only behind the provider boundary (their names are deliberately
not written in this package, so the no-GPL-import scan cannot
trip on prose).
"""
