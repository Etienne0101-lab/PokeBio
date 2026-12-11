-- POKÉBIO v1.0 — initial schema (Postgres). SQLite is the local default;
-- this schema is the Postgres migration target. Neo4j is deferred: biological
-- relationships are stored in graph-compatible relational tables.
CREATE TABLE IF NOT EXISTS pokemon_species (
  id SERIAL PRIMARY KEY, name TEXT UNIQUE NOT NULL,
  national_dex_number INT, canonical_data JSONB NOT NULL,
  provenance JSONB NOT NULL, retrieved_at TIMESTAMPTZ DEFAULT now()
);
CREATE TABLE IF NOT EXISTS biological_organisms (
  id SERIAL PRIMARY KEY, scientific_name TEXT NOT NULL,
  trait_category TEXT, trait_name TEXT, description TEXT,
  source TEXT, confidence REAL, license TEXT
);
CREATE TABLE IF NOT EXISTS analogue_mappings (
  id SERIAL PRIMARY KEY, pokemon TEXT NOT NULL,
  pokemon_characteristic TEXT, analogue_organism TEXT,
  analogue_trait TEXT, classification TEXT,
  score REAL, evidence TEXT, source TEXT
);
CREATE TABLE IF NOT EXISTS organism_profiles (
  id TEXT PRIMARY KEY, pokemon TEXT NOT NULL, version INT DEFAULT 1,
  profile JSONB NOT NULL, created_at TIMESTAMPTZ DEFAULT now(),
  updated_at TIMESTAMPTZ DEFAULT now()
);
CREATE TABLE IF NOT EXISTS habitats (
  id TEXT PRIMARY KEY, name TEXT NOT NULL, biome TEXT, params JSONB NOT NULL
);
CREATE TABLE IF NOT EXISTS simulation_runs (
  id TEXT PRIMARY KEY, config JSONB NOT NULL, result JSONB,
  status TEXT DEFAULT 'completed', created_at TIMESTAMPTZ DEFAULT now()
);
CREATE TABLE IF NOT EXISTS projects (
  id TEXT PRIMARY KEY, name TEXT NOT NULL, owner TEXT,
  data JSONB NOT NULL, created_at TIMESTAMPTZ DEFAULT now()
);
