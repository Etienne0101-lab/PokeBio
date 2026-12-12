"""POKÉBIO Evolutionary Intelligence — Milestone 2: Genetics and Heredity.

Sibling of backend/app/evolution/ that depends on it (and through it
on autopoiesis) — never the reverse. Synthetic diploid genome, 8
loci, Mendelian segregation, quantitative-trait map onto the existing
physiology engine, tskit pedigree, measured heritability.

Mitigations (design): genotype affects physiology only — never a
behavior rule, utility weight, or behavior-tree node; social
learning stays non-genetic (separate stores, separate modules); no
selection inside M2 (record inheritance, measure heritability);
determinism preserved (seeded RNG); caps preserved. No linkage in
M2. No GPL-licensed code or dependencies are imported here: the
GPL-licensed population-genetics engines stay external-service-only
behind the provider boundary (their names are deliberately not
written in this package, so the no-GPL-import scan cannot trip on
prose).
"""
