# NFL Game Scout — Repository Guardrails

## Arena Data & Standings Integrity
- **No retroactive picks:** Never backfill fake pre-kickoff predictions for missed games; record them honestly in `missedGames[]` inside `docs/data/<slate>.json`.
- **Standings eligibility:** Only pre-kickoff locked picks count in Cumulative Model Standings. Mark post-kickoff runs with `modelMeta.afterKickoff: true` and halftime/demo entries with `modelMeta.excludeFromStandings: true` + `exclusionReason`.
- **Cascading re-score audit:** Whenever a post-game factual correction lands (e.g., official penalty count, play timestamp, starting QB), re-check every rubric category score for affected models before closing the fix.
- **Validate before commit:** Run `python3 scripts/arena_cli.py validate` and `python3 -m unittest discover -s tests -v`.

## Static Dashboard (`docs/`) Security Invariants
- Never modify the inline `<script>` block in `docs/index.html` unless intentionally updating its CSP SHA-256 hash and pinned test.
- Never introduce `innerHTML`, `DOMParser`, or `.style.` assignments in `docs/app.js`; build DOM nodes with `document.createElement` / `textContent` and CSS classes.

## Studio Shorts, Pronunciation & Publishing QA
- **Spoken vs. displayed spelling:** Add non-phonetic names (e.g., `Hochuli` → `Hock-yoo-lee`) to `scripts/tts_pronunciations.json`. Apply `apply_tts_pronunciations()` strictly to TTS input — keep official spelling on screen.
- **Visual frame QA:** Before uploading a rendered Short, inspect key frames (especially Scene 5 multi-model pills and dense title cards) to verify no text clipping or overlap.
- **Manifest expiry metadata:** Keep `shorts/output/studio_manifest.json` merged across slates with `kickoff_utc` and `expires_at_utc` (`--expire-hours-after-kickoff`, default `4.0` h) so downstream displays auto-retire finished games.
- **Upload kit hygiene:** Never write local machine paths (`~/...`) or OAuth/API secrets into `shorts/YOUTUBE_*UPLOAD_KIT.md`, logs, or commits.
- **Skill packaging sync:** After editing anything under `skills/nfl-game-scout/`, run `./scripts/pack-claude-skill.sh` to keep `dist/nfl-game-scout.zip` in sync.

## Core Pipeline Commands
- Multi-model run: `python3 scripts/arena_cli.py run --slate <id> --models <provider:model,...>`
- Studio Short render: `python3 scripts/render_studio_short.py --slate docs/data/<id>.json --cut all`
- YouTube Short upload: `python3 scripts/upload_youtube_short.py --file shorts/output/<file>.mp4 --title "..." --description-file ...`
