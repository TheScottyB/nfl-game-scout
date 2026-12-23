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
- **Plain-English narration & spoken-only lexicon:** Prefer hand-written `game.studioNarration` (`{scene_slug: {Alex, Maya}}`) in `docs/data/<slate>.json` over raw stat dumps; keep non-phonetic proper nouns in `scripts/tts_pronunciations.json` and shorthand expansion in `scripts/tts_pronunciation.py` (strictly for TTS input — never alter on-screen spelling).
- **Single-voice consistency:** Never mix `macos-say` or `lite` fallback voices into a Gemini Studio Short. Run with `--tts-workers 1` without `--allow-say-fallback`; use `VERTEX_ACCESS_TOKEN` (`gemini-3.8-flash-tts@vertex-lines`) or `GEMINI_PAID_API_KEY` when Free Tier 10 RPD is exhausted.
- **Audio + storyboard QA before upload:** Before uploading any Short, listen to the extracted `.mp3` audio track and inspect a full-video contact-sheet storyboard (e.g., via `video-watcher`) to verify consistent voices, natural pronunciation, winner-first score reads, readable HUD accent contrast against dark cards, and zero text clipping.
- **Live YouTube parity before commit:** When replacing published Shorts, delete old IDs with `scripts/upload_youtube_short.py --delete <videoId>`, upload replacements with `--file`, and verify both deletions and live public metadata via the YouTube Data API before committing updated `studioShortUrl` entries.
- **Manifest expiry metadata:** Keep `shorts/output/studio_manifest.json` merged across slates with `kickoff_utc` and `expires_at_utc` (`--expire-hours-after-kickoff`, default `4.0` h) so downstream displays auto-retire finished games.
- **Upload kit hygiene:** Never write local machine paths (`~/...`) or OAuth/API secrets into `shorts/YOUTUBE_*UPLOAD_KIT.md`, logs, or commits.
- **Skill packaging sync:** After editing anything under `skills/nfl-game-scout/`, run `./scripts/pack-claude-skill.sh` to keep `dist/nfl-game-scout.zip` in sync.

## Core Pipeline Commands
- Multi-model run (Engine v2 default): `python3 scripts/arena_cli.py run --slate <id> --models <provider:model,...>`
- Multi-model run (Engine v3.0.0 two-stage market-blind → edge-gated): `python3 scripts/arena_cli.py run --slate <id> --engine v3 --edge-gate 2.0 --total-gate 2.5 --models gemini:gemini-helium@medium,vertex:gemini-4-neon@medium,vertex:gemini-4-carbon@medium,claude-cli:opus@high,mistral:mistral-large-4@medium`
- Mistral provider pilot: `mistral:<model>[@low|medium|high]` reads `MISTRAL_API_KEY` from env or macOS Keychain (`MISTRAL_API_KEY`) and strips `thinking` content blocks before JSON parsing (`mistral:mistral-large-4@medium`).
- Zero-leakage Engine v3 replay & backtest: `python3 scripts/backtest_engine.py --models <specs> --edge-gate 2.0 --total-gate 2.5 --pass-label pass1 --out <path>`
- Roadmap & v3 spec: [docs/ENGINE_ROADMAP_V3_TO_V8.md](./docs/ENGINE_ROADMAP_V3_TO_V8.md) · Outlier forensics: [docs/reports/ENGINE_V3_OUTLIER_FORENSICS.md](./docs/reports/ENGINE_V3_OUTLIER_FORENSICS.md)
- Studio Short render: `python3 scripts/render_studio_short.py --slate docs/data/<id>.json --cut all`
- YouTube Short upload: `python3 scripts/upload_youtube_short.py --file shorts/output/<file>.mp4 --title "..." --description-file ...`
- YouTube Short takedown: `python3 scripts/upload_youtube_short.py --delete <videoId>`
