#!/usr/bin/env python3
"""Zero-leakage replay & benchmark harness for NFL Game Scout Prediction Engine v3 vs v2 vs Market Consensus."""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
import math
from pathlib import Path
import re
import statistics
import sys
import tempfile
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = REPO_ROOT / "scripts"
DOCS_DATA_DIR = REPO_ROOT / "docs" / "data"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import arena_cli  # noqa: E402

RULE_1142_RE = re.compile(r"\b(?:rule\s*11-4-2|rule\s*10-2-4|fair-catch\s+free\s+kick|fair\s+catch\s+kick)\b", re.IGNORECASE)
FG_55_RE = re.compile(r"\b(?:5[5-9]|6\d|7\d)(?:\+)?\s*(?:-|\s)?(?:yd|yard)\s*(?:fg|field\s+goal|kick|attempt|make|miss)", re.IGNORECASE)

STRIP_GAME_KEYS = ("result", "predictions", "consensus", "studioNarration", "studioShortUrl")


def _build_replay_game_copy(game: dict[str, Any]) -> dict[str, Any]:
    """Deep-copy a game dict and strip all post-game / prior-prediction fields for zero-leakage replay."""
    copied = json.loads(json.dumps(game))
    for key in STRIP_GAME_KEYS:
        copied.pop(key, None)
    # Required empty list by arena_cli slate schema (zero prior prediction leakage).
    copied["predictions"] = []
    return copied


def _eval_su(proj_away: float, proj_home: float, act_away: int, act_home: int) -> str:
    """Return 'W' (correct SU winner), 'L', or 'T' (tie/push)."""
    act_diff = act_home - act_away
    proj_diff = proj_home - proj_away
    if act_diff == 0:
        return "W" if abs(proj_diff) < 0.01 else "T"
    if abs(proj_diff) < 0.01:
        return "T"
    return "W" if (proj_diff > 0) == (act_diff > 0) else "L"


def _eval_ats_from_score(proj_away: float, proj_home: float, act_away: int, act_home: int, market_spread_home: float | None) -> str | None:
    """Evaluate ATS using projected score margin vs. home-relative Vegas spread (negative = HOME favored)."""
    if market_spread_home is None:
        return None
    # Actual home team covers iff (act_home - act_away) + market_spread_home > 0
    act_cover = (act_home - act_away) + market_spread_home
    proj_cover = (proj_home - proj_away) + market_spread_home
    if abs(act_cover) < 1e-6:
        return "P"
    if abs(proj_cover) < 1e-6:
        return "P"
    return "W" if (proj_cover > 0) == (act_cover > 0) else "L"


def _eval_ou_from_score(proj_away: float, proj_home: float, act_away: int, act_home: int, market_total: float | None) -> str | None:
    if market_total is None:
        return None
    act_tot = act_home + act_away
    proj_tot = proj_home + proj_away
    if abs(act_tot - market_total) < 1e-6:
        return "P"
    if abs(proj_tot - market_total) < 1e-6:
        return "P"
    return "W" if (proj_tot > market_total) == (act_tot > market_total) else "L"


def _pick_is_under(proj_away: float, proj_home: float, market_total: float | None) -> bool | None:
    if market_total is None:
        return None
    tot = proj_home + proj_away
    if abs(tot - market_total) < 1e-6:
        return None
    return tot < market_total


def _score_rubric_deterministic(
    proj_away: float,
    proj_home: float,
    act_away: int,
    act_home: int,
    lines: dict[str, Any],
) -> dict[str, Any]:
    """Deterministic, apples-to-apples 100-pt Arena rubric applied identically to v2, v3, and Market Consensus.

    Uses only projectedScore and verified market lines so neither engine gets prose subjectivity bias.
    Category caps match arena_cli.RUBRIC_CAPS:
      winner (20), scoreMargin (20), spreadTotal (15), winScriptRef (15), orgSentiment (15), surpriseBonus (15).
    """
    m_spread_home = lines.get("marketSpreadHome")
    m_total = lines.get("marketTotal")
    m_err = abs((proj_home - proj_away) - (act_home - act_away))
    t_err = abs((proj_home + proj_away) - (act_home + act_away))

    su = _eval_su(proj_away, proj_home, act_away, act_home)
    ats = _eval_ats_from_score(proj_away, proj_home, act_away, act_home, m_spread_home)
    ou = _eval_ou_from_score(proj_away, proj_home, act_away, act_home, m_total)

    winner_pts = 20 if su == "W" else (10 if su == "T" else 0)
    margin_pts = max(0, min(20, round(20.0 - 0.65 * m_err - 0.35 * t_err)))

    st_pts = 0
    if ats == "W":
        st_pts += 8
    elif ats == "P":
        st_pts += 4
    if ou == "W":
        st_pts += 7
    elif ou == "P":
        st_pts += 3

    # Proxy calibration categories shared identically across v2, v3, and Market Consensus:
    # - winScriptRef (0-15): rewards accurate game-script winner + close margin
    if su == "W":
        ws_pts = 10 + (5 if m_err <= 4 else 3 if m_err <= 7 else 1 if m_err <= 10 else 0)
    elif su == "T":
        ws_pts = 7 + (3 if m_err <= 4 else 1)
    else:
        ws_pts = 5 if ats == "W" else (3 if m_err <= 7 else 1 if m_err <= 14 else 0)
    ws_pts = max(0, min(15, ws_pts))

    # - orgSentiment (0-15): rewards accurate margin & total joint alignment
    os_pts = 0
    if su == "W":
        os_pts += 6
    elif su == "T":
        os_pts += 3
    if ats == "W":
        os_pts += 5
    elif ats == "P":
        os_pts += 2
    if ou == "W":
        os_pts += 4
    elif ou == "P":
        os_pts += 2
    os_pts = max(0, min(15, os_pts))

    # - surpriseBonus (0-15): left 0 in deterministic algo rubric (cannot judge freak-play prose automatically)
    sb_pts = 0

    breakdown = {
        "winner": winner_pts,
        "scoreMargin": margin_pts,
        "spreadTotal": st_pts,
        "winScriptRef": ws_pts,
        "orgSentiment": os_pts,
        "surpriseBonus": sb_pts,
    }
    return {
        "total": sum(breakdown.values()),
        "max": 100,
        "breakdown": breakdown,
        "mErr": round(m_err, 2),
        "tErr": round(t_err, 2),
        "su": su,
        "ats": ats,
        "ou": ou,
    }


def _pearson_r(xs: list[float], ys: list[float]) -> float | None:
    if len(xs) < 2 or len(xs) != len(ys):
        return None
    mx = sum(xs) / len(xs)
    my = sum(ys) / len(ys)
    num = sum((x - mx) * (y - my) for x, y in zip(xs, ys))
    dx = math.sqrt(sum((x - mx) ** 2 for x in xs))
    dy = math.sqrt(sum((y - my) ** 2 for y in ys))
    if dx == 0.0 or dy == 0.0:
        return None
    return round(num / (dx * dy), 4)


def _implied_home_win_prob_from_spread(market_spread_home: float | None) -> float | None:
    """Standard NFL logistic win-prob proxy from home spread (negative spread => home favored)."""
    if market_spread_home is None:
        return None
    # sigma ~= 13.5 pts; P(home win) ~= 1 / (1 + exp(spread_home / 5.7))
    return round(1.0 / (1.0 + math.exp(market_spread_home / 5.7)), 4)


def _brier_component(prob_home: float | None, act_away: int, act_home: int) -> float | None:
    if prob_home is None:
        return None
    y = 1.0 if act_home > act_away else (0.5 if act_home == act_away else 0.0)
    return (float(prob_home) - y) ** 2


def _classify_game_split(game: dict[str, Any], lines: dict[str, Any]) -> str:
    """Return 'chalk' if Vegas favorite won SU outright, else 'chaos'."""
    res = game.get("result") or {}
    act_winner = str(res.get("winnerAbbr") or "").upper()
    fav = lines.get("marketFavAbbr")
    if fav and fav != "PK" and act_winner == fav:
        return "chalk"
    return "chaos"


def _surprise_text(pred: dict[str, Any]) -> str:
    sc = pred.get("surpriseCall") or {}
    if isinstance(sc, dict):
        return f"{sc.get('title', '')} {sc.get('detail', '')}"
    return str(sc)


def _summarize_records(records: list[dict[str, Any]]) -> dict[str, Any]:
    if not records:
        return {"n": 0}
    n = len(records)
    su_w = sum(1 for r in records if r["su"] == "W")
    su_l = sum(1 for r in records if r["su"] == "L")
    su_t = sum(1 for r in records if r["su"] == "T")
    ats_w = sum(1 for r in records if r["ats"] == "W")
    ats_l = sum(1 for r in records if r["ats"] == "L")
    ats_p = sum(1 for r in records if r["ats"] == "P")
    ou_w = sum(1 for r in records if r["ou"] == "W")
    ou_l = sum(1 for r in records if r["ou"] == "L")
    ou_p = sum(1 for r in records if r["ou"] == "P")

    unders = [r["isUnder"] for r in records if r["isUnder"] is not None]
    under_rate = round(sum(1 for u in unders if u) / len(unders), 4) if unders else None

    briers = [r["brier"] for r in records if r["brier"] is not None]
    avg_brier = round(sum(briers) / len(briers), 4) if briers else None

    off_scores = [r["officialScore"] for r in records if r.get("officialScore") is not None]
    th_tokens = [r["thoughtTokens"] for r in records if r.get("thoughtTokens") is not None]
    lats = [r["latencySec"] for r in records if r.get("latencySec") is not None]
    costs = [r["costUsd"] for r in records if r.get("costUsd") is not None]

    proj_margins = [r["projMarginHome"] for r in records]
    mkt_margins = [r["marketMarginHome"] for r in records if r["marketMarginHome"] is not None]
    proj_totals = [r["projTotal"] for r in records]
    mkt_totals = [r["marketTotal"] for r in records if r["marketTotal"] is not None]

    r_m = _pearson_r(proj_margins, mkt_margins) if len(mkt_margins) == n else None
    r_t = _pearson_r(proj_totals, mkt_totals) if len(mkt_totals) == n else None

    return {
        "n": n,
        "su": f"{su_w}-{su_l}-{su_t}",
        "suWinPct": round(su_w / n, 4),
        "ats": f"{ats_w}-{ats_l}-{ats_p}",
        "atsWinPct": round(ats_w / (ats_w + ats_l), 4) if (ats_w + ats_l) > 0 else None,
        "ou": f"{ou_w}-{ou_l}-{ou_p}",
        "ouWinPct": round(ou_w / (ou_w + ou_l), 4) if (ou_w + ou_l) > 0 else None,
        "underRate": under_rate,
        "avgAlgoScore": round(sum(r["algoScore"] for r in records) / n, 2),
        "avgOfficialScore": round(sum(off_scores) / len(off_scores), 2) if off_scores else None,
        "mErr": round(sum(r["mErr"] for r in records) / n, 2),
        "tErr": round(sum(r["tErr"] for r in records) / n, 2),
        "rMarginVegas": r_m,
        "rTotalVegas": r_t,
        "brierScore": avg_brier,
        "rule1142Count": sum(1 for r in records if r.get("hasRule1142")),
        "fg55PlusCount": sum(1 for r in records if r.get("hasFg55Plus")),
        "avgThoughtTokens": round(sum(th_tokens) / len(th_tokens), 1) if th_tokens else None,
        "avgLatencySec": round(sum(lats) / len(lats), 2) if lats else None,
        "totalCostUsd": round(sum(costs), 4) if costs else None,
    }


def _compute_pairwise_diversity(records_by_game: dict[str, list[dict[str, Any]]]) -> dict[str, Any]:
    su_pairs: list[float] = []
    ats_pairs: list[float] = []
    ou_pairs: list[float] = []
    unanimous_su = 0
    total_games = 0
    for _gid, recs in records_by_game.items():
        if len(recs) < 2:
            continue
        total_games += 1
        winners = {r["winnerAbbr"] for r in recs}
        if len(winners) == 1:
            unanimous_su += 1
        for i in range(len(recs)):
            for j in range(i + 1, len(recs)):
                a, b = recs[i], recs[j]
                su_pairs.append(1.0 if a["winnerAbbr"] == b["winnerAbbr"] else 0.0)
                if a["ats"] is not None and b["ats"] is not None:
                    ats_pairs.append(1.0 if a["ats"] == b["ats"] else 0.0)
                if a["ou"] is not None and b["ou"] is not None:
                    ou_pairs.append(1.0 if a["ou"] == b["ou"] else 0.0)
    return {
        "gamesWithMultiModel": total_games,
        "unanimousSuCount": unanimous_su,
        "unanimousSuRate": round(unanimous_su / total_games, 4) if total_games else None,
        "avgPairwiseSu": round(sum(su_pairs) / len(su_pairs), 4) if su_pairs else None,
        "avgPairwiseSpread": round(sum(ats_pairs) / len(ats_pairs), 4) if ats_pairs else None,
        "avgPairwiseTotal": round(sum(ou_pairs) / len(ou_pairs), 4) if ou_pairs else None,
    }


def evaluate_predictions_on_games(
    games_with_results: list[dict[str, Any]],
    preds_by_game_model: dict[str, dict[str, dict[str, Any]]],
    model_ids: list[str] | None = None,
) -> dict[str, Any]:
    """Evaluate a set of predictions (v2 or v3) and Market Consensus on completed games."""
    all_model_records: dict[str, list[dict[str, Any]]] = {}
    records_by_game: dict[str, list[dict[str, Any]]] = {}
    ensemble_records: list[dict[str, Any]] = []
    market_records: list[dict[str, Any]] = []
    split_by_game: dict[str, str] = {}

    for game in games_with_results:
        gid = game["id"]
        res = game["result"]
        act_a = int(res["finalScore"]["away"])
        act_h = int(res["finalScore"]["home"])
        lines = arena_cli.parse_market_lines(game)
        split = _classify_game_split(game, lines)
        split_by_game[gid] = split

        # Market Consensus baseline (expected score anchored to Vegas spread & total)
        if lines["marketSpreadHome"] is not None and lines["marketTotal"] is not None:
            m_margin_h = float(lines["marketMarginHome"])
            m_tot = float(lines["marketTotal"])
            mkt_home = (m_tot + m_margin_h) / 2.0
            mkt_away = (m_tot - m_margin_h) / 2.0
            m_rub = _score_rubric_deterministic(mkt_away, mkt_home, act_a, act_h, lines)
            mkt_prob_h = _implied_home_win_prob_from_spread(lines["marketSpreadHome"])
            # For Market Consensus baseline ATS/OU, evaluate Vegas favorite (SU winner of market margin)
            market_records.append(
                {
                    "gameId": gid,
                    "split": split,
                    "winnerAbbr": lines["marketFavAbbr"],
                    "projMarginHome": m_margin_h,
                    "projTotal": m_tot,
                    "marketMarginHome": m_margin_h,
                    "marketTotal": m_tot,
                    "su": m_rub["su"],
                    "ats": m_rub["ats"],
                    "ou": m_rub["ou"],
                    "isUnder": None,
                    "algoScore": m_rub["total"],
                    "officialScore": None,
                    "mErr": m_rub["mErr"],
                    "tErr": m_rub["tErr"],
                    "brier": _brier_component(mkt_prob_h, act_a, act_h),
                }
            )

        g_preds = preds_by_game_model.get(gid) or {}
        selected_ids = model_ids if model_ids is not None else sorted(g_preds.keys())
        g_recs: list[dict[str, Any]] = []
        for mid in selected_ids:
            pred = g_preds.get(mid)
            if not pred:
                continue
            proj = pred["projectedScore"]
            pa, ph = int(proj["away"]), int(proj["home"])
            rub = _score_rubric_deterministic(pa, ph, act_a, act_h, lines)
            meta = pred.get("modelMeta") or {}
            usage = meta.get("usage") or {}
            sc_text = _surprise_text(pred)
            prob_h = pred.get("winProbHome")
            if prob_h is None and isinstance(pred.get("stage1Prior"), dict):
                prob_h = pred["stage1Prior"].get("winProbHome")
            rec = {
                "gameId": gid,
                "split": split,
                "modelId": mid,
                "winnerAbbr": str(pred["winnerAbbr"]).upper(),
                "projectedScore": {"away": pa, "home": ph},
                "projMarginHome": ph - pa,
                "projTotal": ph + pa,
                "marketMarginHome": lines["marketMarginHome"],
                "marketTotal": lines["marketTotal"],
                "su": rub["su"],
                "ats": rub["ats"],
                "ou": rub["ou"],
                "isUnder": _pick_is_under(pa, ph, lines["marketTotal"]),
                "algoScore": rub["total"],
                "algoBreakdown": rub["breakdown"],
                "officialScore": (pred.get("grade") or {}).get("total") if isinstance(pred.get("grade"), dict) else None,
                "mErr": rub["mErr"],
                "tErr": rub["tErr"],
                "brier": _brier_component(prob_h, act_a, act_h),
                "hasRule1142": bool(RULE_1142_RE.search(sc_text)),
                "hasFg55Plus": bool(FG_55_RE.search(sc_text)),
                "thoughtTokens": usage.get("thoughtTokens"),
                "latencySec": meta.get("latencySec"),
                "costUsd": usage.get("costUsd"),
            }
            all_model_records.setdefault(mid, []).append(rec)
            g_recs.append(rec)
        records_by_game[gid] = g_recs

        # Ensemble average across selected models for this game
        if g_recs:
            avg_pa = sum(r["projectedScore"]["away"] for r in g_recs) / len(g_recs)
            avg_ph = sum(r["projectedScore"]["home"] for r in g_recs) / len(g_recs)
            ens_rub = _score_rubric_deterministic(avg_pa, avg_ph, act_a, act_h, lines)
            briers = [r["brier"] for r in g_recs if r["brier"] is not None]
            avg_b = sum(briers) / len(briers) if briers else None
            off_scores = [r["officialScore"] for r in g_recs if r["officialScore"] is not None]
            ensemble_records.append(
                {
                    "gameId": gid,
                    "split": split,
                    "winnerAbbr": game["home"]["abbr"] if avg_ph > avg_pa else (game["away"]["abbr"] if avg_pa > avg_ph else "TIE"),
                    "projMarginHome": round(avg_ph - avg_pa, 2),
                    "projTotal": round(avg_ph + avg_pa, 2),
                    "marketMarginHome": lines["marketMarginHome"],
                    "marketTotal": lines["marketTotal"],
                    "su": ens_rub["su"],
                    "ats": ens_rub["ats"],
                    "ou": ens_rub["ou"],
                    "isUnder": _pick_is_under(avg_pa, avg_ph, lines["marketTotal"]),
                    "algoScore": ens_rub["total"],
                    "officialScore": round(sum(off_scores) / len(off_scores), 2) if off_scores else None,
                    "mErr": ens_rub["mErr"],
                    "tErr": ens_rub["tErr"],
                    "brier": avg_b,
                    "hasRule1142": any(r["hasRule1142"] for r in g_recs),
                    "hasFg55Plus": any(r["hasFg55Plus"] for r in g_recs),
                    "thoughtTokens": None,
                    "latencySec": None,
                    "costUsd": sum(r["costUsd"] for r in g_recs if r["costUsd"] is not None) or None,
                }
            )

    def _split_summary(recs: list[dict[str, Any]]) -> dict[str, Any]:
        return {
            "overall": _summarize_records(recs),
            "chalk": _summarize_records([r for r in recs if r["split"] == "chalk"]),
            "chaos": _summarize_records([r for r in recs if r["split"] == "chaos"]),
        }

    flat_all = [r for recs in all_model_records.values() for r in recs]
    return {
        "gameSplits": split_by_game,
        "pooled": _split_summary(flat_all),
        "ensemble": _split_summary(ensemble_records),
        "marketConsensus": _split_summary(market_records),
        "perModel": {mid: _split_summary(recs) for mid, recs in sorted(all_model_records.items())},
        "diversity": _compute_pairwise_diversity(records_by_game),
        "gameRecords": records_by_game,
    }


def run_replay_pass(
    slate_path: Path,
    model_specs: list[str],
    game_ids: list[str] | None,
    edge_gate_pts: float,
    total_gate_pts: float,
    timeout_sec: int = 180,
    workers: int = 2,
    pass_label: str = "pass",
) -> dict[str, Any]:
    """Run a strict zero-leakage Engine v3 replay pass into an isolated temp directory."""
    source_slate = json.loads(slate_path.read_text(encoding="utf-8"))
    completed = [g for g in source_slate["games"] if g.get("result")]
    if game_ids:
        wanted = set(game_ids)
        completed = [g for g in completed if g["id"] in wanted]
    if not completed:
        raise ValueError("No completed games matched for replay")

    # Build isolated replay slate with ZERO result/prediction/consensus/narration leakage
    replay_games = [_build_replay_game_copy(g) for g in completed]
    replay_slate_id = f"{source_slate.get('slateId', 'replay')}-v3-{pass_label}"
    replay_slate_id = re.sub(r"[^a-z0-9-]+", "-", replay_slate_id.lower()).strip("-")

    replay_slate = {
        "slateId": replay_slate_id,
        "title": source_slate.get("title", "Replay Slate"),
        "week": source_slate.get("week", "Replay"),
        "updatedAtUtc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "games": replay_games,
    }

    with tempfile.TemporaryDirectory(prefix="nfl_v3_replay_") as tmpdir:
        tmp_data_dir = Path(tmpdir)
        replay_file = tmp_data_dir / f"{replay_slate_id}.json"
        replay_file.write_text(json.dumps(replay_slate, indent=2), encoding="utf-8")

        t0 = datetime.now(timezone.utc)
        summaries = arena_cli.run_models_for_slate(
            slate_id=replay_slate_id,
            model_specs=model_specs,
            timeout_sec=timeout_sec,
            dry_run=False,
            data_dir=tmp_data_dir,
            allow_late=True,
            google_search=False,  # STRICT zero-leakage guarantee
            workers=workers,
            engine="v3",
            edge_gate_pts=edge_gate_pts,
            total_gate_pts=total_gate_pts,
            disable_tools=True,   # STRICT zero-leakage guarantee (--tools "" for claude-cli)
        )
        completed_slate = json.loads(replay_file.read_text(encoding="utf-8"))
        t1 = datetime.now(timezone.utc)

    # Extract v3 predictions by game & modelId
    v3_by_game: dict[str, dict[str, dict[str, Any]]] = {}
    consensus_by_game: dict[str, dict[str, Any] | None] = {}
    for g in completed_slate["games"]:
        gid = g["id"]
        consensus_by_game[gid] = g.get("consensus")
        v3_by_game[gid] = {p["modelId"]: p for p in g.get("predictions", [])}

    # Extract v2 baseline predictions from immutable source slate
    v2_by_game: dict[str, dict[str, dict[str, Any]]] = {}
    for g in completed:
        v2_by_game[g["id"]] = {p["modelId"]: p for p in g.get("predictions", [])}

    failures = [s for s in summaries if "error" in s]
    v3_eval = evaluate_predictions_on_games(completed, v3_by_game)
    v2_eval = evaluate_predictions_on_games(completed, v2_by_game)

    return {
        "passLabel": pass_label,
        "startedAtUtc": t0.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "finishedAtUtc": t1.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "wallSec": round((t1 - t0).total_seconds(), 2),
        "config": {
            "engine": "v3",
            "engineVersion": arena_cli.ENGINE_V3_VERSION,
            "modelSpecs": model_specs,
            "edgeGatePts": edge_gate_pts,
            "totalGatePts": total_gate_pts,
            "googleSearch": False,
            "claudeDisableTools": True,
            "gameIds": [g["id"] for g in completed],
        },
        "failures": failures,
        "v3Metrics": v3_eval,
        "v2BaselineMetrics": v2_eval,
        "v3Consensus": consensus_by_game,
        "rawV3Predictions": v3_by_game,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="NFL Game Scout zero-leakage Engine v3 replay & backtest harness")
    parser.add_argument(
        "--slate-file",
        type=Path,
        default=DOCS_DATA_DIR / "2026-week15-weekend.json",
        help="Path to immutable historical slate JSON (read-only)",
    )
    parser.add_argument(
        "--models",
        required=True,
        help="Comma-separated model specs (<provider>:<model>[@<level>])",
    )
    parser.add_argument(
        "--games",
        default=None,
        help="Optional comma-separated gameIds to replay (default: all completed games in slate)",
    )
    parser.add_argument("--edge-gate", type=float, default=2.0)
    parser.add_argument("--total-gate", type=float, default=2.5)
    parser.add_argument("--timeout", type=int, default=180)
    parser.add_argument("--workers", type=int, default=2)
    parser.add_argument("--pass-label", default="pass1")
    parser.add_argument("--out", required=True, type=Path, help="Output JSON path for benchmark receipt")
    args = parser.parse_args()

    specs = [s.strip() for s in args.models.split(",") if s.strip()]
    game_ids = [g.strip() for g in args.games.split(",") if g.strip()] if args.games else None

    result = run_replay_pass(
        slate_path=args.slate_file.resolve(),
        model_specs=specs,
        game_ids=game_ids,
        edge_gate_pts=args.edge_gate,
        total_gate_pts=args.total_gate,
        timeout_sec=args.timeout,
        workers=args.workers,
        pass_label=args.pass_label,
    )
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    v3_ens = result["v3Metrics"]["ensemble"]["overall"]
    v2_ens = result["v2BaselineMetrics"]["ensemble"]["overall"]
    mkt = result["v3Metrics"]["marketConsensus"]["overall"]
    print(f"OK [{args.pass_label}] wall={result['wallSec']}s failures={len(result['failures'])}")
    print(f"  V3 Ensemble: SU={v3_ens.get('su')} ATS={v3_ens.get('ats')} OU={v3_ens.get('ou')} algo={v3_ens.get('avgAlgoScore')} mErr={v3_ens.get('mErr')} tErr={v3_ens.get('tErr')} brier={v3_ens.get('brierScore')}")
    print(f"  V2 Ensemble: SU={v2_ens.get('su')} ATS={v2_ens.get('ats')} OU={v2_ens.get('ou')} algo={v2_ens.get('avgAlgoScore')} mErr={v2_ens.get('mErr')} tErr={v2_ens.get('tErr')}")
    print(f"  Market Cons: SU={mkt.get('su')} ATS={mkt.get('ats')} OU={mkt.get('ou')} algo={mkt.get('avgAlgoScore')} mErr={mkt.get('mErr')} tErr={mkt.get('tErr')} brier={mkt.get('brierScore')}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
