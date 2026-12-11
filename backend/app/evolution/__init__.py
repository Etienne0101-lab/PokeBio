"""POKÉBIO Evolutionary Intelligence — Milestone 1: Reproduction and Breeding.

Sibling of backend/app/autopoiesis/ that DEPENDS ON it: lifecycle
guards, policy-genome recombination and lineage provenance are
imported, never duplicated. Milestone 1 only — no synthetic genome,
no allele tracking, no population genetics, no speciation.
"""
from . import (  # noqa: F401
    canonical, development, parental_care, reproduction, seed_data,
)
