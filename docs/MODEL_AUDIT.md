# Model audit — all 151 species

Generated 2026-12-14 by `frontend/scripts/audit-models.mjs` (Stephen directive 2026-12-14: incorporate all fixes for each and every model/animation).
Geometry/skeleton audit only — not visual proof. Models remain URL-only; this file and `model-audit.json` contain measured numbers/names, no assets.

Audited OK: **151/151** · fetch failures: **0** · orientation corrections (heuristic): **2** · generated face corrections: **55** · multi-head suppressions: **8** · species flagged for visual check: **78**

## Per-family coverage

| Family | n | clips | rigged | static | orient corr | face corr | uncertain | fetch fail | mean movement coverage |
|---|---|---|---|---|---|---|---|---|---|
| amorphous | 5 | 3 | 1 | 1 | 0 | 1 | 3 | 0 | 0.80 |
| aquatic | 12 | 0 | 5 | 7 | 0 | 3 | 7 | 0 | 0.38 |
| avian | 14 | 2 | 11 | 1 | 0 | 2 | 7 | 0 | 0.90 |
| bipedal | 48 | 5 | 32 | 11 | 1 | 19 | 21 | 0 | 0.74 |
| floating | 10 | 2 | 4 | 4 | 0 | 2 | 8 | 0 | 0.40 |
| insectoid | 12 | 1 | 11 | 0 | 0 | 7 | 5 | 0 | 0.71 |
| multi-limbed | 10 | 0 | 7 | 3 | 0 | 0 | 8 | 0 | 0.30 |
| plant | 9 | 0 | 7 | 2 | 1 | 3 | 4 | 0 | 0.00 |
| quadrupedal | 24 | 5 | 16 | 3 | 0 | 18 | 9 | 0 | 0.88 |
| serpentine | 7 | 1 | 6 | 0 | 0 | 0 | 6 | 0 | 0.86 |

## How runtime consumes this

- Orientation: hand-verified table → audit registry correction → live skeleton heuristic → identity.
- Face: hand correction → audit-generated correction (appendage-excess) → systematic v2 registration.
- Multi-head suppression, wing source and movement coverage are recorded per species in `model-audit.json`.
- Uncertain entries keep conservative identity/fallback behaviour; they are listed below for visual checks, not silently corrected.

## Species needing visual check

- **butterfree** (insectoid): extreme bbox aspect — scale check
- **weedle** (insectoid): orientation: segment-chain posture
- **kakuna** (insectoid): orientation: missing head/hips landmarks; no head bone
- **rattata** (quadrupedal): orientation: up axis not dominant
- **fearow** (avian): orientation: up axis not dominant; extreme bbox aspect — scale check
- **ekans** (serpentine): extreme bbox aspect — scale check
- **arbok** (serpentine): orientation: missing head/hips landmarks; no hips bone; extreme bbox aspect — scale check
- **pikachu** (bipedal): orientation correction applied by heuristic — visual check
- **clefairy** (bipedal): orientation: missing head/hips landmarks; no head bone; no hips bone; static model — whole-body movement only
- **vulpix** (quadrupedal): orientation: up axis not dominant
- **jigglypuff** (bipedal): no head bone
- **zubat** (avian): orientation: missing head/hips landmarks; no head bone; no hips bone; avian wings structural only
- **golbat** (avian): orientation: missing head/hips landmarks; no head bone; no hips bone; avian wings structural only; extreme bbox aspect — scale check; static model — whole-body movement only
- **oddish** (plant): orientation: missing head/hips landmarks; no head bone
- **paras** (insectoid): orientation: missing head/hips landmarks; no hips bone
- **dugtrio** (serpentine): orientation: missing head/hips landmarks; no hips bone
- **persian** (quadrupedal): orientation: up axis not dominant
- **mankey** (bipedal): no head bone
- **primeape** (bipedal): no head bone
- **growlithe** (quadrupedal): orientation: up axis not dominant
- **arcanine** (quadrupedal): orientation: up axis not dominant
- **poliwag** (aquatic): orientation: missing head/hips landmarks; no head bone; no hips bone; static model — whole-body movement only
- **machoke** (bipedal): extreme bbox aspect — scale check
- **machamp** (bipedal): extreme bbox aspect — scale check
- **weepinbell** (plant): orientation correction applied by heuristic — visual check
- **tentacool** (multi-limbed): orientation: missing head/hips landmarks; no head bone
- **tentacruel** (multi-limbed): orientation: missing head/hips landmarks; no head bone
- **geodude** (floating): orientation: up axis not dominant; extreme bbox aspect — scale check
- **graveler** (multi-limbed): no head bone
- **golem** (bipedal): orientation: up axis not dominant
- **ponyta** (quadrupedal): orientation: missing head/hips landmarks; no head bone; no hips bone; extreme bbox aspect — scale check; static model — whole-body movement only
- **magnemite** (floating): orientation: missing head/hips landmarks; no head bone; no hips bone; static model — whole-body movement only
- **magneton** (floating): orientation: missing head/hips landmarks; no head bone; no hips bone; static model — whole-body movement only
- **doduo** (avian): avian wings structural only
- **dodrio** (avian): avian wings structural only
- **shellder** (aquatic): orientation: missing head/hips landmarks; no head bone; no hips bone; static model — whole-body movement only
- **gastly** (floating): orientation: missing head/hips landmarks; no head bone; no hips bone; static model — whole-body movement only
- **haunter** (floating): orientation: missing head/hips landmarks; no head bone; no hips bone; static model — whole-body movement only
- **onix** (serpentine): orientation: missing head/hips landmarks; no head bone; no hips bone; extreme bbox aspect — scale check
- **drowzee** (bipedal): orientation: missing head/hips landmarks; no head bone; no hips bone; static model — whole-body movement only
- **hypno** (bipedal): orientation: missing head/hips landmarks; no head bone; no hips bone; static model — whole-body movement only
- **krabby** (multi-limbed): orientation: missing head/hips landmarks; no head bone; no hips bone; static model — whole-body movement only
- **kingler** (multi-limbed): orientation: missing head/hips landmarks; no head bone; no hips bone; static model — whole-body movement only
- **voltorb** (amorphous): orientation: missing head/hips landmarks; no head bone
- **electrode** (amorphous): orientation: missing head/hips landmarks; no head bone; no hips bone; static model — whole-body movement only
- **exeggcute** (plant): orientation: missing head/hips landmarks; no head bone; no hips bone; static model — whole-body movement only
- **hitmonlee** (bipedal): orientation: missing head/hips landmarks; no head bone; no hips bone; static model — whole-body movement only
- **hitmonchan** (bipedal): extreme bbox aspect — scale check
- **lickitung** (bipedal): orientation: missing head/hips landmarks; no head bone; no hips bone; static model — whole-body movement only
- **koffing** (floating): orientation: missing head/hips landmarks; no head bone; no hips bone; static model — whole-body movement only
- **weezing** (floating): orientation: missing head/hips landmarks; no head bone; no hips bone; static model — whole-body movement only
- **rhyhorn** (quadrupedal): orientation: missing head/hips landmarks; no head bone; no hips bone; static model — whole-body movement only
- **chansey** (bipedal): orientation: missing head/hips landmarks; no head bone; no hips bone; static model — whole-body movement only
- **tangela** (plant): orientation: missing head/hips landmarks; no head bone; no hips bone; static model — whole-body movement only
- **horsea** (aquatic): orientation: missing head/hips landmarks; no head bone; no hips bone; static model — whole-body movement only
- **seadra** (aquatic): orientation: missing head/hips landmarks; no head bone; no hips bone; static model — whole-body movement only
- **goldeen** (aquatic): orientation: missing head/hips landmarks; no head bone; no hips bone; static model — whole-body movement only
- **seaking** (aquatic): orientation: missing head/hips landmarks; no head bone; no hips bone; static model — whole-body movement only
- **mr-mime** (bipedal): extreme bbox aspect — scale check
- **jynx** (bipedal): orientation: missing head/hips landmarks; no head bone; no hips bone; static model — whole-body movement only
- **electabuzz** (bipedal): orientation: missing head/hips landmarks; no head bone; no hips bone; static model — whole-body movement only
- **magmar** (bipedal): orientation: missing head/hips landmarks; no head bone; no hips bone; static model — whole-body movement only
- **pinsir** (insectoid): extreme bbox aspect — scale check
- **tauros** (quadrupedal): orientation: missing head/hips landmarks; no head bone; no hips bone; static model — whole-body movement only
- **lapras** (aquatic): orientation: missing head/hips landmarks; no head bone; no hips bone; static model — whole-body movement only
- **ditto** (amorphous): orientation: missing head/hips landmarks; no head bone; no hips bone
- **jolteon** (quadrupedal): orientation: up axis not dominant
- **porygon** (floating): orientation: up axis not dominant; feet 0.194 bone-spans above lowest bone (tail/appendage below feet may lift grounding)
- **omanyte** (multi-limbed): no head bone
- **omastar** (multi-limbed): no head bone
- **kabuto** (multi-limbed): orientation: missing head/hips landmarks; no head bone; no hips bone; static model — whole-body movement only
- **kabutops** (bipedal): orientation: missing head/hips landmarks; no head bone; no hips bone; static model — whole-body movement only
- **aerodactyl** (avian): orientation: up axis not dominant
- **snorlax** (bipedal): orientation: missing head/hips landmarks; no head bone; no hips bone; static model — whole-body movement only
- **articuno** (avian): feet 0.626 bone-spans above lowest bone (tail/appendage below feet may lift grounding)
- **dratini** (serpentine): extreme bbox aspect — scale check
- **dragonair** (serpentine): extreme bbox aspect — scale check
- **mewtwo** (bipedal): feet 0.304 bone-spans above lowest bone (tail/appendage below feet may lift grounding)

## Limits

- Mesh bounds are bind-pose accessor bounds through node transforms (Draco geometry not decoded); skinned deformation can differ.
- Painted-eye positions are not detected from textures; face corrections derive from appendage geometry above the head bone.
- Static models (no skeleton) get whole-body procedural movement and family-fallback face anchoring only.
