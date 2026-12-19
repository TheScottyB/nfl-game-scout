import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = REPO_ROOT / "scripts"
DOCS_DIR = REPO_ROOT / "docs"

sys.path.insert(0, str(SCRIPTS_DIR))
import render_studio_short  # noqa: E402
import tts_pronunciation  # noqa: E402


def _make_sample_game(
    gid: str,
    away_abbr: str,
    home_abbr: str,
    tier: str = "regional",
    winner: str | None = None,
    split: bool = False,
    spread: str | None = None,
    kickoff_utc: str = "2026-12-20T18:00:00Z",
    head_ref: str = "John Hussey",
) -> dict:
    w = winner or home_abbr
    other = away_abbr if w == home_abbr else home_abbr
    preds = []
    specs = [
        ("gemini-helium", "Gemini Helium", w, 27, 20),
        ("gemini-4-neon", "Gemini 4 Neon", w, 24, 17),
        ("gemini-4-carbon", "Gemini 4 Carbon", w, 26, 20),
        ("claude-opus-5-5", "Claude Opus 5.5", other if split else w, 24 if split else 23, 21 if split else 17),
    ]
    for mid, label, pw, wp, lp in specs:
        away_pts, home_pts = (wp, lp) if pw == away_abbr else (lp, wp)
        preds.append(
            {
                "modelId": mid,
                "modelLabel": label,
                "status": "locked",
                "winnerAbbr": pw,
                "projectedScore": {"away": away_pts, "home": home_pts},
                "spreadLean": f"{pw} -2.5",
                "totalLean": "Over 44.5",
                "primaryKey": f"{pw} controls early down efficiency.",
                "surpriseCall": {"title": "Blocked Punt Swing", "detail": "Late special-teams swing.", "probability": "~9%"},
                "modelMeta": {
                    "provider": "google" if mid.startswith("gemini") else "anthropic",
                    "exactModelId": mid,
                    "harness": "arena-cli",
                },
            }
        )
    return {
        "id": gid,
        "label": "Sunday · 1:00 PM ET (FOX)",
        "tier": tier,
        "broadcast": "FOX",
        "kickoffUtc": kickoff_utc,
        "away": {"abbr": away_abbr, "name": f"Away {away_abbr}", "record": "7-6", "color": "#002244"},
        "home": {"abbr": home_abbr, "name": f"Home {home_abbr}", "record": "8-5", "color": "#AA0000"},
        "venue": {"stadium": "Test Stadium", "city": "Test City, US"},
        "odds": {"spread": spread or f"{home_abbr} -3.5", "total": "45.5"},
        "weather": {"summary": "52°F clear, 6 mph"},
        "referee": {"headRef": head_ref, "flagsPerGame": "12.5 accepted penalties/gm", "tonightImpact": "Clean whistles."},
        "sentiment30d": {"awayScore": 1.0, "homeScore": 2.0},
        "orgChart": {"hiddenMismatch": "Pass rush vs backup tackle", "tiers": []},
        "efficiencyEdge": f"{w} leads dropback EPA by +0.11.",
        "predictions": preds,
    }


def _make_tiered_slate() -> dict:
    games = [
        _make_sample_game("seahawks-at-eagles", "SEA", "PHI", tier="national", winner="SEA", kickoff_utc="2026-12-19T22:00:00Z"),
        _make_sample_game("g1-at-h1", "CIN", "CAR", tier="regional", winner="CIN"),
        _make_sample_game("g2-at-h2", "MIA", "GB", tier="regional", winner="GB"),
        _make_sample_game("g3-at-h3", "JAX", "HOU", tier="regional", winner="HOU", split=True),
        _make_sample_game("g4-at-h4", "CLE", "NYG", tier="regional", winner="NYG"),
        _make_sample_game("g5-at-h5", "BAL", "PIT", tier="regional", winner="PIT"),
        _make_sample_game("g6-at-h6", "NO", "TB", tier="regional", winner="TB"),
        _make_sample_game("g7-at-h7", "IND", "TEN", tier="regional", winner="IND"),
        _make_sample_game("g8-at-h8", "ATL", "WAS", tier="regional", winner="WAS"),
        _make_sample_game("g9-at-h9", "NYJ", "ARI", tier="regional", winner="NYJ", kickoff_utc="2026-12-20T21:05:00Z"),
        _make_sample_game("g10-at-h10", "DEN", "LV", tier="regional", winner="DEN", kickoff_utc="2026-12-20T21:25:00Z"),
    ]
    return {
        "slateId": "2026-week15-test",
        "title": "Week 15 Test Slate",
        "subtitle": "National + 10 regional games",
        "week": "Week 15",
        "games": games,
    }


class TestStudioV3(unittest.TestCase):
    def test_omni_payload_sets_store_true_for_uri_and_omits_for_inline(self):
        uri_payload = render_studio_short._build_omni_payload("Stadium sweep", delivery="uri", resolution="720p")
        self.assertIs(uri_payload.get("store"), True)
        self.assertEqual(uri_payload["model"], "gemini-omni-1.2-flash")
        self.assertEqual(uri_payload["response_format"]["delivery"], "uri")
        self.assertEqual(uri_payload["response_format"]["aspect_ratio"], "9:16")

        inline_payload = render_studio_short._build_omni_payload("Stadium sweep", delivery=None, resolution="720p")
        self.assertNotIn("store", inline_payload)
        self.assertNotIn("delivery", inline_payload["response_format"])

    def test_music_priority_and_image_priority_constants(self):
        self.assertEqual(render_studio_short.LYRIA_MODELS_PRIORITY[0], "lyria-4")
        self.assertEqual(render_studio_short.LYRIA_MODELS_PRIORITY[1], "lyria-3.5")
        self.assertEqual(render_studio_short.IMAGE_MODELS_PRIORITY[0], "gemini-nano-banana-3")
        self.assertEqual(render_studio_short.IMAGE_MODELS_PRIORITY[1], "gemini-nano-banana-2.1")

    def test_generate_music_bed_prefers_lyria4_and_falls_back_to_vertex_lyria002(self):
        with tempfile.TemporaryDirectory() as td:
            mdir = Path(td)
            calls = []

            def fake_interactions(api_key, payload, timeout_sec=240):
                calls.append(payload["model"])
                if payload["model"] == "lyria-4":
                    return {"steps": [{"type": "model_output", "content": [{"type": "audio", "data": "AA==", "mime_type": "audio/mpeg"}]}]}
                raise RuntimeError("should not reach fallback")

            with mock.patch.object(render_studio_short, "call_interactions", side_effect=fake_interactions), \
                 mock.patch.object(render_studio_short, "_encode_looped_music_mp3") as mock_enc, \
                 mock.patch.object(render_studio_short, "probe_duration", return_value=96.0):
                mock_enc.side_effect = lambda src, dst: dst.write_bytes(b"0" * 30_000)
                _, src = render_studio_short.generate_music_bed("fake-key", mdir, force=True, style="primetime")
            self.assertEqual(src, "lyria-4")
            self.assertEqual(calls, ["lyria-4"])

            # When all Interactions Lyria models fail, Vertex lyria-002 runs before Python synth
            calls.clear()

            def fail_interactions(api_key, payload, timeout_sec=240):
                calls.append(payload["model"])
                raise RuntimeError("429 limit: 0")

            with mock.patch.object(render_studio_short, "call_interactions", side_effect=fail_interactions), \
                 mock.patch.object(render_studio_short, "_vertex_env", return_value=("tok", "proj", "global")), \
                 mock.patch.object(render_studio_short, "_call_vertex_lyria002", return_value=b"RIFF" + b"0" * 100), \
                 mock.patch.object(render_studio_short, "_encode_looped_music_mp3") as mock_enc2, \
                 mock.patch.object(render_studio_short, "probe_duration", return_value=96.0):
                mock_enc2.side_effect = lambda src, dst: dst.write_bytes(b"0" * 30_000)
                out_p, src2 = render_studio_short.generate_music_bed("fake-key", mdir, force=True, style="quick-picks")
            self.assertEqual(calls, ["lyria-4", "lyria-3.5", "lyria-3-clip-preview"])
            self.assertEqual(src2, "lyria-002@vertex")
            self.assertEqual(out_p.name, "music_bed_quick_picks.mp3")

    def test_generate_scene_art_prefers_nano_banana_3_and_vertex_fallback(self):
        with tempfile.TemporaryDirectory() as td:
            adir = Path(td)
            scene = render_studio_short.StudioScene(
                index=1,
                slug="01-hook",
                top_badge="TEST",
                headline="HEAD",
                call_pill="PILL",
                caption="Cap",
                accent_hex="#22d3ee",
                motion="zoom_in",
                transition_out="fade",
                art_prompt="stadium",
                dialogue=(render_studio_short.DialogueTurn("Alex", "crisp", "Hi"),),
            )
            png_bytes = b"\x89PNG\r\n\x1a\n" + b"x" * 25_000
            with mock.patch.object(render_studio_short, "call_interactions", side_effect=RuntimeError("429 limit: 0")), \
                 mock.patch.object(render_studio_short, "_vertex_env", return_value=("tok", "proj", "global")), \
                 mock.patch.object(render_studio_short, "_call_vertex_image", return_value=(png_bytes, "image/png")) as mock_vi:
                out = render_studio_short.generate_scene_art("fake-key", scene, adir, force=True)
            self.assertTrue(out.exists())
            self.assertEqual(mock_vi.call_args[0][0], "gemini-nano-banana-3")
            self.assertEqual((adir / "01-hook_art.source.txt").read_text(encoding="utf-8"), "gemini-nano-banana-3@vertex")

    def test_quick_picks_cut_structure_narration_and_kickoff(self):
        slate = _make_tiered_slate()
        slate["quickPicksNarration"] = {
            "01-qp-hook": {"Alex": "Custom blitz opener!", "Maya": "Let us fly through all ten games."},
        }
        with tempfile.TemporaryDirectory() as td:
            spath = Path(td) / "2026-week15-test.json"
            spath.write_text(json.dumps(slate), encoding="utf-8")
            cuts = render_studio_short.build_cuts_from_slate(spath)

        self.assertIn("quick-picks", cuts)
        qp = cuts["quick-picks"]
        self.assertEqual(len(qp.scenes), 7)
        self.assertLessEqual(len(qp.yt_title), 100)
        # Hybrid Omni Option A cap: quick-picks uses nano-banana-3 + Ken Burns (zero Omni video scenes)
        self.assertTrue(all(s.motion_video_prompt is None for s in qp.scenes))
        self.assertEqual(qp.scenes[0].dialogue[0].text, "Custom blitz opener!")
        self.assertEqual(qp.scenes[0].dialogue[1].text, "Let us fly through all ten games.")
        for board in qp.scenes[1:6]:
            self.assertIsNotNone(board.split_games)
            self.assertEqual(len(board.split_games), 2)
            self.assertEqual([t.speaker for t in board.dialogue], ["Alex", "Maya"])
            # Render HUD HTML and verify safe escaping & both games present
            html_out = render_studio_short.build_hud_html(board, 7)
            self.assertIn("split-board", html_out)
            self.assertIn("right: 162px", html_out)
            self.assertIn(board.split_games[0]["away_abbr"], html_out)
            self.assertIn(board.split_games[1]["home_abbr"], html_out)
        # Unanimous board uses crisp "4/4 LOCK" badge (not clipped "4/4 CONS")
        self.assertEqual(qp.scenes[1].split_games[0]["consensus_chip"], "4/4 LOCK")

        ko, exp = render_studio_short._resolve_cut_kickoff_and_expiry("quick-picks", slate)
        self.assertEqual(ko, "2026-12-20T21:25:00Z")
        self.assertEqual(exp, "2026-12-21T01:25:00Z")

    def test_four_model_consensus_strip_scoreboard_bug_and_escaping(self):
        game_split = _make_sample_game("jaguars-at-texans", "JAX", "HOU", tier="regional", winner="HOU", split=True)
        cut = render_studio_short._build_generic_game_cut("2026-week15-test", 1, game_split)
        hook_html = render_studio_short.build_hud_html(cut.scenes[0], 5)
        pick_html = render_studio_short.build_hud_html(cut.scenes[4], 5)
        self.assertIn("scoreboard-bug", hook_html)
        self.assertIn("JAX", hook_html)
        self.assertIn("HOU", hook_html)
        self.assertIn("consensus-strip", pick_html)
        self.assertIn("SPLIT 3-1", pick_html)
        self.assertIn("HELIUM", pick_html)
        self.assertIn("NEON", pick_html)
        self.assertIn("CARBON", pick_html)
        self.assertIn("OPUS", pick_html)

        # XSS escaping inside scoreboard bug and consensus strip
        evil_scene = render_studio_short.StudioScene(
            index=5,
            slug="05-pick-arena",
            top_badge="BADGE",
            headline="PICK",
            call_pill="PILL",
            caption="CAP",
            accent_hex="#22d3ee",
            motion="zoom_out",
            transition_out="fade",
            art_prompt="p",
            dialogue=(render_studio_short.DialogueTurn("Alex", "crisp", "hi"),),
            scoreboard_bug={"away_abbr": "<script>", "away_color": "javascript:1", "home_abbr": "HOU", "home_color": "#002244", "spread": "<b>x</b>", "total": "45", "broadcast_chip": "CBS"},
            consensus_strip={"label": "<img src=x onerror=alert(1)>", "is_unanimous": False, "pills": [{"name": "<a>", "winner": "HOU", "score": "24-20", "is_top": "1"}]},
        )
        evil_html = render_studio_short.build_hud_html(evil_scene, 5)
        self.assertNotIn("<script>", evil_html)
        self.assertNotIn("onerror=alert(1)>", evil_html)
        self.assertNotIn("javascript:1", evil_html)
        self.assertIn("&lt;script&gt;", evil_html)

    def test_winner_first_score_order_and_tba_ref_guard(self):
        # Single-model pick where away team wins must print winner's points first!
        _, headline, _, _, spoken = render_studio_short._build_arena_faceoff_copy(
            [{"modelId": "gemini-helium", "modelLabel": "Gemini Helium", "winnerAbbr": "SEA", "projectedScore": {"away": 24, "home": 13}}],
            "SEA",
            "PHI",
        )
        self.assertIn("PICK: SEA<br>24 – 13", headline)
        self.assertIn("24 to 13", spoken)

        # Home team wins -> home points printed first (fixes "PICK: JAX 16 – 20")
        _, headline2, _, _, spoken2 = render_studio_short._build_arena_faceoff_copy(
            [{"modelId": "gemini-helium", "modelLabel": "Gemini Helium", "winnerAbbr": "JAX", "projectedScore": {"away": 16, "home": 20}}],
            "PIT",
            "JAX",
        )
        self.assertIn("PICK: JAX<br>20 – 16", headline2)
        self.assertIn("20 to 16", spoken2)

        tba_game = _make_sample_game("tba-test", "NE", "KC", tier="national", winner="KC", head_ref="TBA (expected Fri)")
        tba_cut = render_studio_short._build_generic_game_cut("2026-test", 1, tba_game)
        self.assertIn("PENDING CREW", tba_cut.scenes[2].headline)
        self.assertNotIn("TBA", tba_cut.scenes[2].headline)

    def test_week15_tts_pronunciations_and_decimal_zero_fix(self):
        self.assertEqual(tts_pronunciation.apply_tts_pronunciations("Total sits at 47.0 points"), "Total sits at 47 points")
        self.assertEqual(tts_pronunciation.apply_tts_pronunciations("NE at KC, O/U 38.5"), "New England at Kansas City, over under 38.5")
        self.assertEqual(tts_pronunciation.apply_tts_pronunciations("Quinn Ewers and Henry To'oTo'o"), "Quinn Yoo-erz and Henry Toe-oh-toe-oh")
        self.assertEqual(tts_pronunciation.apply_tts_pronunciations("BAL vs PIT, JAX at HOU"), "Baltimore vs Pittsburgh, Jacksonville at Houston")
        self.assertEqual(tts_pronunciation.apply_tts_pronunciations("EPA/play edge"), "E P A per play edge")

    def test_hybrid_omni_cap_on_national_games(self):
        nat_game = _make_sample_game("seahawks-at-eagles", "SEA", "PHI", tier="national", winner="SEA")
        cut = render_studio_short._build_generic_game_cut("2026-week15-test", 1, nat_game)
        omni_slugs = [s.slug for s in cut.scenes if s.motion_video_prompt]
        self.assertEqual(omni_slugs, ["01-hook", "04-freak-play"])
        self.assertEqual(render_studio_short.HYBRID_OMNI_SCENE_SLUGS, frozenset({"01-hook", "04-freak-play"}))

    def test_untiered_slate_does_not_inject_quick_picks_by_default(self):
        untiered = _make_tiered_slate()
        for g in untiered["games"]:
            g.pop("tier", None)
        with tempfile.TemporaryDirectory() as td:
            spath = Path(td) / "untiered.json"
            spath.write_text(json.dumps(untiered), encoding="utf-8")
            cuts = render_studio_short.build_cuts_from_slate(spath)
        self.assertNotIn("quick-picks", cuts)
        # Explicit allow_untiered=True still builds it cleanly
        qp = render_studio_short._build_quick_picks_cut("untiered", untiered, allow_untiered=True)
        self.assertIsNotNone(qp)
        self.assertEqual(len(qp.scenes), 7)


if __name__ == "__main__":
    unittest.main()
