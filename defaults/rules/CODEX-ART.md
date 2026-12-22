---
type: rules
title: Codex and graphics assets (profiles that use a second agent for art)
description: How a profile delegates graphics work to Codex without burning its subscription limit; task shape, budget gate, shape-then-style pipeline, deterministic gates, failure policy.
updated: 2026-12-06
---

# 🎨 Codex and graphics assets

Applies to every project profile where the second agent is enabled (`codex.enabled`, see `sox config show`) and a task produces or processes graphics (sprites, parallax layers, textures, decoration sets). It narrows the "2D and 3D art judged by look" line of `defaults/rules/ROUTING.md` (load balancing): that line is a default, this document is how to apply it. The owner never buys API access: subscriptions and free local tools only.

## 🧪 Why (incident, the Unity game project, 2026-12-05 to 2026-12-06)
What was done:
- Codex generated images itself (pilot v1 to v5, parallax hills) on a high tier; v4 and v5 ended `blocked` with striped hills and bad seams; failed attempts still used limit.
- Large briefs on the expensive tier (`escalated`): one grass-band task ran about 40 minutes, then the limit was at 100% for hours and the next small task was blocked.
- No usage budget, no stop clause, no limit check before launching, blind reruns (a rerun against an active limit only wasted time).
- Files in the task's paths were committed by the main session while the task ran; the bridge reported them as violations (false alarm) and hid a real limit failure behind `report: null`.
- Art was judged only after generation; shapes and seams were never fixed first, so seams were luck, not construction.

What the research says (`docs/research` of the project, DETERMINISTIC-ASSET-PIPELINE-RESEARCH; sources are mostly OpenAI docs and practitioner blogs, one-source figures are estimates):
- Codex image generation uses roughly 3 to 5 times the limit of a normal turn, failed tries included.
- Controlled, repeatable asset production is shape-conditioned generation with a fixed seed (local SDXL plus ControlNet, style by reference or LoRA); deterministic scripts close seams and alpha.
- Limits are shared between local and cloud messages and depend on model, context, reasoning and tools; narrow prompts, small AGENTS.md, low reasoning for routine work, no unused MCP servers save the most.

## 📏 Rules
1. **Codex does not generate images by default.** Allowed only for one hero asset after the shape step and with the owner's yes on the budget; never in retry loops. Generation goes to a shape-conditioned local model, or to a subscription app run by the owner (for example the Gemini app) as a reference or edit step.
2. **Codex does the deterministic part:** scripts (chroma key, seam join and check, alpha, palette, entropy and stripe gates), data export from the game (silhouettes), validation. These are cheap, testable and repeatable.
3. **Pipeline is shape first, then style:** shape and layout come from game data (exact seams and ridge heights by construction); the style step paints those shapes from an accepted reference plate; scripts re-impose alpha from the shape and run the gates; the owner accepts; the recipe (seed, weights, versions, prompt, input shape) is stored next to the asset.
4. **A task is one step:** one goal, a file list, a done criterion, the test command, at most about 15 minutes of work, and a stop clause ("if not done after about 15 minutes, stop and report BLOCKED with what remains"). No "investigate everything". Read only the files needed; run the test filter once after the change and once after fixes.
5. **Cheapest tier by default** (omit `model` in the handoff, the bridge picks the default). Escalate only on evidence (failed gate or BLOCKED with `escalate`), never at planning time. Never use a high tier for image work.
6. **Budget gate before launch:** read the project limit file or `/status`; if limited, do not queue a run, send the step to a tier agent or wait. After a limit hit the owner may clear the record; do not rerun against an active record. Log the usage before and after each task (`modules/tools/scripts/routing_log.py`) so the owner decides on data.
7. **Hands off a running task:** do not edit or commit files inside the task's `allowed_paths` (or the documents it updates) while it runs; keep `allowed_paths` narrow; a `violations` list without a Codex report is checked against `git log` before trusting it.
8. **Failure policy:** two `blocked` or failed results on the same art step: stop, change the method (not the prompt), and ask the owner; log the lesson (`skill_learn.py add`).
9. **Sequential and granular:** one Codex task at a time per project (shared tree and shared limit), small tasks over one big one, plan with the high tier once in the main session.

## 🧾 Task template (handoff brief paragraph)
```
USAGE BUDGET (limit is tight): do ONLY this one step. Read only the files named or found with grep/graphify.
Run the test command once after the change and once after fixes. No exploratory refactors, no image generation.
If not done after about 15 minutes of work: stop, leave nothing half-done, report BLOCKED with what remains.
Report in at most 8 bullets: what changed, tests added, what could not be verified.
```

## 🧩 Lessons from the terrain-only pilot (the Unity game project, 2026-12-07)
- An image model redraws the whole picture: "keep every pixel outside the band identical" cannot be promised by generation. Cut a crop around the area (context on both sides), let the model repaint only the band at 1:1 scale, and paste the band back with a script and a soft mask. Pixels outside the band are then identical by construction.
- Give the alpha rule only for the repainted area. A rule like "fully opaque below the edge" over the whole image contradicts "outside unchanged" when the source has soft or translucent pixels, and the task ends BLOCKED (H-20261207-004).
- Tileable strips: shift the image by half its width with wrap-around so the tile join sits in the middle, repaint the join there, shift back. One generation fixes both ends together and the ends match each other.
- Scripts cannot repair colour problems at tile ends (neon lines, brown bands, vertical smears): smoothing and smearing colours made it worse. Use scripts for geometry (spike removal, soft masks, wrap shift, profile extraction) and the model for texture.
- One owner yes allows one hero image per task; each further image needs a new task and a new yes. Expect two generations per layer (terrain-only image, join repaint).

## 🔗 Related
- `defaults/rules/ROUTING.md` (tiers, load balancing, feedback loop), `defaults/rules/MEASUREMENTS.md` (report numbers with their source).
- Project docs of the incident: `docs/research/DETERMINISTIC-ASSET-PIPELINE-RESEARCH.md`, `docs/research/BIOME-LAYER-ARCHITECTURE-RESEARCH.md`, `docs/specs/BIOME-LAYER-ROLES-F3-SPEC.md` in the Unity game project.
