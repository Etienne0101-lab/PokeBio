# POKÉBIO Frontend Build Notes

## Result: `npm run build` succeeds (2026-12-10)

- `npm install` completed (Node v24, npm 10.9.4).
- `npm run build` (`tsc -b && vite build`) passes: **64 modules transformed,
  dist/index.html + assets, ~186 kB JS (57.6 kB gzip)**.
- One TypeScript error was found and fixed during the build
  (`BiologicalKnowledge.tsx`: a condition that was always true); the build
  passes cleanly after the fix.

## What is built

- Vite + React 18 + TypeScript + Tailwind (dark graphite / forest-green /
  electric-blue theme per spec §17.1).
- 14 pages routed in `src/App.tsx`: Dashboard, Pokémon Database, Biological
  Knowledge, Analogue Explorer, Organism Architect, Physiology Studio,
  Behavior Studio, Habitat Builder, Ecosystem Simulator, AI Research
  Assistant, Analytics, Export Center, Project Manager, Settings.
- `src/lib/api.ts`: typed client for `/api/v1` with a direct PokéAPI fallback
  for canonical data when the backend is unreachable.
- `src/components/HabitatScene.tsx` (React Three Fiber / Three.js procedural
  habitat) and `src/components/PhysiologyChart.tsx` (ECharts) exist and
  compile, but are **not yet wired into the Ecosystem Simulator /
  Physiology Studio pages** — those pages currently render live API data.
  Wiring the 3D scene and charts into the pages is the next frontend task.
- Dev server proxies `/api` → `http://localhost:8000`.

## Not yet verified

- The production build has not been served and clicked through in a browser
  in this environment (no browser automation here); the pages are real React
  components calling real endpoints, not static mockups, but a visual
  walkthrough is still owed.
- `node_modules/` (299 MB) and `dist/` are gitignored; run `npm install`
  after cloning.
