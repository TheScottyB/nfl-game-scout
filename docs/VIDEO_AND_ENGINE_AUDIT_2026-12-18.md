# NFL Game Scout — Studio v2 Video & Prediction Engine Audit

**Audit Date:** Friday, Dec 18, 2026 (NFL Week 15)  
**Baseline Commit Audited:** `b295f1e` (`origin/main`) + uncommitted `docs/data/2026-week14-mnf-week15-tnf.json`  
**Scope:** All 10 rendered Studio v2 MP4s in `shorts/output/`, 8 live YouTube Shorts uploads, `shorts/output/studio_manifest.json`, `docs/data/*.json`, `scripts/arena_cli.py`, `scripts/render_studio_short.py`, `scripts/tts_pronunciations.json`, and web-verified final scores for all 6 ungraded completed games.  
**Auditor:** `@video-auditor` (read-only audit; no code or data files modified)

---

## Executive Summary

- **Average Studio v2 Broadcast Production Score:** **67.3 / 100** across 10 videos (range: **51/100** Black Friday `DEN @ PIT` to **78/100** Thanksgiving `KC @ BUF`).
- **YouTube Distribution Signal:** **486 total views, 9 likes, 0 comments** across 8 live uploads. Thanksgiving individual games averaged **128.0 views** (`122–138`), while Black Friday collapsed to **18 views** (-86%) and Week 12 Marquee averaged **15.3 views** (`8–25`, -88%). Week 14 MNF and Week 15 TNF were **never uploaded to YouTube**.
- **Top 5 Systemic Defects Holding Back Studio v2 & the Engine:**
  1. **Zero real motion video + 100% synth music fallback:** Every single Studio v2 video (including Thanksgiving!) fell back to `python-broadcast-synth-118bpm` and static comic plates with Ken Burns `zoompan`.
  2. **HUD defects on post-Thanksgiving cuts:** Hard mid-word truncation (`"causes a"`, `"emergency pro"`, `"favoring a lo"` on Black Friday; `"..."` cutoffs across Week 12/14/15), away-home score order bug (`PICK: JAX 16 – 20` contradicting VO *"20 to 16"*), giant dense ALL-CAPS summary pills, clunky `"~16% — SCOUT ESTIMATE CRAZY SURPRISE CALL"` top-right badges, and a full placeholder scene (`REF CREW: TBA (ASSIGNED TUESDAY BY NFL)`) on `SF @ LAC`.
  3. **Voice/pronunciation regressions:** Black Friday mixed two TTS models (`gemini-3.8-flash-tts` + `gemini-3.8-flash-lite-tts`) and read raw JSON strings aloud (`"light rain slash drizzle"`, `"10.13 accepted penalties per game"`). `SF @ LAC` spoke `47.0` as **`"forty-seven and zero"`**, and `CAR @ TB` mispronounced Mike Bercovici despite an existing `tts_pronunciations.json` entry.
  4. **Prediction engine hygiene & schema drift:** `gemini-2.5-flash` on `CAR @ TB` echoed 4 literal prompt placeholders (`"the side you take against the listed spread"`, `"against the listed total"`, and two `"your own estimate"` strings). All 3 Black Friday models anchored on `"~9%"`. `2026-week14-mnf-week15-tnf.json` is missing from `docs/data/slates.json` (hiding 2 `orgChart.tiers` length=5 validation errors from `arena_cli.py validate`) and carries only 1 model (`gemini-3.1-pro`).
  5. **6 completed games remain ungraded:** Black Friday (`DEN @ PIT`), Week 12 (`SEA @ SF`, `LV @ CLE`, `CAR @ TB`), Week 14 MNF (`PIT @ JAX`), and Week 15 TNF (`SF @ LAC`) have no `result` or 100-pt grades in the repo. Game-consensus winner record across all 11 completed games is **6/11 (54.5%)**, and all 4 multi-model ungraded games had **zero model splits** (100% 3/3 consensus — high correlated groupthink).

---

## 1. Broadcast Production Rubric (100 Points)

| Category | Max | What Was Evaluated |
| --- | ---: | --- |
| **Hook & Retention** | 15 | First 3 seconds, narrative tension vs generic TV-guide intro, runtime discipline, publish lead time |
| **Visual Quality & Motion** | 20 | Plate uniqueness/craft, stadium/weather specificity, true motion video vs static Ken Burns `zoompan` |
| **HUD Readability & Layout** | 15 | Contrast, wrapping, Shorts safe zones, truncation bugs, score ordering, density |
| **Voice / Pronunciation / Pacing** | 20 | Single-model voice consistency, spoken-English naturalness, proper-noun & decimal pronunciation |
| **Audio Mix & Music Bed** | 15 | Loudness (`-14 LUFS`), true peak, voice gaps/clearance, music energy vs flat synth loop |
| **Analytical Depth & Narrative Punch** | 15 | Coaching/ref/weather insight, model diversity/consensus nuance, factual freshness & outcome calibration |

---

## 2. Full Scored Matrix — All 10 Studio v2 Videos

| # | Video (Slug) | Dur / Size | Loudness / Peak | YT Views / Likes / Cmt | Hook (15) | Vis (20) | HUD (15) | Voice (20) | Mix (15) | Depth (15) | **Total** |
| ---: | --- | --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 1 | `03-chiefs-at-bills-thanksgiving-2026-studio.mp4` | 79.9s / 16.83 MB | `-14.0 LUFS` / `-1.4 dBFS` | `124 / 2 / 0` | 14 | 12 | 13 | 17 | 9 | 13 | **78** |
| 2 | `00-thanksgiving-2026-all-3-freak-plays-studio.mp4` | 79.5s / 15.47 MB | `-14.0 LUFS` / `-1.8 dBFS` | `38 / 1 / 0` | 14 | 12 | 13 | 17 | 9 | 12 | **77** |
| 3 | `01-bears-at-lions-thanksgiving-2026-studio.mp4` | 74.5s / 15.65 MB | `-14.0 LUFS` / `-1.5 dBFS` | `122 / 2 / 0` | 13 | 12 | 13 | 17 | 9 | 12 | **76** |
| 4 | `02-eagles-at-cowboys-thanksgiving-2026-studio.mp4` | 76.7s / 15.06 MB | `-14.0 LUFS` / `-1.5 dBFS` | `138 / 3 / 0` | 13 | 12 | 13 | 17 | 9 | 10 | **74** |
| 5 | `01-steelers-at-jaguars-2026-week14-mnf-week15-tnf-studio.mp4` | 90.1s / 18.10 MB | `-14.0 LUFS` / `-1.4 dBFS` | *Not uploaded* | 11 | 10 | 8 | 16 | 9 | 12 | **66** |
| 6 | `01-seahawks-at-49ers-2026-week12-marquee-studio.mp4` | 85.2s / 16.86 MB | `-14.1 LUFS` / `-1.5 dBFS` | `25 / 1 / 0` | 9 | 9 | 10 | 15 | 9 | 12 | **64** |
| 7 | `02-49ers-at-chargers-2026-week14-mnf-week15-tnf-studio.mp4` | 88.3s / 18.55 MB | `-14.0 LUFS` / `-1.4 dBFS` | *Not uploaded* | 12 | 10 | 8 | 14 | 9 | 11 | **64** |
| 8 | `03-panthers-at-buccaneers-2026-week12-marquee-studio.mp4` | 84.3s / 16.68 MB | `-14.0 LUFS` / `-1.3 dBFS` | `8 / 0 / 0` | 9 | 10 | 10 | 14 | 9 | 10 | **62** |
| 9 | `02-raiders-at-browns-2026-week12-marquee-studio.mp4` | 82.5s / 17.19 MB | `-14.0 LUFS` / `-1.4 dBFS` | `13 / 0 / 0` | 9 | 9 | 10 | 15 | 9 | 9 | **61** |
| 10 | `01-broncos-at-steelers-2026-black-friday-studio.mp4` | 101.3s / **20.07 MB** | `-14.0 LUFS` / `-1.5 dBFS` | `18 / 0 / 0` | 8 | 10 | 7 | 10 | 8 | 8 | **51** |
| — | **Catalog Mean (n=10)** | **84.2s / 17.05 MB** | **`-14.0 LUFS` / `-1.5 dBFS`** | **486 / 9 / 0** (8 live) | **11.2** | **10.6** | **10.5** | **15.4** | **8.9** | **10.7** | **67.3** |

*Technical baseline note:* All 10 files are `1080x1920`, `h264/yuv420p`, `30 fps`, `aac/48000Hz/2ch`, `va_delta_sec <= 0.0327s`, tail RMS `-68.6` to `-91.0 dB`, and LRA `2.7–5.1 LU`. Master loudness engineering is already broadcast-clean. The only technical cap violation is Black Friday at **20.07 MB** (`21,041,885 bytes`), exceeding the `20.0 MB` default cap in `verify_rendered_short` (`studio_manifest.json` recorded `"passed": true` because a higher `--max-mb` was supplied at render time).

---

## 3. Live YouTube Upload & Metrics Audit (Read-Only)

Fetched via `youtube_api.py video <id>` (OAuth connected, channel `threebatdrone` for uploaded Shorts):

| Video | YouTube ID | Published (UTC) | Duration | Tags | Views | Likes | Comments | Exact Live Title |
| --- | --- | --- | --- | ---: | ---: | ---: | ---: | --- |
| Thanksgiving Supercut | `jLTHaBAOj44` | `2026-11-24T04:21Z` | `PT1M19S` | 0 | 38 | 1 | 0 | `71-Yd Free Kick → MNF Blackout → 3 NFL Thanksgiving Freak Plays! #shorts` |
| `CHI @ DET` | `7BTGwW-2eIE` | `2026-11-24T04:22Z` | `PT1M13S` | 0 | 122 | 2 | 0 | `CHI vs DET Studio Scout: Eligible-Tackle Trick-Play War (~14%)! #shorts` |
| `PHI @ DAL` | `0-Kq5a_UfKI` | `2026-11-24T04:26Z` | `PT1M16S` | 0 | 138 | 3 | 0 | `PHI vs DAL Studio Scout: Sun-Glare Muff + 68-Yd Record Kick! #shorts` |
| `KC @ BUF` | `J-iVIHvIjQ8` | `2026-11-24T04:27Z` | `PT1M19S` | 0 | 124 | 2 | 0 | `KC vs BUF Studio Scout: Reverse 13 Seconds in the Freeze (~10%)! #shorts` |
| `DEN @ PIT` (BF) | `VHVyai__PDQ` | `2026-11-27T19:21Z` | `PT1M42S` | 6 | 18 | 0 | 0 | `DEN vs PIT Studio Scout: The South-End Gust Safety (~9%)! #shorts` |
| `SEA @ SF` | `bl0ToDQUFXI` | `2026-11-28T17:47Z` | `PT1M26S` | 6 | 25 | 1 | 0 | `SEA vs SF Studio Scout: The End-Zone Holding Safety (~18%)! #shorts` |
| `LV @ CLE` | `v4nQPfJihDU` | `2026-11-28T17:47Z` | `PT1M23S` | 6 | 13 | 0 | 0 | `LV vs CLE Studio Scout: The Lake Erie Special Teams Disaster (~25%)! #shorts` |
| `CAR @ TB` | `kdBNLbAr-u0` | `2026-11-28T17:48Z` | `PT1M25S` | 6 | 8 | 0 | 0 | `CAR vs TB Studio Scout: The 60-Yard Kicking Duel (~35%)! #shorts` |

**Key Distribution Findings:**
- **Zero comments across all 8 videos** — end-of-video CTAs (`"Link is in the description"`) ask viewers to leave YouTube instead of inviting a polarizing reply in comments (e.g., *"Which upset hits Sunday — drop your score"*).
- **Publish timing crushed Black Friday:** `DEN @ PIT` went live `2026-11-27T19:21Z` — only **39 minutes before kickoff** (`20:00Z`), starving discovery. By contrast, Thanksgiving Shorts posted ~38–45 hours before kickoff!
- **Upload kit drift (`shorts/YOUTUBE_STUDIO_UPLOAD_KIT.md`):**
  - Lists `00-2026-week14-mnf-week15-tnf-all-freak-plays-studio.mp4`, which **does not exist on disk**.
  - Mid-word title truncation from `sc_title[:42]` (`scripts/render_studio_short.py:980`): `"Short-Week Slide Protection Mix-Up Trigger (~14% — scout estimate)! #shorts"`.
  - Leaking `(~16% — scout estimate)` directly into YouTube titles kills curiosity/click-through rate.

---

## 4. Per-Video Visual & Audio Findings (Contact Sheets + MP3 Listening)

Contact sheets and `.mp3` audio extracts were generated into `/tmp/nfl-audit/` (with `format=yuvj420p` for FFmpeg 8 MJPEG) and inspected directly with `read_file`.

### Thanksgiving Batch (`74–80s`, Best Overall Craft)
- **`00-thanksgiving-2026-all-3-freak-plays-studio.mp4` (77/100):** Best opening hook in the catalog (*"Sunday in Mexico City, our AI called a 70-yard free kick and a 71-yarder missed by one yard!"*). Zero HUD truncation, strong contrast, crisp Alex/Maya chemistry. Weaknesses: static Ken Burns + flat `python-broadcast-synth-118bpm` bed + generic neon-orb outro plate.
- **`01-bears-at-lions` (76/100):** Strong Ben Johnson return hook, unique Hochuli ref art, Dan Skipper/Hank Fraley coaching angle, clean typography. Single-model pick (`43/100` graded).
- **`02-eagles-at-cowboys` (74/100):** Top YouTube performer (138 views, 3 likes). Great sun-glare glass visual and Adrian Hill DPI card. **Factual defect:** VO & HUD touted Tanner McKee instead of actual starter Joe Milton III (`37/100` graded).
- **`03-chiefs-at-bills` (78/100):** Top-scored video. Great Reverse 13 Seconds hook, breath vapor on Alex Kemp ref art, `72/100` accuracy (nailed BUF `-2.5` & exact 3-pt margin). Minor stale-injury ding: Kenneth Walker III (inactive, groin).

### Black Friday (`101.3s`, Severe Regression)
- **`01-broncos-at-steelers` (51/100):**
  - **Voice mismatch (confirmed in `studio_assets/01-broncos-at-steelers/*.source.txt` & audible in MP3):** Scenes 1–4 used `gemini-3.8-flash-tts`; Scene 5 (`05-pick-arena`) switched to **`gemini-3.8-flash-lite-tts`**.
  - **Raw JSON spoken aloud:** *"10.13 accepted penalties per game, low to moderate"*, *"light rain slash drizzle, 14 to 17 miles per hour west southwest gusts to 30 miles per hour"*, *"Denver plus 4.0 versus Pit minus 3.5"*.
  - **Hard mid-word HUD truncation (no ellipsis):** `"causes a"`, `"emergency pro"`, `"favoring a lo"`.
  - **Over size cap:** `20.07 MB` (> `20.0 MB` default).

### Week 12 Marquee (`82–85s`, Voice Fixed, Visual/Hook Regression)
- **`01-seahawks-at-49ers` (64/100)**, **`02-raiders-at-browns` (61/100)**, **`03-panthers-at-buccaneers` (62/100):**
  - **Fixed:** Single consistent voice (`gemini-3.8-flash-tts@vertex-lines`) restored; clean conversational English.
  - **Generic TV-guide hooks:** *"Sunday afternoon on Fox..."*, *"Sunday Night Football on NBC..."*, *"Monday Night Football on ESPN..."* (no tension or stake in the first 3 seconds — huge contributor to 8–25 view collapse).
  - **Reused referee art:** All 3 games display the **exact same** referee illustration (same pose, yellow flag arc, rain background).
  - **HUD defects:** Top-left pill wraps awkwardly to 2 lines; mid-sentence ellipsis truncation (`"Lucas..."`, `"Kocurek's..."`, `"17.4 2026 ACCEPTED..."`, `"Pass..."`, `"gives..."`, `"Clete..."`); **away-home score bug** on Pick cards (`"SF (16-20)"`, `"CLE (13-20)"`, `"CLE (10-20)"`).
  - **Pronunciation catch:** `CAR @ TB` mispronounced **Mike Bercovici** (heard as *"Ber-KO-vee-ak"*) even though `scripts/tts_pronunciations.json:35` maps `"Bercovici": "Bur-koh-vee-chee"`. Recommend auditioning alternate phonetic respelling (e.g., `"Bur-kuh-vee-see"`). `Kocurek` (`Koh-sir-ick`) is intelligible though slightly stiff.

### Week 14 MNF / Week 15 TNF (`88–90s`, Better Hooks, Worst HUD Clutter & Stale Draft Data)
- **`01-steelers-at-jaguars` (66/100):** Better hook (*"Tonight on Monday Night Football, two 8-and-4 teams collide..."*) and great Ron Torbert officiating split (`13-1` vs `1-5`) + Cam Little 70-yd preseason callback. **Critical HUD bugs:** Pick card reads **`PICK: JAX 16 – 20`** while VO says *"Jacksonville survives at home 20 to 16"*; massive 5-line ALL-CAPS teal summary pill; clunky top-right pill **`~16% — SCOUT ESTIMATE CRAZY SURPRISE CALL`**; truncated `"ABOVE..."`, `"(who bombed..."`. Single model (`gemini-3.1-pro`), `image_models: ["cached"]`, **never uploaded**.
- **`02-49ers-at-chargers` (64/100):** Strong Harbaugh-revenge hook. **Critical defects:**
  - **TTS decimal bug:** Speaks `47.0` as **`"forty-seven and zero"`** (`tts_pronunciation.py` lacks `.0` decimal normalization).
  - **Placeholder scene aired:** Renders **`REF CREW: TBA (ASSIGNED TUESDAY BY NFL)`** for an entire scene and VO literally says *"isn't announced until Tuesday"*.
  - **Same HUD clutter:** Giant 6-line ALL-CAPS teal summary pill, clunky `"~14% — SCOUT ESTIMATE CRAZY SURPRISE CALL"`, truncated `"on a 4-day..."`, `"an..."`, `"between..."`. Single model (`gemini-3.1-pro`), **never uploaded**.

---

## 5. Code & Prediction Engine Audit

### Concrete Bugs Found (Baseline `b295f1e`)

1. **Prompt placeholder echo (`docs/data/2026-week12-marquee.json`):** `panthers-at-buccaneers` -> `gemini-2-5-flash` echoed 4 literal prompt hints defined in `HEAD:scripts/arena_cli.py:35-37,392-407,642-657`:
   - `spreadLean`: `"CAR +2.5 — the side you take against the listed spread"`
   - `totalLean`: `"Over 43.5 — against the listed total"`
   - `surpriseCall.probability`: `"~15% — your own estimate"`
   - `bonusSleeper.probability`: `"~20% — your own estimate"`
   - *Fix status:* `@engine-architect` Wave 1 is adding `PLACEHOLDER_PATTERNS` rejection + retry logic.
2. **Hidden schema mismatch in `2026-week14-mnf-week15-tnf.json`:**
   - Not registered in `docs/data/slates.json`, so `python3 scripts/arena_cli.py validate` reported `OK` even though direct `validate_slate_dict()` fails with:
     - `steelers-at-jaguars.orgChart.tiers: expected 4 tiers, found 5`
     - `49ers-at-chargers.orgChart.tiers: expected 4 tiers, found 5`
   - Also carries only **1 prediction model** (`gemini-3.1-pro` via `antigravity-scout`), not a 3-model Arena comparison.
3. **Stale model lineup, silent reroutes & correlated anchoring:**
   - Black Friday & Week 12 used `gemini-3-flash-preview`, `gemini-2.5-flash`, and `claude-sonnet-5-5` (no Gemini Helium, Gemini 4 Neon/Carbon, or Claude Opus).
   - **Dec 2026 deprecations & silent reroutes (critical provenance risk):**
     - Since **Dec 1, 2026**, `gemini-2.5-pro` silently reroutes to `gemini-3.8-flash` and `gemini-2.5-flash` silently reroutes to `gemini-3.5-flash-lite` — meaning historical/future runs specifying `gemini-2.5-*` do **not** reflect the true model identity labeled on the Arena board.
     - Since **Dec 15, 2026**, `gemini-4-argon` is deprecated (silently reroutes to `gemini-4-carbon`).
     - Legacy preview TTS and Live models are retired in favor of `gemini-3.8-flash-tts` and `gemini-4-live`.
   - **Probability anchoring:** All 3 Black Friday models returned `"probability": "~9%"`.
   - **Zero consensus splits:** All 4 multi-model ungraded games were unanimous 3/3 (and all 3 models predicted the **exact same `27-24`** score on `CAR @ TB`).
4. **Media pipeline fallbacks (`scripts/render_studio_short.py`):**
   - **Music (`lines 1902–1931`):** Only tries `lyria-3.5` / `lyria-3-clip-preview` (no `lyria-4`), silently falling back to `python-broadcast-synth-118bpm` across **all 10 videos** (confirmed via `music_bed.source.txt` and `studio_manifest.json`).
   - **Visual plates (`lines 1495–1518`, `2209–2233`):** Hardcoded `gemini-nano-banana-2.1` + static Ken Burns `zoompan`. No motion video plate (`gemini-omni-1.2-flash`) backend.
   - **Winner-first score bug (`lines 871, 1236`):** Hardcodes `f"{proj['away']} – {proj['home']}"` right next to `PICK: {winner}`, producing `PICK: JAX 16 – 20` and `"SF (16-20)"`.
   - **Hard string slicing (`lines 901–902, 980`):** Slices captions `[:52]` / `[:115]` and YouTube titles `sc_title[:42]` mid-word.
5. **Pronunciation gaps (`scripts/tts_pronunciation.py` + `tts_pronunciations.json`):**
   - No `.0` decimal cleanup (causes `"47.0"` -> `"forty-seven and zero"`).
   - `"Bercovici": "Bur-koh-vee-chee"` still sounded off on Vertex TTS; needs ear-tested respelling.

---

## 6. Historical Accuracy Audit (6 Completed Ungraded Games Verified)

### Previously Graded in Repo (5 Games)

| Slate | Game | Model Pick | Actual Final | Winner? | Repo Grade | Notes |
| --- | --- | --- | --- | :---: | ---: | --- |
| W11 | `MIN @ SF` (Mexico) | `SF 35–10` | `SF 35–10` | **W** | `91/100` | Demo excluded from standings (`3bfb5aa`) |
| W11 | `CIN @ WAS` (MNF) | `CIN 31–24` | `WAS 22–20` | L | `25/100` | Missed WAS upset & Blackout promo |
| W12 | `CHI @ DET` (TG) | `DET 30–27` | `CHI 39–35` | L | `43/100` | Re-scored from 40→43 (Hochuli 13 flags) |
| W12 | `PHI @ DAL` (TG) | `DAL 31–20` | `PHI 39–38` | L | `37/100` | Stale QB (McKee vs Joe Milton III) |
| W12 | `KC @ BUF` (TG) | `BUF 27–24` | `BUF 13–10` | **W** | `72/100` | Nailed exact 3-pt margin + Reverse 13s |

**Graded subset:** **2 / 5 winners (40.0%)**, average grade **53.6 / 100** (44.3/100 excluding W11 Mexico demo).

### Completed But UNGRADED Games (Web-Verified Dec 18, 2026)

| Slate | Game | Date | Actual Final | Pre-Kickoff Picks (Model: Pick) | Model Hits | Consensus Hit? |
| --- | --- | --- | --- | --- | :---: | :---: |
| Black Friday | `DEN @ PIT` | Nov 27 | **PIT 27, DEN 5** | G3F: `DEN 19–13` · G2.5F: `DEN 20–17` · Claude 5.5: `DEN 19–13` | `0/3` | **L** (huge miss; though Claude/G2.5F surprise calls leaned PIT!) |
| W12 Marquee | `SEA @ SF` | Nov 29 | **SF 20, SEA 17** | G3F: `SF 20–16` · G2.5F: `SF 24–17` · Claude 5.5: `SF 20–16` | `3/3` | **W** (G3F & Claude 1 pt off total!) |
| W12 SNF | `LV @ CLE` | Nov 29 | **LV 16, CLE 13** | G3F: `CLE 20–13` · G2.5F: `CLE 20–10` · Claude 5.5: `CLE 20–10` | `0/3` | **L** |
| W12 MNF | `CAR @ TB` | Nov 30 | **CAR 38, TB 20** | G3F: `CAR 27–24` · G2.5F: `CAR 27–24`\* · Claude 5.5: `CAR 27–24` | `3/3` | **W** (\*G2.5F echoed 4 placeholders) |
| W14 MNF | `PIT @ JAX` | Dec 14 | **JAX 27, PIT 9** | G3.1 Pro: `JAX 20–16` | `1/1` | **W** |
| W15 TNF | `SF @ LAC` | Dec 17 | **SF 31, LAC 21** | G3.1 Pro: `SF 31–17` | `1/1` | **W** (nailed exact SF 31 pts!) |

- **Ungraded subset (6 games):** Individual model winner hits = **8 / 14 (57.1%)**; game-consensus winner hits = **4 / 6 (66.7%)**.
- **Full 11-game historical record:** Game-consensus winners = **6 / 11 (54.5%)**.
- **Key calibration insight:** Black Friday (`DEN @ PIT`) had **22-point blowout reversal** where both `claude-sonnet-5-5` and `gemini-2-5-flash` wrote *surprise calls* leaning Pittsburgh — proving the engine's coaching/weather intuition sometimes sees the upset risk that its conservative spread-anchored main score ignores.

---

## 7. Actionable Upgrade Recommendations

### For `@engine-architect` (Wave 1 & 2)
1. **Hard-reject prompt placeholders & inconsistent winners:** Enforce `PLACEHOLDER_PATTERNS` + score/winner consistency + retry loop (addresses `CAR @ TB` `gemini-2.5-flash` defect).
2. **Upgrade model diversity & eliminate silently rerouted IDs:** Scrub legacy `gemini-2.5-*`, `gemini-4-argon`, and retired TTS previews from defaults/prompts/docs. Target the **4-model frontier Arena lineup** including Day-1 GA **`gemini:gemini-helium`** (label `"Gemini Helium"`), **`gemini:gemini-4-neon`**, **`gemini:gemini-4-carbon`**, and **`claude-cli:opus`** (no `--bare`), with `vertex:<model>` fallback support and independent probability/score estimates (no `"~9%"` anchoring).
3. **Register/validate every slate file (or fail on untracked slates):** Prevent `orgChart.tiers` length=5 mismatches (`2026-week14-mnf-week15-tnf.json`) from escaping `arena_cli.py validate`.
4. **Prevent stale QB / TBA ref slates:** Warn or fail if `headRef` contains `"TBA"` within 24 hours of kickoff or if `kickoffUtc` is in the past; record missed games cleanly (`missedGames` for `SF @ LAC`).
5. **Backfill grading (optional follow-up):** Grade the 6 completed ungraded games above so the Arena standings stop showing 40% (2/5) instead of the true 6/11 (54.5%) record.

### For `@studio-producer` (Wave 1 & 2)
1. **Replace `python-broadcast-synth-118bpm` with `lyria-4`:** Biggest single audio upgrade (+4–5 pts across every video in the catalog).
2. **Add real motion video (`gemini-omni-1.2-flash`, with `"store": true` for URI delivery) + `gemini-nano-banana-3`:** Break out of static comic Ken Burns; never reuse identical referee art across multi-game slates.
3. **Design HUD consensus strip for 4-model Day-1 Gemini Helium Debut:** Support `4/4 CONSENSUS` / `3–1 SPLIT` across Helium, Neon, Carbon & Claude on Pick cards instead of dense ALL-CAPS prose pills.
4. **Fix Studio v3 HUD bugs immediately:**
   - **Winner-first score formatting** at `render_studio_short.py:871, 1236` (`JAX 20 – PIT 16`, never `JAX 16 – 20`).
   - **Eliminate mid-word truncation** (replace raw `[:52]`, `[:115]`, and `sc_title[:42]` slices with word-boundary trimming and shorter copy limits).
   - **Replace giant 6-line ALL-CAPS summary pills** with sleek Consensus Strip + compact score pills.
   - **Clean top-right badges & YouTube titles:** Never print `~16% — SCOUT ESTIMATE CRAZY SURPRISE CALL` or `(~16% — scout estimate)` in HUD pills or titles.
5. **Fix TTS hygiene & pronunciation:**
   - **Single voice model per Short** (never mix `flash-lite-tts` with `flash-tts` like Black Friday).
   - **Expand decimals & abbreviations in `tts_pronunciation.py`:** Convert `47.0` → `47`, `38.0` → `38`, strip `slash`, expand `DEN`/`PIT`/`LAC`, and re-test `Bercovici` (`Bur-kuh-vee-see`?) by ear.
6. **Restore Thanksgiving-style hooks, debate CTAs & lead time:**
   - Ban TV-guide openers (*"Sunday afternoon on Fox..."*); lead with tension/stakes in seconds 0–3.
   - End with a **comment-driving question** (fixes 0-comment rate) and publish **12–48 hours before kickoff** (avoid Black Friday's 39-minute window).
   - Target **72–90s** for single-game cuts (keep under `20.0 MB` strict default) and **95–155s** for `quick-picks`.
