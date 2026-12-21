# PAI — PokeBio Autonomous Intelligence: viability + 1.0 foundation

Stephen's proposal (2026-12-21): make controlled, measurable recursive
self-improvement foundational — research biology, diagnose model
deficiencies, propose improvements, test them, incorporate validated
discoveries — without unrestricted self-rewriting. This document is
the viability assessment against what already exists, and the record
of the PAI 1.0 foundation increment built on it.

## Verdict: viable, as a coordination layer — not a replacement

PAI maps almost one-to-one onto systems already live. Building it as a
new stack beside them would clash; building it as the governed
coordination/memory/queue layer *over* them does not compromise any
platform functionality. That is what 1.0 does.

| Proposal element | Already exists | PAI 1.0 |
|---|---|---|
| Observe/diagnose (motion) | RSI Lane 1 telemetry + scores | surfaced read-only |
| Visual validation | RSI Lane 2 visual QA + goldens | surfaced via proposals |
| Parameter optimization | RSI Lane 3 shadow evolution (GA) | unchanged; PAI queues proposals |
| Orchestration/triage | RSI Lane 4 orchestrator + weekly run | cycle state machine over it |
| Conditional autonomy | Validated auto-apply gate (2026-12-20) | Level 3 = that gate only |
| 3D engineering agents | P3DES 8 roles + Blender worker + PQI | engineering agent = proposal-only |
| Environment intelligence | HLEE + EIL + live weather/affinity | observation source |
| Organism intelligence | OSIA/PUCP/PPIL trait ledger | unchanged; no writes from PAI |
| Institutional memory | PPIL ledger, P3DES engineering memory, RSI audit | unified PAI memory store |
| Research pipeline | analogue/knowledge registries (manual) | OpenAlex/Europe PMC/PubMed → proposed-evidence queue |
| Experiment manager | sim + benchmarks, ad hoc | bounded deterministic manager (Pikachu first) |
| Control center | Observatory panels, Workshop | `/pai` page |

## Conflicts avoided / dependencies deferred

Heavy proposed stack vs Modal CPU container + $30/mo free credit +
efficiency directive — deferred with rationale, revisit only when a
capability demonstrably needs it:

- **LangGraph** — deferred. A deterministic state machine
  (Observe→…→Monitor, order enforced) gives the same checkpoint/
  approval semantics for 1.0 with zero dependency, zero idle cost,
  and full reproducibility. Revisit if agent workflows become
  genuinely branching/long-running.
- **Temporal** — deferred. Existing cron automation + idempotent
  slots already survive interruption; no PAI workflow runs hours yet.
  WorldForge/evolution long jobs keep their current mechanisms.
- **OpenHands** — deferred and bounded if adopted: isolated branch +
  PR only, never production, never merge. 1.0 engineering agent is
  analyse-and-propose only; it cannot modify code.
- **MLflow / Optuna / DSPy-GEPA** — deferred. Experiment records live
  in PAI memory with seed/config/metrics; Lane 3 GA already does
  parameter search against proxy fitness. Add tracking/optimization
  libraries when experiment volume outgrows structured JSON.
- **PostgreSQL + pgvector** — deferred. Volume JSON with caps +
  atomic replace matches every existing store (telemetry, overlay,
  HLEE, trait ledger) and costs nothing idle. Semantic retrieval is
  a later, separately justified step; explicit record relationships
  (ids, cycle_id, experiment_id) are kept from day one.
- **Ollama/local inference, Qwen/Llama** — not needed: Gemini keys
  already serve P3DES (`Pokebio6ai_api`) and HLEE (`HLEE_API`),
  Cloudflare Llama serves PPIL. No Gemma anywhere (standing policy).

## Autonomy levels mapped to existing gates

- **Level 1 Assisted** — research, modelling, behaviour, engineering
  agents: search, analyse, propose. Default for new capabilities.
- **Level 2 Supervised** — experimentation/evolution/QA/orchestration:
  run bounded deterministic experiments, validate, queue proposals.
  **This is the operating mode.**
- **Level 3 Conditional** — *only* the already-approved validated
  auto-apply: bounded parameter corrections through
  `telemetry/auto_apply.py` when every gate demonstrably passes.
  PAI holds no adoption path of its own; "adopt" in the cycle means
  *eligible for an existing gate or Stephen's decision*.

Always Stephen approval: code, genetics/inheritance rules,
authoritative biological evidence, architecture, database/schema
changes, production deployment/push, security-sensitive changes,
anything materially altering simulation results. Approval records a
decision (`approved_pending_application`); application remains the
existing mechanisms.

## Safeguards implemented in 1.0

- **QA separation**: QA agent cannot propose; proposer cannot
  validate its own proposal/experiment (enforced, tested).
- **Eval-criteria immutability**: criteria fixed in code, hashed
  (`eval_criteria_hash` on every proposal); proposals carrying
  criteria overrides are refused. Changing criteria is a code change
  Stephen approves like any other — an agent cannot grade itself.
- **Evidence queue only**: research ingestion (OpenAlex, Europe PMC,
  PubMed — all free, no key) lands as `proposed_evidence` with
  heuristic grade + licence note; never authoritative.
- **Bounded everything**: grid ≤243 combos, replications ≤20,
  per-source ≤5 papers, memory/queue caps, 8s network timeouts,
  labelled failure (no fabricated records).
- **No live-world writes**: experiments are analytic, seeded,
  reproducible; PAI never touches organism/OSIA/PPIL state.
- **Audit log** on proposals, QA verdicts, decisions, cycles,
  evidence ingestion. Decisions honour `POKEBIO_ADMIN_TOKEN` when set
  (known unauthenticated-API limitation otherwise).

## PAI 1.0 implemented

- `backend/app/pai/core.py` — 8-agent registry with can/cannot
  permissions, improvement-cycle state machine, institutional memory
  (scientific/model/simulation/engineering/agent) on the Volume,
  proposal queue + approval workflow, evidence queue.
- `backend/app/pai/research.py` — OpenAlex/Europe PMC/PubMed
  ingestion, dedupe, heuristic evidence grading.
- `backend/app/pai/experiments.py` — Pikachu bioelectric energy
  experiment manager (labelled analytic model, not canon, not the
  live sim) + independent QA validation vs immutable criteria.
- API `/api/v1/pai/*`: status, agents, memory, proposals (+decide),
  research/ingest, evidence-queue, experiments/run, cycle/advance,
  cycles, rsi-proposals (Lane 4 read-only).
- Frontend Control Center `/pai`: agent operations, research
  ingestion + evidence queue, experiment runner + QA verdict,
  proposal/approval center, RSI proposals, memory counts.

## Roadmap (each step separately approved)

- **PAI 1.1 Research**: scheduled ingestion (weekly, bounded),
  contradiction flagging vs analogue registry, claim→trait mapping
  proposals. Still queue-only.
- **PAI 1.2 Optimization**: experiment manager over real sim
  benchmarks (parity anchor must hold), more organisms, model
  registry versioning; Optuna only if search space demands it.
- **PAI 2.0 Development**: sandboxed branch/PR proposals (OpenHands
  evaluated then), dependency/test-coverage audits as proposals.
  Merge/deploy/push remain Stephen's.
- Hypothesis generation (proposal §13) emerges from 1.1+1.2: labelled
  hypotheses with required evidence stated — never claimed discoveries.

## Honest partials

Agents are governed roles over deterministic functions, not autonomous
LLM agents yet; claim extraction is title/abstract-level; the Pikachu
model is analytic, not wired into physiology; memory is structured
JSON without semantic retrieval; scheduling beyond the existing
weekly RSI run is not created.
