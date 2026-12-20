# NFL Game Scout — Prediction Engine Roadmap (v3 → v8) & v3.0.0 Specification

**Status:** Canonical Architecture Specification (Author: `architect`)  
**Target Release:** Engine `v3.0.0` (first milestone in a Chrome-V8-style release train targeting best-in-class calibration and ATS performance by `v8.0.0`)  
**Forensic Anchor:** [ENGINE_V3_OUTLIER_FORENSICS.md](file:///Users/scottybe/workspace/nfl-game-scout/docs/reports/ENGINE_V3_OUTLIER_FORENSICS.md) (`outlier-analyst`, Week 15 `N=10` graded / `N=15` slate + 4 prior standings-eligible games)  
**Primary Implementation Targets:** `scripts/arena_cli.py`, `scripts/backtest_engine.py`, `tests/test_engine_v3.py`

> **Statistical Honesty Rule:** Week 15's 4-model sample is **N = 10 graded games (40 correlated picks)**. All `v3.0.0` benchmark targets are directional engineering gates on a stratified replay (`chalk` vs. `chaos`). Promotion to true statistical superiority requires multi-week out-of-sample walk-forward validation (`N >= 64` games in `v5.0.0+`).

---

## 1. Forensic Problem Statement (Why v2 Must Evolve)

`outlier-analyst` audited all 60 Week 15 v2 predictions and 14 standings-eligible completed games. Six verified failure modes drive Engine `v3.0.0`:

| ID | Failure Mode | Verified Week 15 Evidence (`N=10` graded / `N=15` slate) | Architectural Remedy in v3 |
| :--- | :--- | :--- | :--- |
| **C1** | **Consensus Herding / Market Anchoring** | `r(margin, Vegas)` = **0.9101** (Opus), **0.9393** (Helium), **0.9450** (Neon), **0.9529** (Carbon). `r(total, Vegas)` = **0.8805–0.9346**. Avg pairwise agreement: **95.0% SU**, **95.0% O/U**, **71.7% ATS** (`all-15`: 96.6% SU / 96.6% O/U / 77.8% ATS). Gemini trio agreed **15/15 on SU**; Neon = Carbon **15/15 on ATS**; Helium vs. Neon avg `\|Δm\|=0.50`, `\|Δt\|=0.50`. | **Market-Blind Stage 1 Prior** stripping all odds, movement, split, and embedded line tokens before forming a football projection. |
| **C2** | **Sub-Threshold Fades & Chalk Inflation** | **Gemini Helium went 0–10 ATS** (exact binomial `P(X=0)=0.000977`, 2-sided `p=0.001953`): 0–5 unanimous, 0–2 vs. Neon/Carbon on sub-threshold dogs (`CHI +3` @ −2.0 edge; `MIA +13.5` @ −0.5 edge), and 0–3 vs. Opus on thin chalk (`CIN -3.5`, `IND -1.5`, `HOU -3`). **Carbon inflated favorites by +2.75 pts** on average. | **Selective Edge Gate** (`edgeGatePts=2.0` spread, `totalGatePts=2.5` total): diverge from market **only** when unanchored prior clears threshold **and** turnover/injury asymmetry supports it. |
| **C3** | **Unbounded Reasoning Burn** | Across all 30 Gemini/Vertex graded calls (all `thinkingLevel: "high"`), `thoughtTokens` correlated **r = −0.033 (ρ = −0.168)** with score and **+0.082** with margin error. Low half (`2,711–3,961` th) scored **38.27** (`10.87` mErr) vs. high half (`4,010–12,391` th) **33.80** (`12.67` mErr). Carbon burned **9,760.9 avg th / 209.27s avg lat** (peak **12,391 th** on worst call: `CIN@CAR`, **12/100**, mErr 33). Opus ran **19.84s** avg, **$4.03/10** ($6.42/15), **41.1** avg score, **10.6** mErr. | **Per-Model Thinking & Effort Control** (`provider:model@level`) with role-calibrated defaults (`@medium` on Carbon/Neon/Helium, `@high` on `claude-cli:opus`). |
| **C4** | **Thermometer-Only Under Bias** | Carbon picked **9/10 Unders** (`2s p=0.0215`; `12/15` slate `p=0.0352`); others **8/10** (`11/15`). Mean totals actually beat Vegas (`41.1–41.9` vs. actual `41.90`, Vegas `44.70`), yet **all 3 cold, calm/light-wind games went Over** (`SEA@PHI` 40°F/3–7 mph, `CHI@BUF` 28°F, `ATL@WAS` 45°F/9 mph). | **Wind-vs-Temperature Separation** + explicit anti-herding total balance rule (never fade Totals to Under on cold air alone without sustained wind ≥12–15 mph or wet footing). |
| **C5** | **Fragile ≤6.5-pt Favorite Blind Spot** | Week 15 ≤6.5-pt favorites went **2–5–1 SU / 2–6 ATS**. **4 of 4** teams with ≥3 turnovers in ≤6.5-pt games lost outright (`TB` 5, `WAS` 3, `HOU` 3, `CLE` 3). Gemini trio went **0–18 ATS** on the 6 chaos games (`20.67–23.83` avg); Opus went **3–3 ATS** (`34.50` avg). Only `GB` (−13.5 vs. backup Willis) survived 3 TOs. | **Turnover-Worthy-Play Cap** on ≤6.5-pt favorites + ensemble **`consensusTrapFlag`** capping crowded vulnerable favorites at `LEAN` (never `LOCK`). |
| **C6** | **Recycled Kicker & Rule-Book Motifs** | `55+ yd FG` scripted in **7–8/10 games per model** (**0/10 hit** in W15). Carbon cited `Rule 11-4-2` / `10-2-4` / fair-catch free kick in **3/10 graded (6/15 slate; 0/10 hit)**. `NO@TB` had 4/4 models call a 57–62 yd McLaughlin FG while TB threw 5 TOs and gave up a 22-pt Q3 (`10.5` avg score). | **Non-Kicker Freak-Play Taxonomy**: ban recycled Rule 11-4-2 / 10-2-4 / free-kick spam; cap 55+ yd FGs; prioritize backup QB exits, strip-sacks, defensive TDs, Q3 TO avalanches, 4th-down/2-pt aggression. |

**Market Baseline Reference (Week 15 Graded `N=10`):** Vegas Fav **4–5–1 SU / 3–7 ATS** (5O/5U), **mErr 9.15**, **tErr 8.70** (Chalk SU `n=4`: Vegas mErr **4.75** vs. models `6.50–7.75`; Chaos SU `n=6`: Vegas mErr **12.08** vs. models `12.50–15.83`). All 14 standings-eligible games: **6–7–1 SU / 5–9 ATS**, mErr **7.96**, tErr **12.46**.

---

## 2. Chrome-V8-Style Release Roadmap (`v3` → `v8`)

Like Chrome V8's Ignition → Sparkplug → Maglev → Turbofan pipeline, each NFL Game Scout Engine release ships a single isolated capability, preserves backwards compatibility with historical receipts, and **cannot advance** until it clears objective benchmark gates on both **chalk** and **chaos** splits.

```mermaid
flowchart LR
    V2["v2 (Baseline)<br/>Single-Pass<br/>r(m,Vegas)=0.91–0.95"] --> V3["v3.0 Ignition<br/>Market-Blind 2-Stage<br/>+ Selective Edge Gate"]
    V3 --> V4["v4.0 Sparkplug<br/>Quant EPA / TWP<br/>Feature Pipeline"]
    V4 --> V5["v5.0 Maglev<br/>Walk-Forward Backtest<br/>& Brier Calibration"]
    V5 --> V6["v6.0 Turbofan<br/>T-90m Inactive &<br/>Live Delta Refresh"]
    V6 --> V7["v7.0 Crossfire<br/>Cross-Provider<br/>Adversarial Debate"]
    V7 --> V8["v8.0 Apex<br/>Meta-Stacking<br/>Best-in-Class Ensemble"]
```

### Release Milestone & Objective Gate Matrix

| Release | Codename | Core Engineering Deliverable | Primary Benchmark Gates (Exit Criteria) | Min Sample |
| :--- | :--- | :--- | :--- | :--- |
| **`v3.0.0`** | *Ignition* | Two-stage market-blind → market-aware pipeline (`--engine v3`), selective edge gate (`--edge-gate` / `--total-gate`), `provider:model@level` thinking/effort control, anti-bias rules (`C4–C6`), consensus v3 (`consensusTrapFlag`, `disagreementIndex`), `scripts/backtest_engine.py` leak-free replay harness. | • **Zero leakage:** `google_search=False`, `--tools ""`, 0 leaked odds/spread/total tokens in Stage 1 snapshot<br/>• **De-anchoring:** `r(margin, Vegas) < 0.90`, `4-0 SU` unanimity `< 90%`, avg pairwise SU `< 95.0%`<br/>• **Under-bias fix:** per-model Under share inside `30%–70%` (eliminating `p<0.05` herding)<br/>• **Freak-play hygiene:** `0` recycled Rule `11-4-2`/`10-2-4`/free-kick calls; `55+ yd FG` scripts `≤ 25%`<br/>• **Efficiency:** Carbon avg latency `< 110s` (down from `209.3s`) & avg `thoughtTokens < 5,000`<br/>• **Performance:** Beat v2 ensemble avg 100-pt score and chaos-week ATS without losing `> 5 pts` on chalk games; 100% backwards compat with all v2 slates & tests | Stratified W15 replay (`N=10` directional) |
| **`v4.0.0`** | *Sparkplug* | Automated quantitative feature ingestion (`scripts/features_pipeline.py`): offensive/defensive EPA/play, CPOE, turnover-worthy play (`TWP`) rate, sack/pressure rate vs. OL pass-block win rate, explosive play differential, red-zone TD%, pace (sec/play), net rest & travel miles, and explicit numeric wind/precip/dome flags (eliminating prose-only guesswork). | • **Determinism:** 100% timestamped pre-kickoff feature snapshots hashed (`featureSha256`)<br/>• **Coverage:** `≥ 95%` non-null feature fill across active NFL starters/teams<br/>• **Signal lift:** Chaos-slice `mErr` reduced `≥ 1.0 pt` vs. `v3.0`; `turnoverRisk` ROC-AUC `≥ 0.65` on predicting `≥ 2`-TO team games<br/>• **Vegas parity:** Overall `mErr` within `≤ 0.50 pts` of closing line | `N ≥ 32` games (≥2 full weeks) |
| **`v5.0.0`** | *Maglev* | Walk-forward out-of-sample backtest engine (strict chronological train/eval splits across multiple slates/seasons), isotonic/Platt probability calibration for `winProbHome`, proper scoring rule dashboard (**Brier Score**, **Log Loss**, **Reliability Curves**), and empirical edge-gate threshold optimizer (`edgeGatePts`, `totalGatePts`). | • **Calibration:** Brier Score `≤ 0.215` (and beats naive market-implied Brier on `≥ 1` slice or within `0.005` overall)<br/>• **ECE (Expected Calibration Error):** `≤ 0.04` across 10 probability bins<br/>• **No overfitting:** Walk-forward out-of-sample ATS delta within `±2%` of in-sample tuned gate<br/>• **CI Guard:** Automated leak detector verifying `featureCutoffUtc < kickoffUtc` for every row | `N ≥ 64` games (≥4 weeks / multi-season) |
| **`v6.0.0`** | *Turbofan* | Event-driven **T-90m official inactive & weather delta refresh** + **live in-game Win Probability / Q3 turnover-avalanche** re-scoring mode (`arena_cli.py run --mode t90` / `--mode live`), diffing only changed injuries, QB scratches, wind gusts, and live EPA/drive states while preserving immutable pre-kickoff lock receipts separately (`excludeFromStandings: true` for live updates). | • **Latency SLA:** T-90m delta refresh completes full 14-game Sunday slate in `< 90s`<br/>• **Receipt safety:** Zero mutation of locked pre-kickoff predictions (strict append-only revision log)<br/>• **Accuracy lift:** T-90m refresh improves `mErr` by `≥ 0.40 pts` on games with late starter scratches or `≥ 5 mph` wind shifts<br/>• **Live Brier:** Q2/halftime win probability Brier `≤ 0.145` | `N ≥ 40` games w/ verified T-90m logs |
| **`v7.0.0`** | *Crossfire* | Structured **Cross-Provider Adversarial Debate**: when `disagreementIndex >= 0.35` or `consensusTrapFlag == true`, pair highest-divergence models from **distinct providers** (e.g., Anthropic vs. Vertex/Gemini; or OpenAI vs. Anthropic) for one bounded **Steelman + Falsification Rebuttal** round (`--debate-rounds 1`). Prevents single-family echo chambers (remember Gemini trio agreed `15/15` SU!). | • **Diversity:** Average cross-provider spread disagreement remains `≥ 25%` (rebuttal does **not** collapse back to consensus)<br/>• **Upset detection:** Chaos-game ATS improves `≥ +8%` vs. `v6` and `consensusTrapFlag` games beat baseline favorite ATS fade rate<br/>• **Cost cap:** Debate triggers on `≤ 40%` of slate (high-disagreement / trap games only); cost delta `≤ +35%` per slate | `N ≥ 64` games |
| **`v8.0.0`** | *Apex* | **Meta-Stacking Ensemble**: regularized logistic/ridge/gradient meta-learner combining calibrated `v7` cross-provider priors, `v4` quant EPA/TWP features, closing-line movement features, and dynamic **per-model reliability weights** (decay-weighted Brier & ATS skill by spread band, weather tier, and divisional status — zero static equal-weight averaging). | • **Best-in-Class ATS:** **≥ 54.5% ATS** on selective gated plays (`≥ 52.4%` breakeven at `-110` juice cleared cleanly, `p < 0.05` vs. 50% on `N ≥ 160` gated plays)<br/>• **Market Parity/Edge:** Beats closing Vegas `mErr` **or** ties within `0.15 pts` overall while beating `v2` & Vegas on **both** chaos weeks (ATS `≥ 53%`) and chalk weeks (SU `≥ 70%`, mErr `≤ 5.5`)<br/>• **Calibration:** Brier Score **`≤ 0.200`**, ECE **`≤ 0.03`**, Log Loss beats uncalibrated single models across every provider | `N ≥ 200` out-of-sample games (full season+) |

### Non-Negotiable Regression Guards Across Every Release (`v3`–`v8`)
1. **No Chalk-for-Chaos Swaps:** A release that gains `+10%` on chaos upsets by blindly fading favorites and dropping `> 5%` SU / `> 0.75` mErr on chalk games fails the gate.
2. **Immutable Historical Receipts:** `docs/data/2026-*.json` locked pre-kickoff receipts are **never** mutated by new engine versions. Benchmarks live under `docs/data/benchmarks/`.
3. **Standalone Reproducibility:** Every run records `promptSha256`, `engineVersion`, `requestedModel`, `exactModelId`, `thinkingLevel` or `effort`, `latencySec`, and `usage`.
4. **Honest Reporting:** Every release report must print **both** raw `N` and pairwise agreement/correlation so correlated multi-model rows are never passed off as independent samples.

---

## 3. Prediction Engine v3.0.0 Exact Specification

This section is the binding implementation contract for `scripts/arena_cli.py`, `scripts/backtest_engine.py`, and `tests/test_engine_v3.py`.

### 3.1 CLI Contract (`scripts/arena_cli.py`)

All new flags are **strictly optional** and default to backwards-compatible v2 behavior:

| Flag | Values / Type | Default | Description |
| :--- | :--- | :--- | :--- |
| `--engine` | `{v2, v3}` | `v2` | Selects legacy single-pass v2 prompt or two-stage market-blind → market-aware v3 pipeline. |
| `--edge-gate` | `float >= 0.0` | `2.0` | Spread selective edge gate (`edgeGatePts`). Stage 2 opens spread divergence only if `\|fairSpread - marketSpreadHome\| >= edgeGatePts`. |
| `--total-gate` | `float >= 0.0` | `2.5` | Total selective edge gate (`totalGatePts`). Stage 2 opens total divergence only if `\|fairTotal - marketTotal\| >= totalGatePts`. |
| `--models` | comma-sep specs | *(required)* | Accepts both legacy `<provider>:<model>` and new `<provider>:<model>@<level>`. |
| `--thinking-level` | `minimal\|low\|medium\|high\|xhigh` | `None` | Global fallback applied to `gemini`/`vertex` specs that omit `@level` (existing flag preserved). |
| `--google-search` | bool flag | `False` | Grounding tool for `gemini`/`vertex`. **MUST remain `False` for historical replay/backtesting.** |
| `--dry-run` | bool flag | `False` | Prints resolved specs (including `thinkingLevel`/`effort`, `engine`, `edgeGatePts`, `totalGatePts`, and Stage 1 `promptSha256`) without API calls. |

Validation rules on CLI flags:
- `--edge-gate < 0` or `--total-gate < 0` → `ValueError`.
- `--engine` accepts only `"v2"` or `"v3"`.

---

### 3.2 Per-Model Thinking & Effort Control (`provider:model@level`)

#### Parsing Specification
Define `_parse_model_spec(raw_spec: str)` (keeping legacy 2-tuple compatibility via a new helper `_parse_model_spec_v3(raw_spec: str) -> tuple[str, str, str | None]` or updating callers cleanly — **note:** verify no existing test calls `_parse_model_spec` expecting a 2-tuple!).

Parsing algorithm:
1. Require `":"` in `raw_spec`; split once (`provider, rest = raw_spec.split(":", 1)`).
2. Normalize `provider = provider.strip().lower()`; validate `provider in SUPPORTED_PROVIDERS`.
3. Split level from `rest` via `rsplit("@", 1)` if `"@"` in `rest`:
   - `model_name = base.strip()`
   - `level = raw_level.strip().lower()`
   - If `not level`: raise `ValueError` (e.g. `"vertex:gemini-4-neon@"` is invalid).
   - If `not model_name`: raise `ValueError`.
4. Provider-level validation matrix:

| Provider | Allowed `@level` Values | Transport Mapping | On Unsupported Level |
| :--- | :--- | :--- | :--- |
| `gemini` | `minimal`, `low`, `medium`, `high`, `xhigh` | `generationConfig.thinkingConfig.thinkingLevel` | Raise `ValueError` |
| `vertex` | `minimal`, `low`, `medium`, `high`, `xhigh` | `generationConfig.thinkingConfig.thinkingLevel` | Raise `ValueError` |
| `claude-cli` | `low`, `medium`, `high`, `xhigh`, `max` *(verified via `claude --help`)* | CLI flag `--effort <level>` | Raise `ValueError` (incl. `minimal` — not supported by `claude`) |
| `anthropic` | *(none currently)* | N/A | Raise `ValueError` if `@level` supplied |
| `openai` | *(none currently)* | N/A | Raise `ValueError` if `@level` supplied |

5. **CLI subprocess safety for `claude-cli`:**
   - **Never** pass `--bare` (skips stored auth).
   - Add optional `disable_tools: bool = False` (or always pass `--tools ""` during zero-leakage replay / `backtest_engine.py`, and `--effort <level>` when `effort` is not `None`).
   - Command shape: `[claude_bin, "-p", "--output-format", "json", "--model", model, "--max-turns", "1", *(("--effort", effort) if effort else ()), *(("--tools", "") if disable_tools else ())]`.
6. **Model ID & Provenance Hygiene:**
   - `modelId` MUST continue to be `_slugify_model_id(exact_model)` (never append `@level` to `modelId` so leaderboards and deduplication stay consistent).
   - Record inside `modelMeta`:
     - `requestedSpec`: raw spec string (e.g. `"vertex:gemini-4-carbon@medium"`)
     - `requestedModel`: base model name (e.g. `"gemini-4-carbon"`)
     - `thinkingLevel`: set when `provider in {"gemini", "vertex"}` and a level is active (either `@level` or global `--thinking-level` fallback, with `@level` taking precedence).
     - `effort`: set when `provider == "claude-cli"` and `@level` is active.
     - `engineVersion`: `"3.0.0"` (when `--engine v3`).
     - `stage1Usage`: optional token/latency usage dict from Stage 1 (while `modelMeta.usage` holds total or Stage 2 usage; best practice: `usage` sums Stage 1 + Stage 2 numeric token counts and `stage1Usage` / `stage2Usage` preserve per-stage breakdown!).

#### Evidence-Backed Recommended Role Defaults (from `C3`)

| Model Spec | Role | Rationale from Forensics (`thoughtTokens` / Latency / Score) |
| :--- | :--- | :--- |
| `gemini:gemini-helium@medium` | Fast Stage 1 prior & anti-chalk scout | At `@high`: `3,819` avg th, `23.1s`. `@medium` targets leaner prior formation without overthinking coin-flip fades (`CHI +3`, `MIA +13.5`). |
| `vertex:gemini-4-neon@medium` | Balanced structural analyst | At `@high`: `3,198` avg th, `45.9s`, `37.7` score. Low-half Gemini bucket (`2,711–3,961` th) beat high-half by **+4.47 pts / −1.80 mErr**. |
| `vertex:gemini-4-carbon@medium` | Deep contrarian / risk auditor *(budget-capped)* | At `@high`: burned **9,761 avg th / 209.3s** (max **12,391 th / 410.9s**) for worst score (**35.1**). `@medium` is mandatory to curb runaway overthinking. |
| `claude-cli:opus@high` | Cross-provider anchor & chaos discriminator | `19.84s` avg, **$0.40/game**, best W15 score (**41.1**), best mErr (**10.6**), and **50% spread diversity** vs. Neon/Carbon. |

---

### 3.3 Canonical Market Line Convention (`parse_market_lines(game)`)

To eliminate sign-inversion bugs across every team name format found in `docs/data/2026-*.json` (including `"49ers -3.5"`, `"Bills -2.5 (some books -3)"`, `"Seahawks -11.5"`, `"Jaguars -6.0"`), standardize on **home-relative Vega spread convention**:

- **Negative = HOME favored** (e.g., `PHI` home in `SEA -11.5` → `marketSpreadHome = +11.5`, `marketMarginHome = -11.5`).
- **Positive = AWAY favored** (e.g., `BUF` home in `BUF -3` → `marketSpreadHome = -3.0`, `marketMarginHome = +3.0`).
- **Pick'em:** `marketSpreadHome = 0.0`.

```python
parse_market_lines(game: dict[str, Any]) -> dict[str, Any]
# Returns:
{
    "marketFavAbbr": "SEA" | "PHI" | "PK" | None,
    "marketFavSpreadAbs": 11.5 | None,       # >= 0
    "marketSpreadHome": 11.5 | None,         # Vega line on home team (+ = home dog, - = home fav)
    "marketMarginHome": -11.5 | None,        # Expected (home - away) = -marketSpreadHome
    "marketTotal": 39.5 | None,              # Float total points
}
```

Parsing rules:
1. Build candidate tokens for `away` and `home`: `{abbr, full_name, last_word_mascot}` (handles `"49ers"`, `"Buccaneers"`, `"Commanders"`, `"SEA"`, etc.).
2. Parse `odds.spread` with regex matching team token followed by signed number (taking the primary number before any parenthetical note like `(some books -3)`). Handle `"PK"` / `"PICK"` / `"EVEN"` as `0.0`.
3. Parse `odds.total` with regex extracting the first positive float `r"(\d{2}(?:\.\d+)?)"`.
4. Return `None` fields gracefully (never crash) if a synthetic game lacks parseable `odds`.

---

### 3.4 Two-Stage Market-Blind → Market-Aware Pipeline (`--engine v3`)

```mermaid
flowchart TD
    G["Verified Game JSON"] --> S1B["build_market_blind_snapshot(game)<br/>Strip odds, lineMovement, marketSplit,<br/>contrarianTakeaway + regex-scrub strings"]
    S1B --> S1["Stage 1 LLM Call<br/>(google_search=False on replay)<br/>Unanchored Football Prior"]
    S1 --> S1V["Validate Stage 1 JSON<br/>fairSpread, fairTotal, winProbHome,<br/>turnoverRisk, volatilityTier, rawEdgeFactors"]
    S1V --> EG["Compute Deterministic Edge<br/>vs parse_market_lines(game)<br/>spreadEdgePts & totalEdgePts"]
    EG --> S2P["build_v3_stage2_prompt(...)<br/>Reveal market + Stage 1 prior +<br/>Selective Edge Gate + Anti-Bias Rules"]
    S2P --> S2["Stage 2 LLM Call<br/>Final Locked Pick + Surprise Call"]
    S2 --> S2V["Validate Payload + Inject<br/>engineVersion, stage1Prior, edgeVsMarket,<br/>turnoverRisk, volatilityTier, winProbHome"]
    S2V --> C["compute_game_consensus(game)<br/>Legacy v2 fields + v3 Trap/Disagreement fields"]
```

#### Stage 1: `build_market_blind_snapshot(game)` (Zero-Leakage Contract)

**Strict field exclusions (allowlist construction, never blacklist):**
- **Include only:** `gameId` (from `id`), `label`, `kickoffUtc`, `broadcast`, `away`, `home`, `venue`, `weather`, `injuries`, `referee`, `divisionContext`, `winScripts`, `orgChart`, plus optional `tier`, `playoffStakes`, `efficiencyEdge`.
- **Include filtered `sentiment30d`:** preserve ONLY `{awayScore, homeScore, awayTrajectory, homeTrajectory, awayVibe, homeVibe, awayBeat, homeBeat}` — **STRICTLY DROP** `marketSplit` and `contrarianTakeaway` (and any unknown future odds-related key).
- **STRICTLY OMIT:** `odds`, `lineMovement`, `predictions`, `consensus`, `result`, `studioNarration`, `studioShortUrl`.

**Recursive string scrubbing (`_scrub_market_leakage(text)`):**
Verified real-world leaks found across `docs/data/2026-*.json`:
- `seahawks-at-eagles.winScripts`: `"...drag an 11.5-point favorite into Q4 stress."`
- `jets-at-cardinals.sentiment30d.awayBeat`: `"...whether sharp money pushing NYJ from -3 to -5.5 is justified..."`
- `dolphins-at-packers.referee`: `"...rarely swings large-spread outcomes solo."`
- **Important false-positive guard:** `"Las Vegas"` (`broncos-at-raiders`) MUST remain intact (`(?<!\bLas\s)\bVegas\b`). Referee yardage ranges like `"~133.5-146 yds/gm"` or `"~13.2-13.5 accepted penalties/gm"` MUST remain intact.

Required scrub patterns (replaced with `"[market-redacted]"` or neutral wording):
1. Point-spread phrases: `\b\d+(?:\.\d+)?-point\s+(?:favorite|underdog|spread)\b`
2. Line-move phrases: `\bfrom\s+[+-]?\d+(?:\.\d+)?\s+to\s+[+-]?\d+(?:\.\d+)?\b`, `\b(?:opening|closing)\s+line\b`, `\bline\s+move(?:ment)?\b`
3. Betting-market terms: `\b(?:sharp\s+money|public\s+tickets?|moneyline|over/under|o/u|against\s+the\s+spread|ats|large-spread|sportsbooks?|oddsmakers?|consensus\s+line)\b`
4. Standalone betting `Vegas` (never `Las Vegas`): `(?<!Las\s)\bvegas\b`
5. American moneylines: `(?<![\w/])[+-][1-9]\d{2}(?:\b|$)` *(guarded against dates/elevations/yardage)*
6. Signed half-point spreads: `(?<!\d)[+-]\d{1,2}\.5\b(?!\s*(?:yds?|yards?|mph|ft|%|deg|°|sec|min|accepted|penalt))`

**Stage 1 JSON Schema (Strict Validation Before Stage 2):**

```json
{
  "fairSpread": "<float, home-relative Vegas sign: negative = HOME favored, positive = AWAY favored>",
  "fairTotal": "<float, expected combined points>",
  "winProbHome": "<float between 0.01 and 0.99>",
  "turnoverRisk": {
    "away": "<LOW|MED|HIGH>",
    "home": "<LOW|MED|HIGH>"
  },
  "volatilityTier": "<LOW|MOD|HIGH|CHAOS>",
  "rawEdgeFactors": [
    "Verified football driver 1 (no betting lines)",
    "Verified football driver 2 (no betting lines)"
  ],
  "stage1Rationale": "Optional 1-2 sentence unanchored football thesis"
}
```

Bounds checked by `_validate_stage1_prior(prior)`:
- `fairSpread`: `int | float` (not `bool`), `-35.0 <= fairSpread <= 35.0`
- `fairTotal`: `int | float` (not `bool`), `20.0 <= fairTotal <= 80.0`
- `winProbHome`: `int | float` (not `bool`), `0.01 <= winProbHome <= 0.99`
- `turnoverRisk`: dict with exact keys `{"away", "home"}`, values in `{"LOW", "MED", "HIGH"}`
- `volatilityTier`: in `{"LOW", "MOD", "HIGH", "CHAOS"}`
- `rawEdgeFactors`: non-empty list of non-empty strings (length `>= 2`)

*(Note: retry up to `MAX_VALIDATION_RETRIES` with corrective nudge on malformed JSON or placeholder echo, matching v2 resilience.)*

#### Stage 2: `build_v3_stage2_prompt(slate, game, stage1_prior, edge_gate_pts=2.0, total_gate_pts=2.5)`

Inputs revealed to Stage 2:
1. Full verified matchup snapshot (now **including** `odds`, `lineMovement`, `sentiment30d.marketSplit`, `sentiment30d.contrarianTakeaway`).
2. The model's own locked `stage1Prior` JSON (instructed **not** to abandon its prior merely to match Vegas!).
3. Deterministic computed `edgeVsMarket` block:
   - `marketSpreadHome`, `marketTotal`
   - `signedHomeSpreadEdge = round(marketSpreadHome - fairSpread, 2)` *(positive = model favors HOME relative to Vegas; e.g., Vegas `PHI +11.5`, Stage 1 `PHI +7.0` → `+4.5` home edge!)*
     - **Double-check sign math:** `fairMarginHome = -fairSpread`, `marketMarginHome = -marketSpreadHome`. Therefore `fairMarginHome - marketMarginHome = (-fairSpread) - (-marketSpreadHome) = marketSpreadHome - fairSpread`. ✅
   - `spreadPts = round(abs(signedHomeSpreadEdge), 2)`
   - `spreadGateOpen = (spreadPts >= edge_gate_pts)` (if `marketSpreadHome is not None`, else `False`)
   - `signedTotalEdge = round(fairTotal - marketTotal, 2)` *(positive = Over edge, negative = Under edge)*
   - `totalPts = round(abs(signedTotalEdge), 2)`
   - `totalGateOpen = (totalPts >= total_gate_pts)` (if `marketTotal is not None`, else `False`)
   - `edgeGatePts = float(edge_gate_pts)`, `totalGatePts = float(total_gate_pts)`

**Selective Edge Gate Decision Rule (prevents BOTH blind chalk AND mindless contrarianism):**
- **When `spreadGateOpen` is `False` (`spreadPts < edgeGatePts`):**
  - Do **not** manufacture a contrarian dog fade off a coin-flip edge (`0.5–1.9 pts`, e.g. Helium's `MIA +13.5` @ −0.5). Align `projectedScore` closely with your Stage 1 football view and clearly note in `spreadLean` that market edge is **sub-threshold** (`PASS` / low-conviction lean).
- **When `spreadGateOpen` is `True` (`spreadPts >= edgeGatePts`):**
  - Diverge from market **only** if at least one verified Stage 1 factor — turnover asymmetry (`turnoverRisk`), QB/OL injury gap, or trench/coaching mismatch — confirms the edge. If you are fading a `<= 6.5`-pt favorite with `MED`/`HIGH` `turnoverRisk`, keep the spread side grounded on the live underdog. If you are pushing *further* past Vegas onto a favorite (like Carbon's `+2.75` chalk inflation), you must justify why turnover/variance will **not** flatten the margin.
- **When `totalGateOpen` is `True` (`totalPts >= totalGatePts`):**
  - Verify wind vs. temperature separation (Rule `C4` below) before locking an Under or Over divergence.

**v3 Prediction Payload Extensions (All Optional in Validator for v2 Backwards Compat):**
Every Stage 2 entry keeps ALL existing v2 prediction keys (`modelId`, `modelLabel`, `modelMeta`, `status`, `publishedAtUtc`, `receiptUrl`, `winnerAbbr`, `projectedScore`, `spreadLean`, `totalLean`, `primaryKey`, `refCall`, `sentimentEdge`, `hiddenMismatch`, `surpriseCall`, `bonusSleeper`, `grade`) and adds:

```json
{
  "engineVersion": "3.0.0",
  "stage1Prior": {
    "fairSpread": 7.0,
    "fairTotal": 42.0,
    "winProbHome": 0.28,
    "turnoverRisk": {"away": "LOW", "home": "HIGH"},
    "volatilityTier": "HIGH",
    "rawEdgeFactors": ["..."],
    "stage1Rationale": "..."
  },
  "edgeVsMarket": {
    "marketSpreadHome": 11.5,
    "marketTotal": 39.5,
    "signedHomeSpreadEdge": 4.5,
    "spreadPts": 4.5,
    "signedTotalEdge": 2.5,
    "totalPts": 2.5,
    "spreadGateOpen": true,
    "totalGateOpen": true,
    "edgeGatePts": 2.0,
    "totalGatePts": 2.5
  },
  "turnoverRisk": {"away": "LOW", "home": "HIGH"},
  "volatilityTier": "HIGH",
  "winProbHome": 0.28
}
```

*Note:* Stage 2 may update `winProbHome`, `turnoverRisk`, and `volatilityTier` slightly if the market line revealed an injury note — otherwise default them from `stage1Prior`. `stage1Prior` and `edgeVsMarket` are **server-injected / immutable** (never overwritten by Stage 2 text!).

---

### 3.5 Anti-Bias Calibration Rules (Embedded Verbatim in v3 Prompts)

All three rules belong in Stage 1 AND Stage 2 system instructions (with numeric context only — no market lines in Stage 1!):

1. **Rule A — Turnover-Worthy-Play Cap on Vulnerable Favorites (`C5`):**
   - Stage 1: Evaluate ball-security, interception-prone QBs, backup OL pressure leaks, and defensive takeaway rates explicitly in `turnoverRisk.{away,home}`.
   - Stage 2: Whenever the market favorite is `<= 6.5` points, check the favorite's `turnoverRisk`. Favorites with `MED`/`HIGH` risk lose outright at extreme rates when turnovers cascade (Week 15: `<= 6.5`-pt favs went `2-5-1 SU / 2-6 ATS`; `4/4` teams committing `≥ 3 TOs` lost outright). Do **not** pad extra margin onto a vulnerable favorite.
2. **Rule B — Wind-vs-Temperature Total Separation (`C4`):**
   - Cold temperature alone (`25–45°F`) with **dry footing and calm/light wind (`< 12 mph`)** does **NOT** suppress scoring significantly (trim is only ~1–2 yds of ball flight; Week 15 `SEA@PHI`, `CHI@BUF`, `ATL@WAS` all went **Over**).
   - Apply meaningful Under weather adjustments **only** for **sustained wind `≥ 12–15 mph`**, heavy gusts (`≥ 20 mph`), active precipitation/snow, or degraded turf.
   - Avoid reflex Under-bias: judge pace, red-zone conversion, QB aggressiveness, and explosive-play rate independently before leaning Under.
3. **Rule C — Non-Kicker Freak-Play Taxonomy (`C6`):**
   - **Prohibited motifs:** Do **NOT** recycle `Rule 11-4-2`, `Rule 10-2-4`, or generic `fair-catch free kick` scripts (Week 15: Carbon cited them `6/15` games, **0/10 hit**).
   - **Capped motif:** Avoid defaulting to `55+ yd FG` / record-length kick scripts (Week 15: **30/40 calls** across models, **0/10 hit**). Only allow a long-FG surprise call when verified altitude (`≥ 4,500 ft`) or documented elite leg + specific clock scenario creates a truly abnormal edge.
   - **Preferred high-leverage chaos taxonomy** (must still cite 3+ verified game ingredients):
     1. **Backup QB injury exit / mid-game QB benching**
     2. **Strip-sack / edge rush turnover cascade** (especially targeting injured OT backups)
     3. **Defensive TD / pick-six / scoop-and-score**
     4. **Q3 turnover avalanche / double-score swing**
     5. **4th-down or 2-point walk-off aggression**
     6. **Blocked punt / FG return or muffed special-teams turnover**

---

### 3.6 Edge-Weighted Ensemble Consensus (`compute_game_consensus` v3)

**Strict Backwards Compatibility Rule:**
- Filter `eligible` predictions identically to v2 (`status in {"locked", "graded"}` and `modelMeta.excludeFromStandings is not True` with valid `winnerAbbr` and integer `projectedScore`).
- Detect `v3_preds = [p for p in eligible if str(p.get("engineVersion") or "").startswith("3.") or isinstance(p.get("stage1Prior"), dict)]`.
- If **`not v3_preds`**: return the **exact 6-key v2 dict** (`winnerAbbr`, `agreement`, `isSplit`, `avgScore`, `confidenceTier`, `topSurpriseCall`). Zero churn for existing v2 slates and unit tests (`test_consensus_computation_tiers`, `test_studio_v3.py`).

**When `v3_preds` is non-empty**, compute ALL 6 legacy keys **plus** the following v3 fields:

| Field | Type | Exact Formula / Rule |
| :--- | :--- | :--- |
| `engineVersion` | `str` | `"3.0.0"` |
| `fairSpreadAvg` | `float \| None` | Mean of numeric `stage1Prior.fairSpread` across `v3_preds`, rounded to `2` decimals (`None` if unavailable). |
| `fairTotalAvg` | `float \| None` | Mean of numeric `stage1Prior.fairTotal` across `v3_preds`, rounded to `2` decimals (`None` if unavailable). |
| `winProbHomeAvg` | `float \| None` | Mean of numeric `winProbHome` (falling back to `stage1Prior.winProbHome`), rounded to `4` decimals (`None` if unavailable). |
| `edgeVsMarket` | `dict \| None` | If `parse_market_lines(game)` has spread or total: `{"marketSpreadHome", "marketTotal", "signedHomeSpreadEdge", "spreadPts", "signedTotalEdge", "totalPts"}` computed from `fairSpreadAvg`/`fairTotalAvg` (`round(..., 2)`). `None` if no market lines. |
| `volatilityTier` | `str` | Highest-count tier among `v3_preds` `volatilityTier` values; tie-break toward higher severity (`CHAOS` > `HIGH` > `MOD` > `LOW`). |
| `disagreementIndex` | `float` | Bounded `[0.0, 1.0]`, rounded to `3` decimals:<br/>`su_split = 1.0 - (top_votes / total)`<br/>`margins = [p["projectedScore"]["home"] - p["projectedScore"]["away"] for p in eligible]`<br/>`margin_std = pstdev(margins)` (`0.0` if `total < 2`)<br/>`disagreementIndex = round(min(1.0, 0.5 * su_split + 0.5 * min(1.0, margin_std / 10.0)), 3)` |
| `consensusTrapFlag` | `bool` | `True` iff ALL three hold:<br/>1. Market favorite exists and `0 < marketFavSpreadAbs <= 6.5`<br/>2. `>= 75%` of eligible models pick `marketFavAbbr` SU (e.g. `3/4` or `4/4`)<br/>3. Risk elevated: any `v3_pred` rates favorite `turnoverRisk == "HIGH"`, **OR** at least half of `v3_preds` rate favorite `turnoverRisk in {"MED", "HIGH"}`, **OR** `volatilityTier in {"HIGH", "CHAOS"}` |
| `confidenceTier` | `str` | Same base logic as v2 (`LOCK` if `total >= 2 and top_votes == total and avg_margin >= 3.0`, `LEAN` if `top_votes > total / 2`, else `TOSS-UP`), **EXCEPT**: if `consensusTrapFlag is True`, **cap `LOCK` → `LEAN`**. |

*Note on `avgScore` & `winnerAbbr`:* Keep `avgScore` as unweighted mean of eligible projected scores (or note edge-weighted view in `fairSpreadAvg` / `winProbHomeAvg`) so downstream dashboards/renderers remain 100% consistent with `winnerAbbr` and vote fraction `agreement`.

---

### 3.7 Validator Invariants (`validate_slate_dict` in `scripts/arena_cli.py`)

All new fields are **optional** (v2 slates pass untouched). When present, `validate_slate_dict` MUST enforce:
- On `prediction`:
  - `engineVersion`: non-empty string
  - `winProbHome`: float/int (not bool), `0.0 <= v <= 1.0` (Stage 1 generator enforces `[0.01, 0.99]`; validator allows `[0.0, 1.0]` for tolerance)
  - `volatilityTier`: in `{"LOW", "MOD", "HIGH", "CHAOS"}`
  - `turnoverRisk`: dict with `"away"` and `"home"` in `{"LOW", "MED", "HIGH"}`
  - `stage1Prior`: dict validated for numeric `fairSpread` (`-35..35`), numeric `fairTotal` (`20..80`), `winProbHome` (`0..1`), `turnoverRisk`, `volatilityTier`, and `rawEdgeFactors` (list of non-empty strings)
  - `edgeVsMarket`: dict with numeric non-negative `spreadPts` / `totalPts` (when not `None`) and bool `spreadGateOpen` / `totalGateOpen` (when present)
- On `prediction.modelMeta`:
  - `thinkingLevel` (if present & not `None`): in `VALID_THINKING_LEVELS` (`minimal|low|medium|high|xhigh`)
  - `effort` (if present & not `None`): in `("low", "medium", "high", "xhigh", "max")`
  - `engineVersion` (if present & not `None`): non-empty string
  - `requestedSpec` (if present & not `None`): non-empty string
- On `game.consensus`:
  - `engineVersion` (if present): non-empty string
  - `consensusTrapFlag` (if present): bool
  - `fairSpreadAvg` / `fairTotalAvg` (if present & not `None`): numeric (not bool)
  - `winProbHomeAvg` (if present & not `None`): numeric (not bool), `0.0 <= v <= 1.0`
  - `disagreementIndex` (if present & not `None`): numeric (not bool), `0.0 <= v <= 1.0`
  - `volatilityTier` (if present & not `None`): in `{"LOW", "MOD", "HIGH", "CHAOS"}`

---

### 3.8 Zero-Leakage Replay & Benchmark Contract (`scripts/backtest_engine.py`)

`scripts/backtest_engine.py` evaluates **Engine v3** vs. **Engine v2** (immutable receipts from `docs/data/2026-week15-weekend.json`) vs. **Market Consensus** (`parse_market_lines(game)`):
1. **Strict Zero-Leakage Guarantees:**
   - Never modify `docs/data/2026-*.json`.
   - Force `google_search=False` for Gemini/Vertex calls.
   - Force `--tools ""` (and never `--bare`) for `claude-cli` calls.
   - Strip `game["result"]`, `game["predictions"]`, `game["consensus"]`, `game["studioNarration"]`, and `game["studioShortUrl"]` before passing any game into the runner.
2. **Stratified Evaluation Splits:**
   - `overall` (`N=10` graded games or stratified subset clearly labeled with exact `gameIds`)
   - `chalk` (`Vegas favorite won SU`) and `chaos` (`Vegas favorite lost or tied SU`)
   - Optional secondary ATS split (`favCovered` vs. `dogCovered`)
3. **Exact Metrics Recorded in `docs/data/benchmarks/v3-replay-benchmark.json`:**
   - Per-model & ensemble: `su` (W-L-T), `ats` (W-L-P), `ou` (W-L-P), `underRate`, `avgScore` (exact 100-pt rubric breakdown sums matching `RUBRIC_CAPS`), `mErr`, `tErr`, `rMarginVegas`, `rTotalVegas`, `avgPairwiseSu`, `avgPairwiseSpread`, `avgPairwiseTotal`, `unanimous4SuCount`, `brierScore` (when `winProbHome` available: `(p_home - y_home)**2`, where `y_home = 1.0` win, `0.5` tie, `0.0` loss), `rule1142Count`, `fg55PlusCount`, `avgThoughtTokens`, `avgLatencySec`, `totalCostUsd`.
   - Both **Pass 1** and **Pass 2** runs preserved side-by-side with honest deltas vs. `v2` and `marketConsensus`.
