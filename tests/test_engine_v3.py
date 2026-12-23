import copy
import json
import math
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parent.parent
DOCS_DATA_DIR = REPO_ROOT / "docs" / "data"
SCRIPTS_DIR = REPO_ROOT / "scripts"
BENCHMARK_PATH = DOCS_DATA_DIR / "benchmarks" / "v3-replay-benchmark.json"

sys.path.insert(0, str(SCRIPTS_DIR))
import arena_cli  # noqa: E402
import backtest_engine  # noqa: E402


def _make_sample_stage1(
    fair_spread: float = -3.0,
    fair_total: float = 45.0,
    win_prob_home: float = 0.60,
    away_to: str = "MED",
    home_to: str = "LOW",
    vol_tier: str = "MOD",
) -> dict:
    return {
        "fairSpread": fair_spread,
        "fairTotal": fair_total,
        "winProbHome": win_prob_home,
        "turnoverRisk": {"away": away_to, "home": home_to},
        "volatilityTier": vol_tier,
        "rawEdgeFactors": [
            "Verified pass-rush pressure advantage off the left edge",
            "Calm wind under 8 mph preserves neutral-tempo passing efficiency",
        ],
        "stage1Rationale": "Home trench continuity drives a modest unanchored edge.",
    }


def _make_sample_stage2(
    away_abbr: str,
    home_abbr: str,
    away_score: int = 21,
    home_score: int = 24,
    win_prob_home: float = 0.59,
    away_to: str = "MED",
    home_to: str = "LOW",
    vol_tier: str = "MOD",
) -> dict:
    winner = home_abbr if home_score > away_score else (away_abbr if away_score > home_score else "TIE")
    return {
        "winnerAbbr": winner,
        "projectedScore": {"away": away_score, "home": home_score},
        "spreadLean": f"{home_abbr} PASS (edge below 2.0 gate)",
        "totalLean": "PASS (edge below 2.5 total gate)",
        "primaryKey": "Edge pressure forces quick checkdowns on third down.",
        "refCall": "Crew holds steady on line-of-scrimmage calls.",
        "sentimentEdge": "Balanced locker-room buzz with no panic signal.",
        "hiddenMismatch": "Veteran OL coach slides protection toward weak-side rusher.",
        "surpriseCall": {
            "title": "Q3 strip-sack swing sets up short-field touchdown",
            "detail": "Injured tackle loses leverage on play-action boot, creating a strip-sack recovery inside the 30.",
            "ingredients": [
                "Backup tackle pass-pro dip",
                "High edge pressure rate",
                "Aggressive Q3 call sheet",
            ],
            "probability": "18%",
        },
        "bonusSleeper": {
            "title": "Backup TE leaks for a red-zone seam TD",
            "detail": "Red-zone heavy personnel pulls linebacker inside on play action.",
            "probability": "22%",
        },
        "winProbHome": win_prob_home,
        "turnoverRisk": {"away": away_to, "home": home_to},
        "volatilityTier": vol_tier,
    }


def _load_w15_game(game_id: str) -> tuple[dict, dict]:
    slate = json.loads((DOCS_DATA_DIR / "2026-week15-weekend.json").read_text(encoding="utf-8"))
    for game in slate["games"]:
        if game["id"] == game_id:
            return slate, copy.deepcopy(game)
    raise AssertionError(f"Game {game_id!r} not found in 2026-week15-weekend.json")


class TestEngineV3(unittest.TestCase):
    # ------------------------------------------------------------------
    # 1. Market-blind snapshot & embedded string scrubbing
    # ------------------------------------------------------------------
    def test_market_blind_snapshot_strips_forbidden_keys(self):
        _slate, game = _load_w15_game("seahawks-at-eagles")
        game["studioNarration"] = "Postgame recap narration"
        game["studioShortUrl"] = "https://example.com/short"
        snap = arena_cli.build_market_blind_snapshot(game)

        for forbidden in (
            "odds",
            "lineMovement",
            "predictions",
            "consensus",
            "result",
            "studioNarration",
            "studioShortUrl",
        ):
            self.assertNotIn(forbidden, snap, f"Forbidden key leaked into Stage 1 snapshot: {forbidden}")

        sent = snap.get("sentiment30d") or {}
        self.assertNotIn("marketSplit", sent)
        self.assertNotIn("contrarianTakeaway", sent)
        # Ensure allowed football fields remain present
        for allowed in ("away", "home", "venue", "weather", "injuries", "referee", "winScripts", "orgChart"):
            self.assertIn(allowed, snap)

    def test_market_blind_snapshot_scrubs_known_embedded_leaks_and_preserves_stats(self):
        synthetic_game = {
            "id": "synthetic-test",
            "label": "SYN",
            "kickoffUtc": "2026-12-20T18:00:00Z",
            "broadcast": "CBS",
            "away": {"abbr": "AWY", "name": "Away Team"},
            "home": {"abbr": "HOM", "name": "Home Team"},
            "venue": {"stadium": "Allegiant Stadium", "city": "Las Vegas, NV"},
            "odds": {"spread": "HOM -5.5", "total": "41.5"},
            "weather": {
                "physicsNote": "Bermuda turf keeps the 55.5-point offense shootout live and calm wind <8 mph."
            },
            "injuries": {"note": "Nothing about betting."},
            "referee": {
                "flagsPerGame": "~13.2-13.5 accepted penalties/gm (2026 pace)",
                "yardsPerGame": "~105-115 yds/gm",
                "tendencies": [
                    "Generates field-position avalanches in 39.5-total games.",
                    "Elevates variance on 5.5-point road favorites.",
                ],
                "tonightImpact": "Fuels the slate-high 55.5 shootout environment.",
            },
            "divisionContext": None,
            "winScripts": {
                "away": {
                    "why": ["Classic underdog magic where an underdog can drag a 37.5-total game into mud."],
                    "how": ["Keep the game ugly into Q4 in a 41.5-total grinder."],
                },
                "home": {
                    "why": ["Allowing 42.5 PPG over the last two weeks; let kicker steal 3-pointers."],
                    "how": ["Stretch the margin past 10.5 late and stay inside the 13-point number."],
                },
            },
            "sentiment30d": {
                "awayScore": 1.0,
                "homeScore": 2.0,
                "awayTrajectory": "Steady gritty underdog momentum.",
                "awayBeat": "72% public spread tickets on AWY after sharp money moved from -3 to -5.5.",
                "marketSplit": "80% tickets on HOM",
                "contrarianTakeaway": "Fade the public",
            },
            "orgChart": {
                "tiers": [{"level": 1}, {"level": 2}, {"level": 3}, {"level": 4}],
                "crossStaffTells": ["High-volume 51.5-total chess between OCs."],
            },
            "lineMovement": "HOM -3 to -5.5",
            "predictions": [{"modelId": "prior"}],
            "consensus": {"winnerAbbr": "HOM"},
            "result": {"winnerAbbr": "AWY"},
        }
        snap = arena_cli.build_market_blind_snapshot(synthetic_game)
        dump = json.dumps(snap)

        # Preserved legitimate non-line tokens
        self.assertIn("Las Vegas, NV", dump)
        self.assertIn("105-115 yds/gm", dump)
        self.assertIn("13.2-13.5 accepted penalties/gm", dump)
        self.assertIn("42.5 PPG", dump)
        self.assertIn("3-pointers", dump)

        # Known embedded line phrases must ALL be redacted
        must_redact = [
            "55.5-point offense shootout",
            "slate-high 55.5 shootout",
            "39.5-total",
            "41.5-total",
            "37.5-total",
            "51.5-total",
            "5.5-point road favorites",
            "public spread tickets",
            "underdog",
            "from -3 to -5.5",
            "sharp money",
            "margin past 10.5",
            "13-point number",
        ]
        for phrase in must_redact:
            self.assertNotIn(phrase.lower(), dump.lower(), f"Embedded market leak survived scrub: {phrase!r}")

    def test_market_blind_snapshot_clean_across_all_2026_slates(self):
        total_pattern = re.compile(
            r"\b(?:[3-6]\d|70)(?:\.\d+)?-total\b|\b(?:[3-6]\d|70)(?:\.\d+)?\s+total\b(?!\s+(?:flags?|penalt|yards?|yds?))|"
            r"\btotal\s+(?:[3-6]\d|70)(?:\.\d+)?\b|"
            r"\b(?:[3-6]\d|70)\.5-point\s+(?:offense\s+)?shootout\b|\bslate-high\s+(?:[3-6]\d|70)(?:\.\d+)?\s+shootout\b|"
            r"\b\d+(?:\.\d+)?-point\s+(?:road\s+|home\s+)?(?:favorites?|underdogs?|number)\b|"
            r"\bpublic\s+spread\s+tickets?\b|\bunderdogs?\b|\bmargin\s+past\s+\d+(?:\.\d+)?\b",
            re.IGNORECASE,
        )
        leaks = []
        for path in sorted(DOCS_DATA_DIR.glob("2026-*.json")):
            slate = json.loads(path.read_text(encoding="utf-8"))
            for game in slate.get("games", []):
                snap = arena_cli.build_market_blind_snapshot(game)
                text = json.dumps(snap)
                for m in total_pattern.finditer(text):
                    leaks.append(f"{path.name}:{game['id']}: {m.group(0)!r}")
        self.assertEqual(leaks, [], "Residual embedded market leakage in Stage 1 snapshots:\n" + "\n".join(leaks))

    # ------------------------------------------------------------------
    # 2. Sign convention & edge computation
    # ------------------------------------------------------------------
    def test_parse_market_lines_and_edge_vs_market_sign_convention(self):
        home_fav_game = {
            "away": {"abbr": "CHI", "name": "Chicago Bears"},
            "home": {"abbr": "BUF", "name": "Buffalo Bills"},
            "odds": {"spread": "Bills -3", "total": "55.5 (O/U)"},
        }
        lines = arena_cli.parse_market_lines(home_fav_game)
        self.assertEqual(lines["marketFavAbbr"], "BUF")
        self.assertEqual(lines["marketSpreadHome"], -3.0)
        self.assertEqual(lines["marketMarginHome"], 3.0)
        self.assertEqual(lines["marketTotal"], 55.5)

        # Fair home -6.0 vs market -3.0 => +3.0 HOME value (spreadGateOpen=True for 2.0 gate)
        edge = arena_cli.compute_edge_vs_market(home_fav_game, fair_spread=-6.0, fair_total=52.0, edge_gate_pts=2.0, total_gate_pts=2.5)
        self.assertEqual(edge["signedHomeSpreadEdge"], 3.0)
        self.assertEqual(edge["spreadPts"], 3.0)
        self.assertTrue(edge["spreadGateOpen"])
        self.assertEqual(edge["signedTotalEdge"], -3.5)
        self.assertEqual(edge["totalPts"], 3.5)
        self.assertTrue(edge["totalGateOpen"])

        away_fav_game = {
            "away": {"abbr": "SEA", "name": "Seattle Seahawks"},
            "home": {"abbr": "PHI", "name": "Philadelphia Eagles"},
            "odds": {"spread": "Seahawks -11.5", "total": "39.5"},
        }
        lines_away = arena_cli.parse_market_lines(away_fav_game)
        self.assertEqual(lines_away["marketFavAbbr"], "SEA")
        self.assertEqual(lines_away["marketSpreadHome"], 11.5)
        self.assertEqual(lines_away["marketMarginHome"], -11.5)

        edge_closed = arena_cli.compute_edge_vs_market(away_fav_game, fair_spread=10.5, fair_total=41.0, edge_gate_pts=2.0, total_gate_pts=2.5)
        self.assertEqual(edge_closed["signedHomeSpreadEdge"], 1.0)
        self.assertFalse(edge_closed["spreadGateOpen"])
        self.assertEqual(edge_closed["signedTotalEdge"], 1.5)
        self.assertFalse(edge_closed["totalGateOpen"])

        pk_game = {
            "away": {"abbr": "BAL", "name": "Baltimore Ravens"},
            "home": {"abbr": "PIT", "name": "Pittsburgh Steelers"},
            "odds": {"spread": "PK", "total": "39.5"},
        }
        lines_pk = arena_cli.parse_market_lines(pk_game)
        self.assertEqual(lines_pk["marketFavAbbr"], "PK")
        self.assertEqual(lines_pk["marketSpreadHome"], 0.0)

    # ------------------------------------------------------------------
    # 3. provider:model@level parsing & CLI safety flags
    # ------------------------------------------------------------------
    def test_parse_model_spec_v3_valid_and_invalid(self):
        self.assertEqual(arena_cli._parse_model_spec_v3("gemini:gemini-helium@high"), ("gemini", "gemini-helium", "high"))
        self.assertEqual(arena_cli._parse_model_spec_v3("vertex:gemini-4-neon@medium"), ("vertex", "gemini-4-neon", "medium"))
        self.assertEqual(arena_cli._parse_model_spec_v3("vertex:gemini-4-carbon@minimal"), ("vertex", "gemini-4-carbon", "minimal"))
        self.assertEqual(arena_cli._parse_model_spec_v3("claude-cli:opus@high"), ("claude-cli", "opus", "high"))
        self.assertEqual(arena_cli._parse_model_spec_v3("claude-cli:opus@max"), ("claude-cli", "opus", "max"))
        self.assertEqual(arena_cli._parse_model_spec_v3("vertex:gemini-4-neon"), ("vertex", "gemini-4-neon", None))

        bad_specs = [
            "gemini-helium",
            "unknown:model@high",
            "gemini:gemini-helium@",
            "gemini:@high",
            "gemini:gemini-helium@max",
            "vertex:gemini-4-carbon@turbo",
            "claude-cli:opus@minimal",
            "anthropic:claude-opus@high",
            "openai:gpt-5@medium",
        ]
        for bad in bad_specs:
            with self.assertRaises(ValueError, msg=f"Should reject spec {bad!r}"):
                arena_cli._parse_model_spec_v3(bad)

    def test_gemini_payload_thinking_level_and_claude_cli_flags(self):
        payload = arena_cli._build_gemini_payload("hello", google_search=False, thinking_level="medium")
        self.assertEqual(payload["generationConfig"]["thinkingConfig"], {"thinkingLevel": "medium"})
        self.assertNotIn("tools", payload)

        with self.assertRaises(ValueError):
            arena_cli._build_gemini_payload("hello", google_search=False, thinking_level="max")

        fake_env = json.dumps(
            {
                "is_error": False,
                "result": json.dumps(_make_sample_stage1()),
                "modelUsage": {"claude-opus-5-5": {"inputTokens": 100, "outputTokens": 50}},
                "total_cost_usd": 0.1234,
            }
        )
        fake_res = mock.Mock(returncode=0, stdout=fake_env, stderr="")
        with mock.patch("shutil.which", return_value="/usr/local/bin/claude"), mock.patch(
            "subprocess.run", return_value=fake_res
        ) as run_mock:
            _parsed, exact, usage = arena_cli._call_claude_cli(
                "opus", "test prompt", 30, effort="high", disable_tools=True
            )
            self.assertEqual(exact, "claude-opus-5-5")
            self.assertEqual(usage["costUsd"], 0.1234)
            cmd = run_mock.call_args.args[0]
            kwargs = run_mock.call_args.kwargs
            self.assertIn("--effort", cmd)
            self.assertEqual(cmd[cmd.index("--effort") + 1], "high")
            self.assertIn("--tools", cmd)
            self.assertEqual(cmd[cmd.index("--tools") + 1], "")
            self.assertNotIn("--bare", cmd)
            self.assertEqual(kwargs.get("cwd"), tempfile.gettempdir())

        # Double-check scripts/arena_cli.py never invokes --bare
        src = (SCRIPTS_DIR / "arena_cli.py").read_text(encoding="utf-8")
        self.assertNotIn('"--bare"', src)

    def test_mistral_provider_spec_parsing_and_api_wire_format(self):
        self.assertEqual(arena_cli._parse_model_spec_v3("mistral:mistral-large-4@low"), ("mistral", "mistral-large-4", "low"))
        self.assertEqual(arena_cli._parse_model_spec_v3("mistral:mistral-large-4@medium"), ("mistral", "mistral-large-4", "medium"))
        self.assertEqual(arena_cli._parse_model_spec_v3("mistral:mistral-large-4@high"), ("mistral", "mistral-large-4", "high"))
        self.assertEqual(arena_cli._parse_model_spec_v3("mistral:mistral-large-4"), ("mistral", "mistral-large-4", None))
        for bad in (
            "mistral:mistral-large-4@minimal",
            "mistral:mistral-large-4@max",
            "mistral:mistral-large-4@",
        ):
            with self.assertRaises(ValueError, msg=f"Should reject spec {bad!r}"):
                arena_cli._parse_model_spec_v3(bad)

        self.assertEqual(arena_cli._format_model_label("mistral", "mistral-large-4"), "Mistral Large 4")
        self.assertEqual(arena_cli._format_model_label("mistral", "mistral-medium-3-5"), "Mistral Medium 3.5")

        # Plain string content
        self.assertEqual(arena_cli._extract_mistral_message_text('{"ok": true}'), '{"ok": true}')

        # Thinking + text content block list must skip draft JSON inside thinking block
        blocks = [
            {"type": "thinking", "thinking": [{"type": "text", "text": 'draft {"ok": false}'}]},
            {"type": "text", "text": '{"ok": true, "model_test": 1}'},
        ]
        self.assertEqual(arena_cli._extract_mistral_message_text(blocks), '{"ok": true, "model_test": 1}')

        # Thinking-only raises ValueError
        with self.assertRaises(ValueError):
            arena_cli._extract_mistral_message_text([{"type": "thinking", "thinking": [{"type": "text", "text": "{}"}]}])

        captured: dict = {}

        def fake_post(url, payload, headers, timeout_sec, label, model):
            captured["url"] = url
            captured["payload"] = payload
            captured["headers"] = headers
            return {
                "model": "mistral-large-4",
                "choices": [{"message": {"content": blocks}}],
                "usage": {
                    "prompt_tokens": 51,
                    "completion_tokens": 223,
                    "total_tokens": 274,
                    "completion_tokens_details": {"reasoning_tokens": 208},
                },
            }

        with mock.patch.dict(os.environ, {"MISTRAL_API_KEY": "test-mistral-key"}, clear=False), mock.patch.object(
            arena_cli, "_post_json_with_retry", side_effect=fake_post
        ):
            parsed, exact, usage = arena_cli._call_mistral_api(
                "mistral-large-4", "Return JSON", 30, effort="medium"
            )
        self.assertEqual(captured["url"], "https://api.mistral.ai/v1/chat/completions")
        self.assertEqual(captured["payload"]["reasoning_effort"], "medium")
        self.assertEqual(captured["payload"]["response_format"], {"type": "json_object"})
        self.assertEqual(captured["payload"]["model"], "mistral-large-4")
        self.assertEqual(captured["headers"]["Authorization"], "Bearer test-mistral-key")
        self.assertEqual(parsed, {"ok": True, "model_test": 1})
        self.assertEqual(exact, "mistral-large-4")
        self.assertEqual(
            usage,
            {"inputTokens": 51, "outputTokens": 223, "thoughtTokens": 208, "totalTokens": 274},
        )

    def test_mistral_engine_v3_mock_run(self):
        _slate, game = _load_w15_game("bears-at-bills")
        game.pop("result", None)
        game.pop("consensus", None)
        game["predictions"] = []
        test_slate = {
            "slateId": "test-mistral-v3-slate",
            "title": "Test Mistral V3 Slate",
            "week": "Week 15",
            "updatedAtUtc": "2026-12-20T00:00:00Z",
            "games": [game],
        }
        seen_effort: list[str | None] = []

        def fake_mistral(model, prompt, timeout_sec, effort=None):
            seen_effort.append(effort)
            if "STAGE 1 (MARKET-BLIND PRIOR)" in prompt:
                return (
                    _make_sample_stage1(-4.5, 51.5, 0.66, "MED", "LOW", "HIGH"),
                    "mistral-large-4",
                    {"inputTokens": 900, "outputTokens": 400, "thoughtTokens": 250, "totalTokens": 1300},
                )
            return (
                _make_sample_stage2("CHI", "BUF", 23, 27, 0.64, "MED", "LOW", "HIGH"),
                "mistral-large-4",
                {"inputTokens": 1200, "outputTokens": 500, "thoughtTokens": 300, "totalTokens": 1700},
            )

        with tempfile.TemporaryDirectory() as tmp:
            data_dir = Path(tmp)
            slate_path = data_dir / "test-mistral-v3-slate.json"
            slate_path.write_text(json.dumps(test_slate, indent=2), encoding="utf-8")
            with mock.patch.object(arena_cli, "_call_mistral_api", side_effect=fake_mistral):
                summaries = arena_cli.run_models_for_slate(
                    slate_id="test-mistral-v3-slate",
                    model_specs=["mistral:mistral-large-4@medium"],
                    dry_run=False,
                    data_dir=data_dir,
                    allow_late=True,
                    google_search=False,
                    engine="v3",
                    edge_gate_pts=2.0,
                    total_gate_pts=2.5,
                )
            self.assertEqual(len([s for s in summaries if "error" not in s]), 1)
            self.assertEqual(seen_effort, ["medium", "medium"])
            saved = json.loads(slate_path.read_text(encoding="utf-8"))
            self.assertEqual(arena_cli.validate_slate_dict(saved, slate_path.name), [])
            pred = saved["games"][0]["predictions"][0]
            self.assertEqual(pred["modelId"], "mistral-large-4")
            self.assertEqual(pred["modelLabel"], "Mistral Large 4")
            self.assertEqual(pred["modelMeta"]["provider"], "mistral")
            self.assertEqual(pred["modelMeta"]["harness"], "arena-cli-mistral-api")
            self.assertEqual(pred["modelMeta"]["effort"], "medium")
            self.assertIn("stage1Prior", pred)
            self.assertIn("edgeVsMarket", pred)
            self.assertEqual(pred["modelMeta"]["usage"]["thoughtTokens"], 550)

    # ------------------------------------------------------------------
    # 4. Two-stage v3 mock execution & provenance
    # ------------------------------------------------------------------
    def test_two_stage_v3_mock_execution_and_provenance(self):
        slate, game = _load_w15_game("bears-at-bills")
        game.pop("result", None)
        game.pop("consensus", None)
        game["predictions"] = []
        test_slate = {
            "slateId": "test-v3-slate",
            "title": "Test V3 Slate",
            "week": "Week 15",
            "updatedAtUtc": "2026-12-20T00:00:00Z",
            "games": [game],
        }
        seen_prompts: list[tuple[str, dict]] = []

        def fake_invoke(provider, model, prompt, timeout_sec, **kwargs):
            seen_prompts.append((prompt, kwargs))
            if "STAGE 1 (MARKET-BLIND PRIOR)" in prompt:
                return _make_sample_stage1(-6.0, 52.0, 0.72, "HIGH", "LOW", "HIGH"), f"{model}-exact", {"thoughtTokens": 500, "inputTokens": 1000, "outputTokens": 200}, "mock-harness"
            return _make_sample_stage2("CHI", "BUF", 23, 27, 0.68, "HIGH", "LOW", "HIGH"), f"{model}-exact", {"thoughtTokens": 700, "inputTokens": 1500, "outputTokens": 300}, "mock-harness"

        with tempfile.TemporaryDirectory() as tmp:
            data_dir = Path(tmp)
            slate_path = data_dir / "test-v3-slate.json"
            slate_path.write_text(json.dumps(test_slate, indent=2), encoding="utf-8")
            with mock.patch.object(arena_cli, "_invoke_provider", side_effect=fake_invoke):
                summaries = arena_cli.run_models_for_slate(
                    slate_id="test-v3-slate",
                    model_specs=["vertex:gemini-4-carbon@medium", "claude-cli:opus@high"],
                    dry_run=False,
                    data_dir=data_dir,
                    allow_late=True,
                    google_search=False,
                    engine="v3",
                    edge_gate_pts=2.0,
                    total_gate_pts=2.5,
                    disable_tools=True,
                )
            self.assertEqual(len([s for s in summaries if "error" not in s]), 2)
            # Confirm Stage 1 prompts never contain odds / marketSplit and google_search is off
            s1_calls = [(p, kw) for p, kw in seen_prompts if "STAGE 1 (MARKET-BLIND PRIOR)" in p]
            s2_calls = [(p, kw) for p, kw in seen_prompts if "STAGE 2 (MARKET-AWARE SELECTIVE EDGE GATE)" in p]
            self.assertEqual(len(s1_calls), 2)
            self.assertEqual(len(s2_calls), 2)
            for p, kw in s1_calls:
                self.assertNotIn('"odds":', p)
                self.assertNotIn('"marketSplit":', p)
                self.assertNotIn('"contrarianTakeaway":', p)
                self.assertFalse(kw.get("google_search", False))
            for p, _kw in s2_calls:
                self.assertIn('"odds":', p)
                self.assertIn("LOCKED STAGE 1 MARKET-BLIND PRIOR", p)
                self.assertIn("spreadGateOpen", p)

            # Confirm persisted slate validates and holds full v3 provenance
            saved = json.loads(slate_path.read_text(encoding="utf-8"))
            self.assertEqual(arena_cli.validate_slate_dict(saved, slate_path.name), [])
            preds = saved["games"][0]["predictions"]
            self.assertEqual(len(preds), 2)
            for pred in preds:
                self.assertEqual(pred["engineVersion"], "3.0.0")
                self.assertIn("stage1Prior", pred)
                self.assertIn("edgeVsMarket", pred)
                self.assertIn("turnoverRisk", pred)
                self.assertIn("volatilityTier", pred)
                self.assertTrue(pred["edgeVsMarket"]["spreadGateOpen"])
                self.assertTrue(pred["edgeVsMarket"]["totalGateOpen"])
                self.assertEqual(pred["modelMeta"]["usage"]["thoughtTokens"], 1200)
                self.assertIn("stage1Usage", pred["modelMeta"])
                self.assertIn("stage2Usage", pred["modelMeta"])
                self.assertEqual(pred["modelMeta"]["engineVersion"], "3.0.0")
            meta_by_req = {p["modelMeta"]["requestedModel"]: p["modelMeta"] for p in preds}
            self.assertEqual(meta_by_req["gemini-4-carbon"]["thinkingLevel"], "medium")
            self.assertEqual(meta_by_req["opus"]["effort"], "high")
            self.assertEqual(meta_by_req["gemini-4-carbon"]["requestedSpec"], "vertex:gemini-4-carbon@medium")

            cons = saved["games"][0]["consensus"]
            self.assertEqual(cons["engineVersion"], "3.0.0")
            self.assertTrue(cons["consensusTrapFlag"])
            # Trap flag MUST cap LOCK -> LEAN when 2/2 agree by 4 pts on <=6.5-pt fav w/ elevated vol/TO
            self.assertEqual(cons["confidenceTier"], "LEAN")

    # ------------------------------------------------------------------
    # 5. compute_game_consensus v3 & v2 backwards compatibility
    # ------------------------------------------------------------------
    def test_compute_game_consensus_v2_backwards_compat_and_v3_trap_flag(self):
        v2_game = {
            "away": {"abbr": "AWY"},
            "home": {"abbr": "HOM"},
            "odds": {"spread": "HOM -3.5", "total": "45.5"},
            "predictions": [
                {"modelId": "m1", "status": "locked", "winnerAbbr": "HOM", "projectedScore": {"away": 20, "home": 24}, "surpriseCall": {"title": "S1", "detail": "D1"}},
                {"modelId": "m2", "status": "locked", "winnerAbbr": "HOM", "projectedScore": {"away": 17, "home": 24}, "surpriseCall": {"title": "S2", "detail": "D2"}},
            ],
        }
        v2_cons = arena_cli.compute_game_consensus(v2_game)
        self.assertEqual(
            set(v2_cons.keys()),
            {"winnerAbbr", "agreement", "isSplit", "avgScore", "confidenceTier", "topSurpriseCall"},
        )
        self.assertEqual(v2_cons["confidenceTier"], "LOCK")

        # v3 <=6.5 fav, unanimous, HIGH home TO risk => trap flag True, LOCK -> LEAN
        v3_trap = copy.deepcopy(v2_game)
        for p in v3_trap["predictions"]:
            p["engineVersion"] = "3.0.0"
            p["stage1Prior"] = _make_sample_stage1(-2.0, 44.0, 0.56, "LOW", "HIGH", "HIGH")
            p["turnoverRisk"] = {"away": "LOW", "home": "HIGH"}
            p["volatilityTier"] = "HIGH"
            p["winProbHome"] = 0.56
        cons_trap = arena_cli.compute_game_consensus(v3_trap)
        self.assertEqual(cons_trap["engineVersion"], "3.0.0")
        self.assertTrue(cons_trap["consensusTrapFlag"])
        self.assertEqual(cons_trap["confidenceTier"], "LEAN")
        self.assertEqual(cons_trap["fairSpreadAvg"], -2.0)
        self.assertEqual(cons_trap["fairTotalAvg"], 44.0)
        self.assertEqual(cons_trap["winProbHomeAvg"], 0.56)
        self.assertGreaterEqual(cons_trap["disagreementIndex"], 0.0)
        self.assertLessEqual(cons_trap["disagreementIndex"], 1.0)

        # v3 >6.5 fav (10.5), unanimous, LOW TO & LOW vol => trap flag False, stays LOCK
        v3_safe = copy.deepcopy(v3_trap)
        v3_safe["odds"]["spread"] = "HOM -10.5"
        for p in v3_safe["predictions"]:
            p["stage1Prior"] = _make_sample_stage1(-10.0, 45.0, 0.80, "HIGH", "LOW", "LOW")
            p["turnoverRisk"] = {"away": "HIGH", "home": "LOW"}
            p["volatilityTier"] = "LOW"
            p["winProbHome"] = 0.80
        cons_safe = arena_cli.compute_game_consensus(v3_safe)
        self.assertFalse(cons_safe["consensusTrapFlag"])
        self.assertEqual(cons_safe["confidenceTier"], "LOCK")

    # ------------------------------------------------------------------
    # 6. Validator accepts v2 & synthetic v3, rejects bad v3 types/bounds
    # ------------------------------------------------------------------
    def test_validator_rejects_malformed_v3_fields(self):
        self.assertEqual(arena_cli.validate_all(), [])

        _slate, base_game = _load_w15_game("browns-at-giants")
        base_game = copy.deepcopy(base_game)
        pred = copy.deepcopy(base_game["predictions"][0])
        pred["engineVersion"] = "3.0.0"
        pred["stage1Prior"] = _make_sample_stage1(-2.5, 42.0, 0.58)
        pred["edgeVsMarket"] = {
            "marketSpreadHome": -3.0,
            "marketTotal": 41.5,
            "signedHomeSpreadEdge": -0.5,
            "spreadPts": 0.5,
            "signedTotalEdge": 0.5,
            "totalPts": 0.5,
            "spreadGateOpen": False,
            "totalGateOpen": False,
            "edgeGatePts": 2.0,
            "totalGatePts": 2.5,
        }
        pred["turnoverRisk"] = {"away": "MED", "home": "LOW"}
        pred["volatilityTier"] = "MOD"
        pred["winProbHome"] = 0.58
        pred["modelMeta"]["thinkingLevel"] = "medium"
        pred["modelMeta"]["effort"] = "high"
        base_game["predictions"] = [pred]
        base_game["consensus"] = arena_cli.compute_game_consensus(base_game)
        valid_slate = {
            "slateId": "synthetic-v3",
            "updatedAtUtc": "2026-12-20T00:00:00Z",
            "games": [base_game],
        }
        self.assertEqual(arena_cli.validate_slate_dict(valid_slate, "synthetic-v3.json"), [])

        # Each mutation must trigger a validator error
        mutations = [
            lambda s: s["games"][0]["predictions"][0]["stage1Prior"].update({"fairSpread": 99.0}),
            lambda s: s["games"][0]["predictions"][0]["stage1Prior"].update({"fairTotal": 10.0}),
            lambda s: s["games"][0]["predictions"][0]["stage1Prior"].update({"winProbHome": 1.2}),
            lambda s: s["games"][0]["predictions"][0]["stage1Prior"].update({"rawEdgeFactors": []}),
            lambda s: s["games"][0]["predictions"][0].update({"winProbHome": float("nan")}),
            lambda s: s["games"][0]["predictions"][0].update({"winProbHome": True}),
            lambda s: s["games"][0]["predictions"][0].update({"volatilityTier": "EXTREME"}),
            lambda s: s["games"][0]["predictions"][0].update({"turnoverRisk": {"away": "LOW"}}),
            lambda s: s["games"][0]["predictions"][0].update({"turnoverRisk": {"away": "BAD", "home": "LOW"}}),
            lambda s: s["games"][0]["predictions"][0]["edgeVsMarket"].update({"spreadPts": -1.0}),
            lambda s: s["games"][0]["predictions"][0]["edgeVsMarket"].update({"spreadGateOpen": "yes"}),
            lambda s: s["games"][0]["predictions"][0]["modelMeta"].update({"thinkingLevel": "max"}),
            lambda s: s["games"][0]["predictions"][0]["modelMeta"].update({"effort": "minimal"}),
            lambda s: s["games"][0]["consensus"].update({"consensusTrapFlag": "true"}),
            lambda s: s["games"][0]["consensus"].update({"disagreementIndex": 1.5}),
            lambda s: s["games"][0]["consensus"].update({"winProbHomeAvg": -0.1}),
            lambda s: s["games"][0]["consensus"].update({"volatilityTier": "INVALID"}),
        ]
        for idx, mutate in enumerate(mutations):
            bad = copy.deepcopy(valid_slate)
            mutate(bad)
            errs = arena_cli.validate_slate_dict(bad, f"mut-{idx}.json")
            self.assertTrue(errs, f"Mutation #{idx} should have been rejected by validate_slate_dict")

    # ------------------------------------------------------------------
    # 7. backtest_engine.py rubric, replay isolation, & benchmark JSON math
    # ------------------------------------------------------------------
    def test_backtest_engine_replay_isolation_and_rubric(self):
        _slate, game = _load_w15_game("seahawks-at-eagles")
        replay_copy = backtest_engine._build_replay_game_copy(game)
        for key in ("result", "consensus", "studioNarration", "studioShortUrl"):
            self.assertNotIn(key, replay_copy)
        self.assertEqual(replay_copy["predictions"], [])
        # Original must not be mutated
        self.assertIn("result", game)

        # Rubric math & caps
        lines = {"marketSpreadHome": -3.0, "marketTotal": 44.0, "marketFavAbbr": "HOM"}
        exact = backtest_engine._score_rubric_deterministic(20, 24, 20, 24, lines)
        self.assertEqual(exact["su"], "W")
        self.assertEqual(exact["ats"], "W")
        self.assertEqual(exact["ou"], "P")
        self.assertEqual(exact["total"], sum(exact["breakdown"].values()))
        for cat, val in exact["breakdown"].items():
            self.assertGreaterEqual(val, 0)
            self.assertLessEqual(val, arena_cli.RUBRIC_CAPS[cat])

        # Verify run_replay_pass forces google_search=False, disable_tools=True, engine="v3"
        def fake_run(**kwargs):
            self.assertIs(kwargs["google_search"], False)
            self.assertIs(kwargs["disable_tools"], True)
            self.assertEqual(kwargs["engine"], "v3")
            self.assertNotEqual(kwargs["data_dir"].resolve(), DOCS_DATA_DIR.resolve())
            return []

        with mock.patch.object(arena_cli, "run_models_for_slate", side_effect=fake_run):
            res = backtest_engine.run_replay_pass(
                slate_path=DOCS_DATA_DIR / "2026-week15-weekend.json",
                model_specs=["vertex:gemini-4-neon@medium"],
                game_ids=["seahawks-at-eagles"],
                edge_gate_pts=2.0,
                total_gate_pts=2.5,
                pass_label="unit-test",
            )
        self.assertFalse(res["config"]["googleSearch"])
        self.assertTrue(res["config"]["claudeDisableTools"])

    def test_v3_benchmark_json_arithmetic_matches_immutable_w15(self):
        self.assertTrue(BENCHMARK_PATH.is_file(), f"Missing benchmark file: {BENCHMARK_PATH}")
        bench = json.loads(BENCHMARK_PATH.read_text(encoding="utf-8"))
        w15 = json.loads((DOCS_DATA_DIR / "2026-week15-weekend.json").read_text(encoding="utf-8"))
        bench_game_ids = set(bench["v2Baseline"]["gameSplits"].keys())
        self.assertEqual(len(bench_game_ids), 10)
        completed = [g for g in w15["games"] if g["id"] in bench_game_ids and g.get("result")]
        self.assertEqual(len(completed), 10)
        v2_preds = {g["id"]: {p["modelId"]: p for p in g.get("predictions", [])} for g in completed}
        re_v2 = backtest_engine.evaluate_predictions_on_games(completed, v2_preds)

        self.assertEqual(bench["v2Baseline"]["ensemble"]["overall"]["avgAlgoScore"], re_v2["ensemble"]["overall"]["avgAlgoScore"])
        self.assertEqual(bench["v2Baseline"]["pooled"]["overall"]["ats"], re_v2["pooled"]["overall"]["ats"])
        self.assertEqual(bench["marketConsensus"]["overall"]["avgAlgoScore"], re_v2["marketConsensus"]["overall"]["avgAlgoScore"])

        p2_e = bench["pass2"]["v3Metrics"]["ensemble"]
        v2_e = bench["v2Baseline"]["ensemble"]
        mkt = bench["marketConsensus"]
        self.assertAlmostEqual(
            bench["deltasPass2VsV2"]["ensembleOverall"]["algoScore"],
            round(p2_e["overall"]["avgAlgoScore"] - v2_e["overall"]["avgAlgoScore"], 2),
            places=2,
        )
        self.assertAlmostEqual(
            bench["deltasPass2VsMarketConsensus"]["ensembleChaos"]["brierScore"],
            round(p2_e["chaos"]["brierScore"] - mkt["chaos"]["brierScore"], 4),
            places=4,
        )
        trap = bench["consensusTrapFlagPerformancePass2"]
        self.assertEqual(trap["flaggedGames"], trap["flaggedChaosHits"] + trap["flaggedChalk"])
        self.assertEqual(trap["unflaggedGames"], trap["unflaggedChalk"] + trap["unflaggedChaos"])
        self.assertEqual(trap["flaggedGames"] + trap["unflaggedGames"], 10)

    # ------------------------------------------------------------------
    # 8. Security invariants (path traversal & CLI validate)
    # ------------------------------------------------------------------
    def test_resolve_slate_path_blocks_traversal(self):
        for bad in ("../slates", "../../etc/passwd", "bad/id", "UPPER", "foo.json"):
            with self.assertRaises(ValueError, msg=f"Should reject unsafe slate id {bad!r}"):
                arena_cli._resolve_slate_path(bad)

    def test_arena_cli_validate_command_ok(self):
        res = subprocess.run(
            ["python3", str(SCRIPTS_DIR / "arena_cli.py"), "validate"],
            cwd=REPO_ROOT,
            capture_output=True,
            text=True,
            check=True,
        )
        self.assertIn("OK:", res.stdout)


if __name__ == "__main__":
    unittest.main()
