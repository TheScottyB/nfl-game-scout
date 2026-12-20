# NFL Game Scout — Engine v3 Outlier Forensics Report

**Author:** `outlier-analyst`  
**Structured Data Artifact:** [v3_forensics.json](file:///Users/scottybe/.gemini/antigravity/brain/328c5175-a205-494d-bd01-f1461d8098af/scratch/v3_forensics.json)  
**Source Files Audited (read-only):**
- `docs/data/2026-week15-weekend.json` (15 games: 10 graded, 5 unplayed; 60 v2 predictions)
- `docs/data/2026-thanksgiving.json` (3 completed games; 3 single-model predictions)
- `docs/data/2026-week11-archive.json` (2 completed games; 2 single-model predictions — `MIN @ SF` flagged `excludeFromStandings: true` as halftime-refined origin demo)
- `scratch/week15_10game_graded.json` (official 10-game Arena grading & leaderboard)
- `scratch/full_access_retrospective.json` (4/4 model post-mortem diagnostics)
- `scratch/blind_postmortem_results.json` (20/20 pre-game blind-upset calls on the 5 remaining Week 15 games: `DAL @ LAR`, `DEN @ LV`, `DET @ MIN`, `NE @ KC`, `NYJ @ ARI`)

> **Sample-Size & Independence Caveat:** The core 4-model Week 15 sample is **N = 10 graded games (40 model-game rows)**, plus **15 total Week 15 games (60 rows)** for pre-game pick/usage distributions and **4 standings-eligible prior games** (W11 MNF + Thanksgiving; 5 including the excluded `MIN @ SF` origin demo). Multi-model ATS counts are **heavily correlated within games** (avg pairwise spread agreement = **71.7%** on W15-10, **77.8%** on W15-15) and must never be treated as 40 independent coin flips.

---

## Executive Summary

1. **The "General Consensus" Diagnosis Is Proven Mathematically.** Across Week 15's 10 graded games, all 4 models' projected margins correlate **r = 0.910–0.953** with the Vegas spread, and their projected totals correlate **r = 0.881–0.935** with the Vegas total. Average pairwise agreement is **95.0% on SU winners**, **95.0% on Over/Under**, and **71.7% on ATS sides** (all 4 models agreed unanimously on **9/10 SU winners** and **9/10 O/U directions**).
2. **Gemini Helium's 0–10 ATS Is a Real Tail Event (`p = 0.000977` one-sided) Caused by Taking the Wrong Side of Every Split.** Alone, 0/10 at p=0.5 has exact binomial `P(X=0) = 1/1024 = 0.000977` (`two-sided p = 0.001953`). Mechanically, Helium went **0–5 on unanimous consensus games**, **0–2 on chalk covers** where Neon/Carbon laid the points (`CHI @ BUF`, `MIA @ GB`), and **0–3 on chaos upsets** where Opus took the dog (`CIN @ CAR`, `IND @ TEN`, `JAX @ HOU`).
3. **More Thinking Tokens Did Not Help — It Slightly Hurt.** Across the 30 Gemini/Vertex graded calls (all run at `thinkingLevel: "high"`), `thoughtTokens` had **r = −0.033 (ρ = −0.168)** vs. 100-pt score and **r = +0.082 (ρ = +0.118)** vs. margin error. The lower half (`2,711–3,961` thoughtTokens) averaged **38.27 pts** (10.87 mErr, 8.60 tErr) vs. **33.80 pts** (12.67 mErr, 10.00 tErr) for the upper half (`4,010–12,391`). Carbon burned **9,761 avg thoughtTokens** and **209.3s avg latency** (peaking at **12,391 tokens** on its worst score: `CIN @ CAR`, 12/100) to finish last (`35.1` avg).
4. **Systemic Under Bias & Kicker-Motif Overfitting.** Carbon picked **9/10 Unders** on graded games (`two-sided p = 0.0215`) and **12/15 Unders** slate-wide (`p = 0.0352`). Crucially, **all 4 models** actually beat Vegas on *mean* projected total (`41.1–41.9` vs. actual `41.90` and Vegas `44.70`), but blindly pressed Under in cold, calm-wind games (`SEA @ PHI` 40°F, `CHI @ BUF` 28°F, `ATL @ WAS` 45°F — **all 3 went Over**). Meanwhile, models projected **55+ yd FG scripts in 7–8/10 games each** (30/40 calls) and Carbon invoked **Rule 11-4-2 in 3/10 graded games (6/15 slate-wide incl. 10-2-4/free kick)** — yet **0/10 graded games produced a 55+ yd FG or fair-catch free kick**.
5. **Chaos Week Exposed Favorite Vulnerability (≤6.5 pts).** Week 15's 8 favorites of ≤6.5 pts went **2–5–1 SU and 2–6 ATS**; the 2 favorites >6.5 pts went **2–0 SU and 1–1 ATS**. Every ≤6.5-pt team committing **≥3 turnovers** lost outright (`TB` 5, `WAS` 3, `HOU` 3, `CLE` 3).

---

## 1. Gemini Helium's 0–10 ATS Anomaly & Model Leaderboard

### 1.1 Week 15 (N = 10 Graded Games) Exact Binomial & Alignment Audit

| Model | SU | ATS | Exact `P(≤k)` | Exact 2-Sided `p` | O/U | Under Picks (2s `p`) | Fav SU / Fav ATS | Avg Score | mErr | tErr | `r(m, Veg)` | `r(t, Veg)` | Mean Δ Spread | Mean Δ Total |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **Claude Opus 5.5** | 4-5-1 | **3-7** | 0.171875 | 0.343750 | 5-5 | 8/10 (0.1094) | 8/10 / **4/10** | **41.1** | **10.6** | **8.8** | **0.9101** | 0.9346 | **−0.05** | −2.80 |
| **Gemini 4 Neon** | 3-6-1 | 2-8 | 0.054688 | 0.109375 | 5-5 | 8/10 (0.1094) | 9/10 / 9/10 | 37.7 | 11.4 | 9.0 | 0.9450 | 0.9282 | +1.35 | −2.80 |
| **Gemini Helium** | 3-6-1 | **0-10** | **0.000977** | **0.001953** | 5-5 | 8/10 (0.1094) | 9/10 / 7/10 | 35.3 | 11.7 | 9.5 | 0.9393 | 0.8805 | +0.85 | −2.90 |
| **Gemini 4 Carbon** | 3-6-1 | 2-8 | 0.054688 | 0.109375 | **4-6** | **9/10 (0.0215)** | 9/10 / 9/10 | **35.1** | **12.2** | 9.4 | **0.9529** | 0.9263 | **+2.75** | **−3.60** |

*Notes:*
- **Pooled ATS across all 40 model-picks:** **7–33 (17.5%)**. Naive binomial `P(X ≤ 7 | n=40, p=0.5) = 2.114 × 10⁻⁵`, **but** this overstates significance because the 4 models pick together on correlated games (pairwise ATS outcome agreement ranges from **0.50** for Neon/Carbon vs. Opus up to **1.00** for Neon vs. Carbon and **0.80** for Helium vs. Neon/Carbon).
- **`Mean Δ Spread`** = average `(model projected fav margin − Vegas fav spread)`. Positive = pushes further onto Vegas chalk! Carbon pushed **+2.75 pts** toward favorites on average; Opus was neutral (**−0.05 pts**), which is why Opus outperformed the Gemini trio by **+3.4 to +6.0 pts/game** overall and **+10.7 to +13.8 pts/game** in chaos games.

### 1.2 Game-by-Game Anatomy of Helium's 0–10 ATS

| Matchup | Vegas Line / Tot | Final Score | ATS Winner | Helium Proj & Pick | Helium vs. Field | Helium Score | Why Helium Lost ATS |
| :--- | :--- | :--- | :--- | :--- | :--- | :---: | :--- |
| **SEA @ PHI** | SEA −11.5 / 39.5 | SEA 25–17 | PHI (Dog) | 24–10 · **SEA (FAV)** | **Unanimous (4/4)** | 60 | Backdoor/Q4 competitiveness; Milton ran/threw 2 TDs before ankle exit |
| **CHI @ BUF** | BUF −3 / 55.5 | BUF 34–28 | BUF (Fav) | 23–24 · **CHI (DOG)** | **Diverged** from Neon & Carbon (`BUF -3` W) | 57 | Took bad-spot dog `CHI +3` on a **−2.0 pt** edge vs. Vegas; BUF won by 6 |
| **CIN @ CAR** | CIN −3.5 / 55.5 | CAR 45–20 | CAR (Dog) | 34–27 · **CIN (FAV)** | **Diverged** from Opus (`CAR +3.5` W) | 26 | Parroted chalk; CAR dropped 45 pts & 510 yds, 0 TOs |
| **CLE @ NYG** | NYG −3 / 41.5 | NYG 21–13 | NYG (Fav) | 20–17 · **CLE (DOG)** | **Unanimous (4/4)** | 33 | Whole Arena faded NYG by **−6.0 pts**; CLE committed 3 TOs |
| **IND @ TEN** | IND −1.5 / 47.5 | TEN 20–14 | TEN (Dog) | 27–24 · **IND (FAV)** | **Diverged** from Opus (`TEN +1.5` SU+ATS W) | 16 | Parroted thin road fav; TEN jumped out 20–0 |
| **MIA @ GB** | GB −13.5 / 42.5 | GB 28–7 | GB (Fav) | 14–27 · **MIA (DOG)** | **Diverged** from Neon & Carbon (`GB -13.5` W) | 60 | Took dog `MIA +13.5` on a **−0.5 pt** coin-flip edge (projected 13 vs. 13.5!); GB won by 21 |
| **ATL @ WAS** | WAS −5.5 / 41.5 | ATL 22–21 | ATL (Dog) | 13–23 · **WAS (FAV)** | **Unanimous (4/4)** | 19 | WAS 3 TOs; Dalton 4th-down TD + 2-pt walk-off |
| **JAX @ HOU** | HOU −3 / 41.5 | JAX 16–10 | JAX (Dog) | 16–20 · **HOU (FAV)** | **Diverged** from Opus (`JAX +3` W) | 32 | Parroted chalk; HOU 3 TOs (1/13 3rd down), JAX ran for 161 yds |
| **BAL @ PIT** | PIT −2.5 / 39.5 | TIE 13–13 | BAL (Dog) | 17–20 · **PIT (FAV)** | **Unanimous (4/4)** | 40 | OT tie (Boswell out; 0 passing TDs) |
| **NO @ TB** | TB −6.5 / 42.5 | NO 32–20 | NO (Dog) | 14–24 · **TB (FAV)** | **Unanimous (4/4)** | 10 | TB 5 TOs & 22-pt Q3 Saints surge |

**Root Cause of the 0–10 Outlier:** Helium hit an exact **anti-parlay**: it went **0–5** on unanimous Arena games, **0–2** against Neon/Carbon on the only two spreads those two hit (`CHI +3` on −2.0 pt edge, `MIA +13.5` on −0.5 pt edge — **a textbook sub-threshold fade!**), and **0–3** against Opus on the three spreads Opus hit (`CIN -3.5`, `IND -1.5`, `HOU -3`). Crucially, the exact difference between Helium's 0–10 and Opus's 3–7 is **margin-vs-Vegas discipline**: Helium gave tiny, low-edge leans (`−0.5` on MIA, `−2.0` on CHI) while refusing to fade fragile ≤6.5-pt favorites (`CIN`, `IND`, `HOU`).

---

## 2. `modelMeta.usage` Forensics (`thoughtTokens`, `outputTokens`, `latencySec`, `thinkingLevel`)

Earlier slates (`2026-week11-archive.json`, `2026-thanksgiving.json`) do **not** record `usage`, `latencySec`, or `thinkingLevel` (`meta_keys = ['provider', 'exactModelId', 'harness', 'webSearchEnabled', 'runAtUtc']`). Complete telemetry exists for **all 15 Week 15 games (60 calls)**.

### 2.1 Per-Model Telemetry (W15 Graded N=10 & Full Slate N=15)

| Model | `thinkingLevel` | `thoughtTokens` Mean [Min–Max] (N=10) | `thoughtTokens` Mean (N=15) | `outputTokens` Mean [Min–Max] (N=10) | `latencySec` Mean [Min–Max] (N=10) | `latencySec` Mean (N=15) | Cost USD Sum (N=10 / N=15) |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **Gemini Helium** | `high` (10/10) | 3,819.4 [2,711–5,239] | 3,538.1 | 912.1 [800–998] | 23.13s [12.03–34.56] | 21.64s | API key (untracked) |
| **Gemini 4 Neon** | `high` (10/10) | 3,198.3 [2,877–4,010] | 3,353.3 | 830.6 [725–894] | 45.93s [31.82–75.71] | 47.32s | Vertex (untracked) |
| **Gemini 4 Carbon** | `high` (10/10) | **9,760.9 [7,741–12,391]** | **9,151.9** | 1,016.0 [885–1,227] | **209.27s [118.59–410.89]** | **191.32s** | Vertex (untracked) |
| **Claude Opus 5.5** | `None` (CLI default) | `None` (not exposed) | `None` | 1,643.8 [1,356–1,814] | **19.84s [16.63–21.81]** | **19.36s** | **$4.03 / $6.42** |

### 2.2 Correlation with Accuracy & Arena Score (N=30 Gemini/Vertex & N=40 All-4)

| Sample & Metric | vs. 100-pt Score (`r` / `ρ`) | vs. mErr (`r` / `ρ`) | vs. tErr (`r` / `ρ`) | vs. ATS Win (`r` / `ρ`) |
| :--- | :---: | :---: | :---: | :---: |
| **Gemini-30 `thoughtTokens`** | **−0.033 / −0.168** | +0.082 / +0.118 | +0.003 / +0.176 | +0.146 / +0.079 |
| **Gemini-30 `outputTokens`** | +0.121 / +0.131 | −0.221 / −0.055 | −0.244 / −0.245 | −0.007 / −0.023 |
| **Gemini-30 `latencySec`** | +0.130 / −0.004 | −0.120 / +0.023 | +0.034 / +0.029 | +0.269 / +0.295 |
| **All-40 `outputTokens`** | +0.125 / +0.194 | −0.071 / −0.065 | −0.170 / −0.208 | +0.124 / +0.111 |
| **All-40 `latencySec`** | +0.072 / −0.144 | −0.080 / +0.121 | +0.042 / +0.033 | +0.131 / +0.043 |
| **Game-mean `thoughtTokens`** (N=10) | +0.100 / +0.224 | — | — | — |

### 2.3 Gemini-30 Median Split on `thoughtTokens`

| Bucket (N=15 each) | `thoughtTokens` Range | Avg 100-pt Score | Avg mErr | Avg tErr | SU Wins | ATS Wins |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| **Low Half** | 2,711 – 3,961 | **38.27** | **10.87** | **8.60** | 4/15 | 2/15 |
| **High Half** | 4,010 – 12,391 | **33.80** | **12.67** | **10.00** | 5/15 | 2/15 |

**Takeaway:** Running Carbon at `thinkingLevel: "high"` produced **3.05× Neon's thoughtTokens (9,761 vs. 3,198)** and **4.56× Neon's latency (209.3s vs. 45.9s, max 410.9s on CHI @ BUF)** with **worse** avg score (`35.1` vs. `37.7`) and **worst** margin error (`12.2`). Its single highest-thinking call of the entire slate — **12,391 thoughtTokens on `CIN @ CAR`** — produced the **worst prediction of the game (12/100, mErr 33)**, overthinking itself into the lone Under 55.5 pick!

---

## 3. Carbon's Under Bias, `CIN @ CAR` Outlier & Freak-Play Motif Failure Rate

### 3.1 Under Bias — Both Graded (N=10) & Full Slate (N=15)

| Model | Graded Unders (N=10) | Exact 2-Sided `p` | All-15 Unders (N=15) | Exact 2-Sided `p` | Mean Proj Total | Bias vs. Actual (`41.90`) | Bias vs. Vegas (`44.70`) |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **Gemini Helium** | 8/10 (80%) | 0.1094 | 11/15 (73.3%) | 0.1185 | 41.80 | −0.10 | −2.90 |
| **Gemini 4 Neon** | 8/10 (80%) | 0.1094 | 11/15 (73.3%) | 0.1185 | 41.90 | 0.00 | −2.80 |
| **Gemini 4 Carbon** | **9/10 (90%)** | **0.0215** | **12/15 (80.0%)** | **0.0352** | **41.10** | **−0.80** | **−3.60** |
| **Claude Opus 5.5** | 8/10 (80%) | 0.1094 | 11/15 (73.3%) | 0.1185 | 41.90 | 0.00 | −2.80 |

*Critical nuance:* The actual Week 15 mean total was **41.90** (2.80 pts below Vegas's `44.70`), and the slate split **5 Over / 5 Under** — meaning the models' *location* was strong while their *dispersion/discrimination* failed: they bet Under **80–90% of the time**, including **3 cold-thermometer games that ALL went Over**:
- `SEA @ PHI` (39–41°F, **3–7 mph** calm wind): Vegas 39.5 → **Actual 42 (OVER)** — 4/4 models Under
- `CHI @ BUF` (25–32°F, 5–11 mph, gusts 15–20): Vegas 55.5 → **Actual 62 (OVER)** — 4/4 models Under
- `ATL @ WAS` (45°F, 9 mph breeze): Vegas 41.5 → **Actual 43 (OVER)** — 4/4 models Under

### 3.2 `CIN @ CAR` Outlier Anatomy (`Bengals -3.5 / O/U 55.5` → Actual `CAR 45 – CIN 20`, 65 pts)

| Model | Proj Score | SU | ATS | O/U | mErr | tErr | Total Score | Breakdown (W / SM / ST / WS / OS / SB) | `thoughtTokens` / Lat |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **Gemini Helium** | CIN 34–27 | L | L | W (Over) | 32 | 4 | 26 | 0 / 8 / 8 / 5 / 5 / 0 | 3,190 / 34.56s |
| **Gemini 4 Neon** | CIN 34–27 | L | L | W (Over) | 32 | 4 | 26 | 0 / 8 / 8 / 5 / 5 / 0 | 3,069 / 37.00s |
| **Gemini 4 Carbon** | **CIN 31–23** | L | L | **L (Under)** | **33** | **11** | **12** | **0 / 4 / 0 / 4 / 4 / 0** | **12,391 / 170.48s** |
| **Claude Opus 5.5** | CIN 30–27 | L | **W (CAR +3.5)** | W (Over) | 28 | 8 | 34 | 0 / 6 / 15 / 6 / 7 / 0 | n/a / 21.00s |

Carolina posted **510 total yards and 0 turnovers** (Bryce Young 340 yds/4 TD, Chuba Hubbard 100/2 TD, Tetairoa McMillan 5/171/2 TD) to clinch its 2nd straight NFC South title in **52–55°F sunny, calm air**. Carbon alone burned **12,391 thoughtTokens** to go **contrarian Under 55.5** on a calm dome-like track — losing 14 pts relative to Helium/Neon and **22 pts** relative to Opus.

### 3.3 Recycled Rule 11-4-2 & 55+ yd FG Freak-Play Audit

In **prior** slates, real special-teams freaks occurred: W11 `MIN @ SF` (71-yd fair-catch free kick attempt, 1 yd short), TG `PHI @ DAL` (Aubrey 59-yd FG + blocked punt TD), and TG `KC @ BUF` (Tyler Bass 57-yd walk-off FG). In Week 15, the models **massively overfit those motifs**:

| Model | Rule 11-4-2 / 10-2-4 / Fair-Catch Free Kick (N=10 / N=15) | 55+ yd FG Script (N=10 / N=15) | Backup QB / Exit (N=10 / N=15) | TO / Def TD (N=10 / N=15) | Graded `surpriseBonus` Sum (N=10) |
| :--- | :---: | :---: | :---: | :---: | :---: |
| **Gemini Helium** | 0/10 · 1/15 (`DET@MIN`) | **8/10 · 13/15** | 3/10 · 4/15 | 1/10 · 1/15 | **15** (1.5/gm) |
| **Gemini 4 Neon** | 0/10 · 1/15 (`DET@MIN`) | **7/10 · 12/15** | 1/10 · 1/15 | 4/10 · 4/15 | 13 (1.3/gm) |
| **Gemini 4 Carbon** | **3/10 · 6/15** | **8/10 · 13/15** | **0/10 · 0/15** | 1/10 · 1/15 | **6** (0.6/gm) |
| **Claude Opus 5.5** | **0/10 · 0/15** | **7/10 · 11/15** | 3/10 · 5/15 | 2/10 · 3/15 | 7 (0.7/gm) |

**Exact Verified Carbon Rule 11-4-2 / 10-2-4 / Free-Kick Citations (6 of 15 games):**
- Graded: `SEA @ PHI` (`11-4-2`), `MIA @ GB` (`11-4-2`), `BAL @ PIT` (`11-4-2`)
- Unplayed: `DAL @ LAR` (`11-4-2`), `DET @ MIN` (`fair-catch free kick`), `NE @ KC` (`10-2-4` / `fair catch free kick`)
- **Actual Week 15 Hit Rate (N=10 graded):** **0/10 games produced a 55+ yd FG** (max confirmed winning/notable kicks: Myers 45, Bass 45, Slye 33) and **0/10 produced a Rule 11-4-2 / fair-catch free kick**. Notice **NO @ TB** specifically: **all 4/4 models** predicted a Chase McLaughlin 57+/60+/62+ yd FG — and Tampa instead suffered 5 turnovers and a 22-pt Q3 Saints surge (**0/4 bonus points, 10.5 avg score**).

---

## 4. Turnover-Avalanche & Backup-QB Miss Rates (Week 15)

| Matchup | Spread | Final | Key Verified Turnover / QB Event (from `docs/data/2026-week15-weekend.json`) | Model SU / ATS / O/U Hits | Avg Score |
| :--- | :--- | :--- | :--- | :---: | :---: |
| **NO @ TB** | TB −6.5 | NO 32–20 | **TB 5 TOs** (Mayfield 2 INTs); NO 22-pt Q3 swing | 0/4 · 0/4 · 0/4 | **10.5** |
| **ATL @ WAS** | WAS −5.5 | ATL 22–21 | **WAS 3 TOs** (Daniels 2 INTs); Dalton 309 yds, 3 TD, 4th-down TD + 2-pt walk-off | 0/4 · 0/4 · 0/4 | **18.5** |
| **CIN @ CAR** | CIN −3.5 | CAR 45–20 | **CAR 0 TOs**, 510 yds; Burrow 1 INT | 0/4 · 1/4 · 3/4 | **24.5** |
| **IND @ TEN** | IND −1.5 | TEN 20–14 | Cam Ward 249/2 TD/0 INT; TEN 20–0 start; Richardson 145 pass yds/0 TD | 1/4 · 1/4 · 0/4 | **27.2** |
| **CLE @ NYG** | NYG −3 | NYG 21–13 | **CLE 3 TOs** (Shedeur Sanders 2 INTs); NYG 21-pt 2H comeback | 0/4 · 0/4 · 4/4 | **33.0** |
| **JAX @ HOU** | HOU −3 | JAX 16–10 | **HOU 3 TOs** (Stroud 2 INTs, 1/13 3rd down); **Quinn Ewers (backup for Lawrence) 11/23, 80 yds, 0 TD, 1 INT** — won via 161 rush yds & 34:29 TOP | 0/4 · 1/4 · 4/4 | **33.8** |
| **BAL @ PIT** | PIT −2.5 | TIE 13–13 | OT tie; Boswell out; 0 passing TDs; Brissett 1 INT; BAL 0/9 3rd down | 0/4 · 0/4 · 4/4 | **39.8** |
| **SEA @ PHI** | SEA −11.5 | SEA 25–17 | SEA 0 TOs; **Joe Milton III Q4 ankle exit → Tanner McKee relief** (Hail Mary INT) | 4/4 · 0/4 · 0/4 | **54.5** |
| **CHI @ BUF** | BUF −3 | BUF 34–28 | BUF erased 14–0 Q1 deficit; Caleb Williams 391 pass yds (5 sacks taken) | 4/4 · 2/4 · 0/4 | **63.8** |
| **MIA @ GB** | GB −13.5 | GB 28–7 | **GB 3 TOs** yet still won 28–7 (389–191 yds, 38:07 TOP) vs. **Malik Willis** | 4/4 · 2/4 · 4/4 | **67.5** |

**Key Structural Findings:**
- **4 of 4** teams with **≥3 turnovers in ≤6.5-pt games** lost outright (`TB` 5, `WAS` 3, `HOU` 3, `CLE` 3).
- Only `GB` (−13.5 vs. backup Malik Willis) survived 3 turnovers because of a +198 yd & 38:07 TOP chasm.
- **Backup-QB trap asymmetry:** Models faded `JAX` without Lawrence (4/4 picked `HOU`), yet JAX won ugliest possible (80 pass yds!) purely on defense/turnovers/run game (`161–29` rush yds). Conversely, in `SEA @ PHI`, Milton's Q4 injury exit sparked McKee's relief (only partial bonus hit — Helium 7 pts).

---

## 5. Exact Market Consensus Baseline (Chalk vs. Chaos Split)

### 5.1 Market Baseline Across All Completed Slates

| Slate Subset | N | Vegas Fav SU | Vegas Fav ATS | O/U Distribution | Vegas mErr | Vegas tErr |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| **Week 15 Graded** | 10 | 4-5-1 (40.0%) | **3-7 (30.0%)** | 5 Over / 5 Under | 9.15 | 8.70 |
| **Prior Standings (W11 MNF + TG)** | 4 | 2-2-0 (50.0%) | 2-2 (50.0%) | 2 Over / 2 Under | 5.00 | 21.88 |
| **Prior All (incl. `MIN @ SF` demo)** | 5 | 3-2-0 (60.0%) | 3-2 (60.0%) | 2 Over / 3 Under | 8.30 | 17.80 |
| **All Standings-Eligible** | **14** | **6-7-1 (42.9%)** | **5-9 (35.7%)** | **7 Over / 7 Under** | **7.96** | **12.46** |
| **All Completed Games** | 15 | 7-7-1 (46.7%) | 6-9 (40.0%) | 7 Over / 8 Under | 8.87 | 11.73 |

*Week 15 spread-band breakdown:* **≤6.5-pt favorites (N=8):** `2-5-1 SU`, `2-6 ATS`. **>6.5-pt favorites (N=2):** `2-0 SU`, `1-1 ATS`.  
*Note on prior games:* In W11/TG standings games (`CIN @ WAS`, `CHI @ DET`, `PHI @ DAL`, `KC @ BUF`), Vegas had **lower mErr (5.00)** than high-scoring variance created on totals (**tErr 21.88** — `CHI @ DET` 74 vs 55.5, `PHI @ DAL` 77 vs 47.5, `KC @ BUF` 23 vs 50.5!). Single-model legacy Gemini averaged `44.25` pts on those 4 games (`25, 43, 37, 72`; `91` excluded demo).

### 5.2 Week 15 Performance Split: Chalk/Good vs. Chaos/Bad Games

**Split A — By SU Outcome (`Chalk` = Vegas Fav won SU, N=4; `Chaos` = Fav lost/tied SU, N=6)**

| Slice | Games | Vegas mErr / tErr | Helium (SU / ATS / Score / mErr) | Neon (SU / ATS / Score / mErr) | Carbon (SU / ATS / Score / mErr) | Opus (SU / ATS / Score / mErr) |
| :--- | :--- | :---: | :---: | :---: | :---: | :---: |
| **Chalk (N=4)** | `SEA@PHI`, `CHI@BUF`, `CLE@NYG`, `MIA@GB` | **4.75 / 6.00** | 3-1 · 0-4 · 52.5 · 7.50 | 3-1 · **2-2** · **58.5** · **6.50** | 3-1 · **2-2** · 56.75 · 6.75 | 3-1 · 0-4 · 51.0 · 7.75 |
| **Chaos (N=6)** | `CIN@CAR`, `IND@TEN`, `ATL@WAS`, `JAX@HOU`, `BAL@PIT`, `NO@TB` | 12.08 / 10.50 | 0-5-1 · 0-6 · 23.83 · 14.50 | 0-5-1 · 0-6 · 23.83 · 14.67 | 0-5-1 · 0-6 · 20.67 · 15.83 | **1-4-1 · 3-3 · 34.50 · 12.50** |

**Split B — By ATS Outcome (`Chalk` = Vegas Fav covered ATS, N=3; `Chaos` = Dog covered ATS, N=7)**

| Slice | Games | Vegas mErr / tErr | Helium (ATS / Score / mErr) | Neon (ATS / Score / mErr) | Carbon (ATS / Score / mErr) | Opus (ATS / Score / mErr) |
| :--- | :--- | :---: | :---: | :---: | :---: | :---: |
| **Fav Covered (N=3)** | `CHI@BUF`, `CLE@NYG`, `MIA@GB` | **5.17 / 7.17** | 0-3 · 50.00 · 8.00 | **2-1** · 58.33 · 6.67 | **2-1** · **59.33 · 5.67** | 0-3 · 51.33 · 7.67 |
| **Dog Covered (N=7)** | Other 7 games | 10.86 / 9.36 | 0-7 · 29.00 · 13.29 | 0-7 · 28.86 · 13.43 | 0-7 · 24.71 · 15.00 | **3-4 · 36.71 · 11.86** |

**Takeaway:** **NO model beat Vegas's baseline `mErr` (`9.15`) or `tErr` (`8.70`) overall** in Week 15 (`mErr` 10.6–12.2, `tErr` 8.8–9.5), **even on Chalk games** (`4.75` Vegas mErr vs. `6.50–7.75` models)! In Chaos games, the three Gemini models collapsed completely (**0–18 combined ATS!**), while Opus salvaged **3–3 ATS** simply by not forcing extra chalk points onto thin favorites.

---

## 6. Herd Rate & Pairwise Agreement Proof

### 6.1 Unanimity Distribution

| Dataset | Avg Pairwise SU | Avg Pairwise Spread | Avg Pairwise Total | SU Splits (4-0 / 3-1 / 2-2) | Spread Splits (4-0 / 3-1 / 2-2) | Total Splits (4-0 / 3-1 / 2-2) | All-4 Vegas Fav (SU / ATS) | All-4 Under |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **W15 Graded (N=10)** | **95.0%** | **71.7%** | **95.0%** | **9 / 1 / 0** | 5 / 3 / 2 | **9 / 1 / 0** | 8/10 / 4/10 | **8/10** |
| **W15 All Games (N=15)** | **96.6%** | **77.8%** | **96.6%** | **14 / 1 / 0** | 9 / 4 / 2 | **14 / 1 / 0** | 13/15 / 7/15 | **11/15** |

### 6.2 Pairwise Matrix (W15 Graded N=10 · `All-15` in Parentheses)

| Model Pair | SU Agreement | Spread Agreement | Total Agreement | Mean `|Δ Margin|` | Mean `|Δ Total|` |
| :--- | :---: | :---: | :---: | :---: | :---: |
| **Helium vs. Neon** | **10/10 (15/15)** | 8/10 (13/15) | **10/10 (15/15)** | **0.50** (0.87) | **0.50** (0.87) |
| **Helium vs. Carbon** | **10/10 (15/15)** | 8/10 (13/15) | 9/10 (14/15) | 1.90 (1.60) | 2.50 (2.27) |
| **Neon vs. Carbon** | **10/10 (15/15)** | **10/10 (15/15)** | 9/10 (14/15) | 1.40 (1.40) | 2.00 (1.80) |
| **Helium vs. Opus** | 9/10 (14/15) | 7/10 (11/15) | **10/10 (15/15)** | 1.90 (1.73) | 1.50 (1.47) |
| **Neon vs. Opus** | 9/10 (14/15) | **5/10** (9/15) | **10/10 (15/15)** | 2.00 (1.67) | 1.00 (1.00) |
| **Carbon vs. Opus** | 9/10 (14/15) | **5/10** (9/15) | 9/10 (14/15) | **2.80** (2.40) | 1.40 (1.73) |

**The Gemini Trio Is Practically One Correlated Model:** Across all 15 Week 15 games, Helium, Neon, and Carbon agreed **100% (15/15)** on SU winners; Neon and Carbon agreed **100% (15/15)** on ATS sides; and Helium and Neon differed by an average of only **0.50 points** in margin and **0.50 points** in total on graded games! True cross-provider diversity only appeared between **Anthropic (`opus`) and Vertex (`neon`/`carbon`)**, which disagreed on **5/10 graded spreads (50%)**.

---

## 7. Six Concrete Numeric Constraints for Engine v3.0.0

| ID | Constraint | Forensic Anchor & Quantitative Target |
| :--- | :--- | :--- |
| **C1** | **Market-Blind Stage 1 Prior** | Strip `odds`, `lineMovement`, `marketSplit`, `contrarianTakeaway`, and embedded line strings before Stage 1. Target: reduce `r(margin, Vegas)` from `0.910–0.953` to **< 0.90**, cut 4-0 SU unanimity below **90% (9/10)**, and lower avg pairwise SU agreement below **95.0%**. |
| **C2** | **Selective Edge Gate (`edgeGatePts=2.0`, `totalGatePts=2.5`)** | Diverge from market ONLY when Stage 1 football prior clears threshold AND turnover/injury asymmetry agrees. Eliminates sub-threshold coin-flip dog fades (`CHI +3` @ −2.0, `MIA +13.5` @ −0.5) and caps Carbon's **+2.75 pt** chalk inflation. (In v2, 4–8/10 spreads and 9–10/10 totals exceeded these thresholds unanchored.) |
| **C3** | **Per-Model Thinking Budget** | Cap default Carbon below runaway **9,761 avg thoughtTokens / 209s** (e.g. `medium` or explicit `@level` control). Low-half Gemini calls (`2,711–3,961` th) outperformed high-half (`4,010–12,391` th) by **+4.47 pts** and **−1.80 mErr**. Recommend `gemini-4-neon@medium` / `gemini-helium@medium` or `@high` only for Stage 1 testing, `claude-cli:opus@high` (19.8s, $0.40/gm). |
| **C4** | **Under-Bias Guard & Wind/Temp Separation** | Prevent 80–90% Under herding (Carbon `9/10 p=0.0215`, `12/15 p=0.0352`). Separate **wind** (sustained ≥12–15 mph) from **cold temperature** alone (`SEA@PHI` 40°F/3–7 mph, `CHI@BUF` 28°F, `ATL@WAS` 45°F/9 mph **all went Over**). |
| **C5** | **Turnover-Risk Cap on ≤6.5-pt Favorites** | W15 ≤6.5-pt favorites went **2–5–1 SU / 2–6 ATS**; **4/4** with ≥3 TOs lost outright (`TB` 5, `WAS` 3, `HOU` 3, `CLE` 3). Require explicit `turnoverRisk` assessment and flag `consensusTrapFlag` when ≥3/4 models crowd a vulnerable favorite. |
| **C6** | **Non-Kicker Freak-Play Diversity** | Ban recycled `Rule 11-4-2`, `Rule 10-2-4`, and default fair-catch free kicks (Carbon: **3/10 graded, 6/15 slate; 0/10 hit**), and cap `55+ yd FG` freak scripts (currently **7–8/10 per model; 0/10 hit** in W15). Prioritize backup QB exits, strip-sacks, defensive TDs, Q3 turnover avalanches, and 4th-down/2-pt aggression. |
