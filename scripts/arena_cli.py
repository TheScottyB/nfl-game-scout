#!/usr/bin/env python3
"""CLI helper to validate NFL Game Scout slates, generate multi-model prompts, ingest predictions, and grade games."""

from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
import urllib.error
import urllib.parse
import urllib.request

REPO_ROOT = Path(__file__).resolve().parent.parent
DOCS_DATA_DIR = REPO_ROOT / "docs" / "data"

SAFE_ID_RE = re.compile(r"^[a-z0-9-]+$")
HEX_COLOR_RE = re.compile(r"^#[0-9a-fA-F]{6}$")
SHA256_RE = re.compile(r"^[0-9a-f]{64}$")

SUPPORTED_PROVIDERS = {"gemini", "vertex", "claude-cli", "anthropic", "openai"}

PLACEHOLDER_PATTERNS = (
    re.compile(r"<team\b", re.IGNORECASE),
    re.compile(r"<integer>", re.IGNORECASE),
    re.compile(r"<over\s+or\s+under>", re.IGNORECASE),
    re.compile(r"\bthe side you take\b", re.IGNORECASE),
    re.compile(r"\bagainst the listed total\b", re.IGNORECASE),
    re.compile(r"\bagainst the listed spread\b", re.IGNORECASE),
    re.compile(r"\byour own estimate\b", re.IGNORECASE),
    re.compile(r"~\s*n\s*%", re.IGNORECASE),
)

MAX_VALIDATION_RETRIES = 2
VALID_GAME_TIERS = {"national", "regional"}
VALID_CONFIDENCE_TIERS = {"LOCK", "LEAN", "TOSS-UP"}
VALID_THINKING_LEVELS = ("minimal", "low", "medium", "high", "xhigh")
REQUIRED_PRED_TEXT_KEYS = (
    "spreadLean",
    "totalLean",
    "primaryKey",
    "refCall",
    "sentimentEdge",
    "hiddenMismatch",
)

# Example prediction objects shown to models carry placeholders, never sample values:
# a sample score, line or probability gets echoed back as if it were the model's own call.
PROBABILITY_HINT = "~N% — your own estimate"
SPREAD_LEAN_HINT = "<TEAM abbr> <line> — the side you take against the listed spread"
TOTAL_LEAN_HINT = "<Over or Under> <total> — against the listed total"
PLACEHOLDER_NOTE = (
    "Angle-bracket placeholders and N show each field's type only, not a suggested value: "
    "replace every one with your own call. projectedScore.away and projectedScore.home must be JSON integers."
)

RETRYABLE_HTTP_CODES = (429, 500, 502, 503, 504, 529)
RETRY_BACKOFFS_SEC = (2, 5, 10)

RUBRIC_CAPS = {
    "winner": 20,
    "scoreMargin": 20,
    "spreadTotal": 15,
    "winScriptRef": 15,
    "orgSentiment": 15,
    "surpriseBonus": 15,
}

REQUIRED_GAME_KEYS = {
    "id",
    "label",
    "away",
    "home",
    "kickoffUtc",
    "broadcast",
    "venue",
    "odds",
    "weather",
    "injuries",
    "referee",
    "winScripts",
    "sentiment30d",
    "orgChart",
    "predictions",
}


def _is_nonneg_int(val: Any) -> bool:
    return isinstance(val, int) and not isinstance(val, bool) and val >= 0


def _is_https_url(val: Any) -> bool:
    if not isinstance(val, str) or not val.startswith("https://"):
        return False
    parsed = urllib.parse.urlparse(val)
    return parsed.scheme == "https" and bool(parsed.netloc)


def _parse_iso8601(value: Any, context: str) -> None:
    if not isinstance(value, str) or not value:
        raise ValueError(f"{context}: expected non-empty ISO-8601 timestamp, got {value!r}")
    normalized = value[:-1] + "+00:00" if value.endswith("Z") else value
    try:
        datetime.fromisoformat(normalized)
    except ValueError as exc:
        raise ValueError(f"{context}: invalid ISO-8601 timestamp {value!r}") from exc


def _iso_to_datetime(value: str) -> datetime:
    normalized = value[:-1] + "+00:00" if value.endswith("Z") else value
    parsed = datetime.fromisoformat(normalized)
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


def _resolve_slate_path(slate_id: str, data_dir: Path = DOCS_DATA_DIR) -> Path:
    if not isinstance(slate_id, str) or not SAFE_ID_RE.fullmatch(slate_id):
        raise ValueError(f"Unsafe or invalid slate ID: {slate_id!r} (expected ^[a-z0-9-]+$)")
    resolved_dir = data_dir.resolve()
    candidate = (resolved_dir / f"{slate_id}.json").resolve()
    if candidate.parent != resolved_dir:
        raise ValueError(f"Slate path escapes data directory: {candidate}")
    return candidate


def _atomic_write_json(target_path: Path, data: dict[str, Any]) -> None:
    payload = json.dumps(data, indent=2) + "\n"
    fd, tmp_name = tempfile.mkstemp(
        prefix=f".{target_path.stem}_",
        suffix=".tmp",
        dir=str(target_path.parent),
    )
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(payload)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp_path, target_path)
    except Exception:
        tmp_path.unlink(missing_ok=True)
        raise


def validate_slate_dict(
    slate: dict[str, Any],
    source_name: str = "<slate>",
    allow_empty_predictions: bool = False,
) -> list[str]:
    errors: list[str] = []
    try:
        _parse_iso8601(slate.get("updatedAtUtc", ""), f"{source_name}.updatedAtUtc")
    except ValueError as exc:
        errors.append(str(exc))

    slate_short = slate.get("studioShortUrl")
    if slate_short is not None and not _is_https_url(slate_short):
        errors.append(f"{source_name}.studioShortUrl: must be https:// URL, got {slate_short!r}")

    missed_games = slate.get("missedGames")
    if missed_games is not None:
        if not isinstance(missed_games, list):
            errors.append(f"{source_name}.missedGames: must be a list")
        else:
            for idx, mg in enumerate(missed_games):
                if not isinstance(mg, dict):
                    errors.append(f"{source_name}.missedGames[{idx}]: must be an object")
                    continue
                mg_id = mg.get("id", "<unknown>")
                if not isinstance(mg_id, str) or not SAFE_ID_RE.fullmatch(mg_id):
                    errors.append(f"{source_name}.missedGames[{idx}]: id must match ^[a-z0-9-]+$")
                for req_k in ("label", "matchup", "venue", "winnerAbbr", "reasonMissed", "recapSummary"):
                    if not isinstance(mg.get(req_k), str) or not mg[req_k].strip():
                        errors.append(f"{source_name}.missedGames[{mg_id}].{req_k}: must be non-empty string")
                try:
                    _parse_iso8601(mg.get("kickoffUtc", ""), f"{source_name}.missedGames[{mg_id}].kickoffUtc")
                except ValueError as exc:
                    errors.append(str(exc))
                fs = mg.get("finalScore")
                if not isinstance(fs, dict) or not _is_nonneg_int(fs.get("away")) or not _is_nonneg_int(fs.get("home")):
                    errors.append(
                        f"{source_name}.missedGames[{mg_id}].finalScore: expected non-negative integer 'away' and 'home'"
                    )

    games = slate.get("games")
    if not isinstance(games, list) or not games:
        errors.append(f"{source_name}: 'games' must be a non-empty list")
        return errors

    for game in games:
        gid = game.get("id", "<unknown>")
        missing = REQUIRED_GAME_KEYS - set(game.keys())
        if missing:
            errors.append(f"{source_name}:{gid}: missing game keys {sorted(missing)}")
            continue

        if not isinstance(gid, str) or not SAFE_ID_RE.fullmatch(gid):
            errors.append(f"{source_name}:{gid}: game id must match ^[a-z0-9-]+$")

        game_short = game.get("studioShortUrl")
        if game_short is not None and not _is_https_url(game_short):
            errors.append(f"{gid}.studioShortUrl: must be https:// URL, got {game_short!r}")

        for side in ("away", "home"):
            color = game[side].get("color")
            if not isinstance(color, str) or not HEX_COLOR_RE.fullmatch(color):
                errors.append(f"{gid}.{side}.color: invalid hex color {color!r}")

        try:
            _parse_iso8601(game["kickoffUtc"], f"{gid}.kickoffUtc")
        except ValueError as exc:
            errors.append(str(exc))

        sent = game["sentiment30d"]
        for key in ("awayScore", "homeScore"):
            score = sent.get(key)
            if isinstance(score, bool) or not isinstance(score, (int, float)) or not (-5 <= score <= 5):
                errors.append(f"{gid}.sentiment30d.{key}: {score!r} must be between -5 and 5")

        tiers = game["orgChart"].get("tiers", [])
        if len(tiers) != 4:
            errors.append(f"{gid}.orgChart.tiers: expected 4 tiers, found {len(tiers)}")

        div_ctx = game.get("divisionContext")
        if div_ctx is not None:
            if not isinstance(div_ctx, dict) or not isinstance(div_ctx.get("isDivisional"), bool):
                errors.append(f"{gid}.divisionContext: must be an object with boolean 'isDivisional'")
            else:
                for opt_k in ("division", "awayDivRecord", "homeDivRecord", "note"):
                    if opt_k in div_ctx and div_ctx[opt_k] is not None and not isinstance(div_ctx[opt_k], str):
                        errors.append(f"{gid}.divisionContext.{opt_k}: must be a string")

        tier = game.get("tier")
        if tier is not None and tier not in VALID_GAME_TIERS:
            errors.append(f"{gid}.tier: must be one of {sorted(VALID_GAME_TIERS)}, got {tier!r}")

        for opt_ctx_k in ("playoffStakes", "efficiencyEdge", "lineMovement"):
            ctx_val = game.get(opt_ctx_k)
            if ctx_val is not None:
                if isinstance(ctx_val, str):
                    if not ctx_val.strip():
                        errors.append(f"{gid}.{opt_ctx_k}: string must be non-empty")
                elif not isinstance(ctx_val, dict):
                    errors.append(f"{gid}.{opt_ctx_k}: must be a non-empty string or object")

        consensus = game.get("consensus")
        if consensus is not None:
            if not isinstance(consensus, dict):
                errors.append(f"{gid}.consensus: must be an object")
            else:
                if not isinstance(consensus.get("winnerAbbr"), str) or not consensus["winnerAbbr"].strip():
                    errors.append(f"{gid}.consensus.winnerAbbr: must be non-empty string")
                if not isinstance(consensus.get("agreement"), str) or not consensus["agreement"].strip():
                    errors.append(f"{gid}.consensus.agreement: must be non-empty string")
                if not isinstance(consensus.get("isSplit"), bool):
                    errors.append(f"{gid}.consensus.isSplit: must be a boolean")
                avg_s = consensus.get("avgScore")
                if (
                    not isinstance(avg_s, dict)
                    or isinstance(avg_s.get("away"), bool)
                    or isinstance(avg_s.get("home"), bool)
                    or not isinstance(avg_s.get("away"), (int, float))
                    or not isinstance(avg_s.get("home"), (int, float))
                    or avg_s["away"] < 0
                    or avg_s["home"] < 0
                ):
                    errors.append(f"{gid}.consensus.avgScore: expected non-negative numeric 'away' and 'home'")
                if consensus.get("confidenceTier") not in VALID_CONFIDENCE_TIERS:
                    errors.append(
                        f"{gid}.consensus.confidenceTier: must be one of {sorted(VALID_CONFIDENCE_TIERS)}, got {consensus.get('confidenceTier')!r}"
                    )
                top_sc = consensus.get("topSurpriseCall")
                if top_sc is not None and not isinstance(top_sc, (str, dict)):
                    errors.append(f"{gid}.consensus.topSurpriseCall: must be a string, object, or null")

        preds = game.get("predictions", [])
        if not preds and not allow_empty_predictions:
            errors.append(f"{gid}: expected at least 1 prediction entry")
        for pred in preds:
            status = pred.get("status")
            model_id = pred.get("modelId", "<unknown>")
            if not isinstance(model_id, str) or not SAFE_ID_RE.fullmatch(model_id):
                errors.append(f"{gid}.predictions[{model_id}]: modelId must match ^[a-z0-9-]+$")
            if status not in {"locked", "pending", "graded"}:
                errors.append(f"{gid}.predictions[{model_id}]: invalid status {status!r}")

            meta = pred.get("modelMeta")
            if meta is not None:
                if not isinstance(meta, dict):
                    errors.append(f"{gid}.predictions[{model_id}].modelMeta: must be an object")
                else:
                    for req_mk in ("provider", "exactModelId", "harness"):
                        val = meta.get(req_mk)
                        if not isinstance(val, str) or not val.strip():
                            errors.append(
                                f"{gid}.predictions[{model_id}].modelMeta.{req_mk}: must be non-empty string"
                            )
                    if "runAtUtc" in meta and meta["runAtUtc"] is not None:
                        try:
                            _parse_iso8601(meta["runAtUtc"], f"{gid}.{model_id}.modelMeta.runAtUtc")
                        except ValueError as exc:
                            errors.append(str(exc))
                    if "latencySec" in meta and meta["latencySec"] is not None:
                        lat = meta["latencySec"]
                        if isinstance(lat, bool) or not isinstance(lat, (int, float)) or lat < 0:
                            errors.append(f"{gid}.predictions[{model_id}].modelMeta.latencySec: must be >= 0")
                    if "promptSha256" in meta and meta["promptSha256"] is not None:
                        sha = meta["promptSha256"]
                        if not isinstance(sha, str) or not SHA256_RE.fullmatch(sha):
                            errors.append(
                                f"{gid}.predictions[{model_id}].modelMeta.promptSha256: must be 64-char hex"
                            )
                    if "usage" in meta and meta["usage"] is not None and not isinstance(meta["usage"], dict):
                        errors.append(f"{gid}.predictions[{model_id}].modelMeta.usage: must be an object")
                    if "afterKickoff" in meta and not isinstance(meta["afterKickoff"], bool):
                        errors.append(f"{gid}.predictions[{model_id}].modelMeta.afterKickoff: must be a boolean")
                    if "excludeFromStandings" in meta and not isinstance(meta["excludeFromStandings"], bool):
                        errors.append(
                            f"{gid}.predictions[{model_id}].modelMeta.excludeFromStandings: must be a boolean"
                        )
                    if "exclusionReason" in meta and meta["exclusionReason"] is not None:
                        er = meta["exclusionReason"]
                        if not isinstance(er, str) or not er.strip():
                            errors.append(
                                f"{gid}.predictions[{model_id}].modelMeta.exclusionReason: must be non-empty string"
                            )

            receipt = pred.get("receiptUrl")
            if receipt is not None and not _is_https_url(receipt):
                errors.append(f"{gid}.predictions[{model_id}].receiptUrl: must be https:// URL, got {receipt!r}")

            if status in {"locked", "graded"}:
                try:
                    _parse_iso8601(pred.get("publishedAtUtc", ""), f"{gid}.{model_id}.publishedAtUtc")
                except ValueError as exc:
                    errors.append(str(exc))
                sc = pred.get("surpriseCall") or {}
                if not sc.get("title") or not sc.get("detail"):
                    errors.append(f"{gid}.predictions[{model_id}]: locked/graded entry missing surpriseCall title/detail")
                proj = pred.get("projectedScore")
                if (
                    not isinstance(proj, dict)
                    or not _is_nonneg_int(proj.get("away"))
                    or not _is_nonneg_int(proj.get("home"))
                    or not pred.get("winnerAbbr")
                ):
                    errors.append(
                        f"{gid}.predictions[{model_id}]: locked/graded entry requires winnerAbbr and non-negative integer projectedScore"
                    )

            grade = pred.get("grade")
            if grade is not None:
                if not isinstance(grade, dict):
                    errors.append(f"{gid}.predictions[{model_id}].grade: must be an object")
                else:
                    total = grade.get("total")
                    max_pts = grade.get("max")
                    bd = grade.get("breakdown")
                    if (
                        not _is_nonneg_int(total)
                        or not _is_nonneg_int(max_pts)
                        or not isinstance(bd, dict)
                        or not all(_is_nonneg_int(v) for v in bd.values())
                    ):
                        errors.append(f"{gid}.predictions[{model_id}].grade: invalid integer totals or breakdown")
                    elif total != sum(bd.values()) or total > max_pts:
                        errors.append(
                            f"{gid}.predictions[{model_id}].grade: total {total} inconsistent with breakdown sum {sum(bd.values())} and max {max_pts}"
                        )
                    else:
                        for cat, val in bd.items():
                            cap = RUBRIC_CAPS.get(cat)
                            if cap is not None and val > cap:
                                errors.append(
                                    f"{gid}.predictions[{model_id}].grade.breakdown.{cat}: {val} exceeds cap {cap}"
                                )

    return errors


def validate_all(data_dir: Path = DOCS_DATA_DIR) -> list[str]:
    errors: list[str] = []
    resolved_data_dir = data_dir.resolve()
    index_path = resolved_data_dir / "slates.json"
    if not index_path.is_file():
        return [f"Missing slates index: {index_path}"]

    index = json.loads(index_path.read_text(encoding="utf-8"))
    slates = index.get("slates")
    if not isinstance(slates, list) or not slates:
        return ["slates.json must contain a non-empty 'slates' list"]

    for entry in slates:
        rel_file = entry.get("file")
        if not isinstance(rel_file, str) or not rel_file:
            errors.append(f"Slate entry missing 'file': {entry}")
            continue

        slate_path = (resolved_data_dir.parent / rel_file).resolve()
        if resolved_data_dir not in slate_path.parents or slate_path.suffix != ".json":
            errors.append(f"Disallowed slate path outside data dir: {rel_file!r}")
            continue
        if not slate_path.is_file():
            errors.append(f"Missing slate file: {slate_path}")
            continue
        try:
            slate = json.loads(slate_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            errors.append(f"Invalid JSON in {slate_path}: {exc}")
            continue

        errors.extend(validate_slate_dict(slate, slate_path.name))

    return errors


def build_multi_model_prompt(slate_id: str, data_dir: Path = DOCS_DATA_DIR) -> str:
    slate_path = _resolve_slate_path(slate_id, data_dir)
    if not slate_path.is_file():
        raise FileNotFoundError(f"Slate JSON not found: {slate_path}")
    slate = json.loads(slate_path.read_text(encoding="utf-8"))
    lines = [
        f"Use your `nfl-game-scout` skill to run a full, live-verified pregame scouting dossier for EVERY game in **{slate['title']}** ({slate['week']}).",
        "",
        "Matchups:",
    ]
    for idx, g in enumerate(slate["games"], start=1):
        lines.append(
            f"{idx}. `{g['id']}` — **{g['away']['name']} ({g['away']['record']}) at {g['home']['name']} ({g['home']['record']})** "
            f"| {g['label']} | {g['venue']['stadium']} ({g['venue']['city']})"
        )
    lines.extend(
        [
            "",
            "For each game, verify who started last week at QB and current official depth charts/inactives, intra-division record (if divisional), betting lines, weather/altitude physics, kicker career longs, roster ages, assigned referee crew tendencies, last-30-day social media & locker-room sentiment (-5 to +5), full 4-tier GM-to-assistant-position-coach org chart, and one grounded Crazy Surprise Call.",
            "",
            "Then return a JSON array (one object per game) matching this exact schema so I can run `python3 scripts/arena_cli.py ingest`:",
            PLACEHOLDER_NOTE,
            "```json",
            json.dumps(
                [
                    {
                        "gameId": slate["games"][0]["id"],
                        "modelId": "claude-sonnet-5-5",
                        "modelLabel": "Claude Sonnet 5.5",
                        "modelMeta": {
                            "provider": "anthropic",
                            "exactModelId": "claude-sonnet-5-5",
                            "harness": "claude-desktop",
                            "webSearchEnabled": True,
                        },
                        "winnerAbbr": "<TEAM abbr>",
                        "projectedScore": {"away": "<integer>", "home": "<integer>"},
                        "spreadLean": SPREAD_LEAN_HINT,
                        "totalLean": TOTAL_LEAN_HINT,
                        "primaryKey": "One-sentence decisive tactical factor",
                        "refCall": "Assigned Head Ref — expected impact",
                        "sentimentEdge": "AWAY +X vs HOME +Y — contrarian note",
                        "hiddenMismatch": "Specific position/assistant coach duel",
                        "surpriseCall": {
                            "title": "Headline Crazy Surprise Call",
                            "detail": "Exact rule/play mechanic and why tonight's physics/refs/coaches make it live",
                            "ingredients": ["Ingredient 1", "Ingredient 2", "Ingredient 3"],
                            "probability": PROBABILITY_HINT,
                        },
                        "bonusSleeper": {
                            "title": "Secondary sleeper",
                            "detail": "1-sentence sleeper projection",
                            "probability": PROBABILITY_HINT,
                        },
                    }
                ],
                indent=2,
            ),
            "```",
        ]
    )
    return "\n".join(lines)


def _find_placeholder_echoes(obj: Any, path: str = "$") -> list[str]:
    """Return paths and excerpts where model output echoed a prompt placeholder verbatim."""
    hits: list[str] = []
    if isinstance(obj, str):
        for pat in PLACEHOLDER_PATTERNS:
            if pat.search(obj):
                hits.append(f"{path} matched placeholder {pat.pattern!r}: {obj[:80]!r}")
                break
    elif isinstance(obj, dict):
        for key, val in obj.items():
            hits.extend(_find_placeholder_echoes(val, f"{path}.{key}"))
    elif isinstance(obj, list):
        for idx, item in enumerate(obj):
            hits.extend(_find_placeholder_echoes(item, f"{path}[{idx}]"))
    return hits


def _check_score_winner_consistency(
    winner: str,
    proj: dict[str, Any],
    away_abbr: str,
    home_abbr: str,
) -> str | None:
    """Return an error message if winnerAbbr conflicts with projectedScore (ties are allowed)."""
    away_score = proj["away"]
    home_score = proj["home"]
    if away_score > home_score and winner != away_abbr:
        return (
            f"winnerAbbr {winner!r} contradicts projectedScore {away_abbr} {away_score}-{home_score} {home_abbr} "
            f"(expected {away_abbr!r})"
        )
    if home_score > away_score and winner != home_abbr:
        return (
            f"winnerAbbr {winner!r} contradicts projectedScore {away_abbr} {away_score}-{home_score} {home_abbr} "
            f"(expected {home_abbr!r})"
        )
    if away_score == home_score and winner not in {away_abbr, home_abbr, "TIE"}:
        return f"winnerAbbr {winner!r} invalid for tie {away_score}-{home_score}; expected {away_abbr!r}, {home_abbr!r}, or 'TIE'"
    return None


def _validate_prediction_payload(
    pred_obj: dict[str, Any],
    away_abbr: str,
    home_abbr: str,
    exact_model: str,
) -> tuple[str, dict[str, int], dict[str, Any]]:
    """Validate schema, anti-placeholder hygiene, and score/winner consistency for a model prediction."""
    if not isinstance(pred_obj, dict):
        raise ValueError(f"{exact_model} returned non-object payload: {type(pred_obj).__name__}")

    placeholder_hits = _find_placeholder_echoes(pred_obj)
    if placeholder_hits:
        raise ValueError(f"{exact_model} echoed prompt placeholder(s): {'; '.join(placeholder_hits[:4])}")

    proj = pred_obj.get("projectedScore")
    if not isinstance(proj, dict) or not _is_nonneg_int(proj.get("away")) or not _is_nonneg_int(proj.get("home")):
        raise ValueError(f"{exact_model} returned invalid projectedScore: {proj!r}")

    sc = pred_obj.get("surpriseCall")
    if not isinstance(sc, dict) or not str(sc.get("title") or "").strip() or not str(sc.get("detail") or "").strip():
        raise ValueError(f"{exact_model} returned invalid surpriseCall: {sc!r}")

    for req_k in REQUIRED_PRED_TEXT_KEYS:
        val = pred_obj.get(req_k)
        if not isinstance(val, str) or not val.strip():
            raise ValueError(f"{exact_model} returned missing/empty {req_k!r}")

    away_upper = away_abbr.upper()
    home_upper = home_abbr.upper()
    team_abbrs = {away_upper, home_upper}
    winner = str(pred_obj.get("winnerAbbr", "")).strip().upper()
    allowed_winners = team_abbrs | ({"TIE"} if proj["away"] == proj["home"] else set())
    if winner not in allowed_winners:
        raise ValueError(f"{exact_model} returned winnerAbbr {winner!r}; expected one of {sorted(allowed_winners)}")

    consistency_err = _check_score_winner_consistency(winner, proj, away_upper, home_upper)
    if consistency_err:
        raise ValueError(f"{exact_model} returned inconsistent pick: {consistency_err}")

    return winner, {"away": int(proj["away"]), "home": int(proj["home"])}, sc


def compute_game_consensus(game: dict[str, Any]) -> dict[str, Any] | None:
    """Synthesize multi-model consensus from eligible locked/graded predictions on a game."""
    preds = game.get("predictions") or []
    eligible: list[dict[str, Any]] = []
    for pred in preds:
        if pred.get("status") not in {"locked", "graded"}:
            continue
        meta = pred.get("modelMeta")
        if isinstance(meta, dict) and meta.get("excludeFromStandings") is True:
            continue
        winner = str(pred.get("winnerAbbr") or "").strip().upper()
        proj = pred.get("projectedScore")
        if (
            not winner
            or not isinstance(proj, dict)
            or not _is_nonneg_int(proj.get("away"))
            or not _is_nonneg_int(proj.get("home"))
        ):
            continue
        eligible.append(pred)

    if not eligible:
        return None

    total = len(eligible)
    away_abbr = str(game.get("away", {}).get("abbr") or "").upper()
    home_abbr = str(game.get("home", {}).get("abbr") or "").upper()

    avg_away = round(sum(p["projectedScore"]["away"] for p in eligible) / total, 1)
    avg_home = round(sum(p["projectedScore"]["home"] for p in eligible) / total, 1)

    vote_counts: dict[str, int] = {}
    for pred in eligible:
        w = str(pred["winnerAbbr"]).strip().upper()
        vote_counts[w] = vote_counts.get(w, 0) + 1

    def _winner_tiebreak(abbr: str) -> tuple[int, float, int]:
        votes = vote_counts[abbr]
        if abbr == away_abbr:
            margin_for = avg_away - avg_home
            pref = 2
        elif abbr == home_abbr:
            margin_for = avg_home - avg_away
            pref = 1
        else:
            margin_for = 0.0
            pref = 0
        return (votes, margin_for, pref)

    top_winner = max(vote_counts.keys(), key=_winner_tiebreak)
    top_votes = vote_counts[top_winner]
    is_split = top_votes < total
    avg_margin = abs(avg_away - avg_home)

    if total >= 2 and top_votes == total and avg_margin >= 3.0:
        confidence_tier = "LOCK"
    elif top_votes > total / 2:
        confidence_tier = "LEAN"
    else:
        confidence_tier = "TOSS-UP"

    top_surprise: str | None = None
    backing_preds = [p for p in eligible if str(p["winnerAbbr"]).strip().upper() == top_winner]
    for pred in backing_preds + [p for p in eligible if p not in backing_preds]:
        sc = pred.get("surpriseCall")
        if isinstance(sc, dict) and str(sc.get("title") or "").strip():
            top_surprise = str(sc["title"]).strip()
            break

    return {
        "winnerAbbr": top_winner,
        "agreement": f"{top_votes}/{total}",
        "isSplit": is_split,
        "avgScore": {"away": avg_away, "home": avg_home},
        "confidenceTier": confidence_tier,
        "topSurpriseCall": top_surprise,
    }


def ingest_predictions(slate_id: str, input_file: Path, game_id: str | None, data_dir: Path = DOCS_DATA_DIR) -> int:
    slate_path = _resolve_slate_path(slate_id, data_dir)
    if not slate_path.is_file():
        raise FileNotFoundError(f"Slate file not found: {slate_path}")

    slate = json.loads(slate_path.read_text(encoding="utf-8"))
    payload = json.loads(input_file.read_text(encoding="utf-8"))
    items: list[dict[str, Any]] = payload if isinstance(payload, list) else [payload]

    now_utc = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    updated = 0
    games_by_id = {g["id"]: g for g in slate["games"]}

    for item in items:
        target_gid = item.get("gameId") or game_id
        if not target_gid or target_gid not in games_by_id:
            raise ValueError(f"Unknown or missing gameId: {target_gid!r}")
        model_id = item.get("modelId", "")
        if not isinstance(model_id, str) or not SAFE_ID_RE.fullmatch(model_id):
            raise ValueError(f"Invalid modelId {model_id!r}; expected ^[a-z0-9-]+$")

        receipt_url = item.get("receiptUrl") or (
            f"https://github.com/TheScottyB/nfl-game-scout/commits/main/docs/data/{slate_id}.json"
        )
        if not _is_https_url(receipt_url):
            raise ValueError(f"Invalid receiptUrl {receipt_url!r}; must start with https://")

        proj = item.get("projectedScore")
        if not isinstance(proj, dict) or not _is_nonneg_int(proj.get("away")) or not _is_nonneg_int(proj.get("home")):
            raise ValueError(f"Invalid projectedScore {proj!r}; expected non-negative integer 'away' and 'home'")

        game = games_by_id[target_gid]
        away_abbr = str(game["away"]["abbr"]).upper()
        home_abbr = str(game["home"]["abbr"]).upper()
        placeholder_hits = _find_placeholder_echoes(item)
        if placeholder_hits:
            raise ValueError(f"Ingested prediction for {target_gid}/{model_id} echoes placeholder(s): {'; '.join(placeholder_hits[:4])}")
        winner = str(item["winnerAbbr"]).strip().upper()
        consistency_err = _check_score_winner_consistency(winner, proj, away_abbr, home_abbr)
        if consistency_err:
            raise ValueError(f"Ingested prediction for {target_gid}/{model_id} invalid: {consistency_err}")
        entry = {
            "modelId": model_id,
            "modelLabel": item.get("modelLabel", model_id.title()),
            "status": item.get("status", "locked"),
            "publishedAtUtc": item.get("publishedAtUtc") or now_utc,
            "receiptUrl": receipt_url,
            "winnerAbbr": winner,
            "projectedScore": proj,
            "spreadLean": item["spreadLean"],
            "totalLean": item["totalLean"],
            "primaryKey": item["primaryKey"],
            "refCall": item["refCall"],
            "sentimentEdge": item["sentimentEdge"],
            "hiddenMismatch": item["hiddenMismatch"],
            "surpriseCall": item["surpriseCall"],
            "bonusSleeper": item.get("bonusSleeper"),
            "grade": item.get("grade"),
        }
        if item.get("modelMeta") is not None:
            entry["modelMeta"] = item["modelMeta"]
        preds = game["predictions"]
        replaced = False
        for idx, existing in enumerate(preds):
            if existing.get("modelId") == model_id:
                preds[idx] = entry
                replaced = True
                break
        if not replaced:
            preds.append(entry)
        consensus = compute_game_consensus(game)
        if consensus is not None:
            game["consensus"] = consensus
        updated += 1

    slate["updatedAtUtc"] = now_utc

    errors = validate_slate_dict(slate, slate_path.name)
    if errors:
        raise ValueError("Validation failed prior to write:\n" + "\n".join(errors))

    _atomic_write_json(slate_path, slate)
    return updated


def _parse_breakdown(raw: str) -> dict[str, int]:
    expected = ("winner", "scoreMargin", "spreadTotal", "winScriptRef", "orgSentiment", "surpriseBonus")
    parsed: dict[str, int] = {}
    for pair in raw.split(","):
        if "=" not in pair:
            raise ValueError(f"Invalid breakdown item {pair!r}; expected key=int")
        k, v = pair.split("=", 1)
        k = k.strip()
        if k not in expected:
            raise ValueError(f"Unexpected breakdown key {k!r}; expected one of {expected}")
        parsed[k] = int(v.strip())
    if set(parsed.keys()) != set(expected):
        raise ValueError(f"Breakdown must include all 6 keys {expected}; got {tuple(parsed.keys())}")
    return parsed


def grade_prediction(
    slate_id: str,
    game_id: str,
    away_score: int,
    home_score: int,
    summary: str,
    freak_outcome: str,
    model_id: str,
    breakdown: dict[str, int],
    notes: str,
    data_dir: Path = DOCS_DATA_DIR,
) -> int:
    slate_path = _resolve_slate_path(slate_id, data_dir)
    if not slate_path.is_file():
        raise FileNotFoundError(f"Slate file not found: {slate_path}")
    if not SAFE_ID_RE.fullmatch(model_id):
        raise ValueError(f"Invalid modelId: {model_id!r}")
    if not (_is_nonneg_int(away_score) and _is_nonneg_int(home_score)):
        raise ValueError("Scores must be non-negative integers")

    slate = json.loads(slate_path.read_text(encoding="utf-8"))
    games_by_id = {g["id"]: g for g in slate["games"]}
    if game_id not in games_by_id:
        raise ValueError(f"Unknown gameId: {game_id!r}")

    game = games_by_id[game_id]
    if away_score > home_score:
        winner = game["away"]["abbr"]
    elif home_score > away_score:
        winner = game["home"]["abbr"]
    else:
        winner = "TIE"

    game["result"] = {
        "finalScore": {"away": away_score, "home": home_score},
        "winnerAbbr": winner,
        "summary": summary,
        "freakPlayOutcome": freak_outcome,
    }

    target_pred = next((p for p in game["predictions"] if p.get("modelId") == model_id), None)
    if not target_pred:
        raise ValueError(f"Prediction for model {model_id!r} not found in game {game_id!r}")

    total = sum(breakdown.values())
    target_pred["status"] = "graded"
    target_pred["grade"] = {
        "total": total,
        "max": 100,
        "breakdown": breakdown,
        "notes": notes,
    }
    slate["updatedAtUtc"] = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    errors = validate_slate_dict(slate, slate_path.name)
    if errors:
        raise ValueError("Validation failed prior to write:\n" + "\n".join(errors))

    _atomic_write_json(slate_path, slate)
    return total


def _slugify_model_id(exact_model_id: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", exact_model_id.lower()).strip("-")
    if not slug or not SAFE_ID_RE.fullmatch(slug):
        raise ValueError(f"Could not build valid modelId slug from {exact_model_id!r}")
    return slug


def _format_model_label(provider: str, exact_model_id: str) -> str:
    cleaned = re.sub(r"^models/", "", exact_model_id.strip())
    tokens = re.split(r"[-_]+", cleaned)
    out: list[str] = []
    idx = 0
    while idx < len(tokens):
        tok = tokens[idx]
        if not tok:
            idx += 1
            continue
        if tok.isdigit() and idx + 1 < len(tokens) and tokens[idx + 1].isdigit():
            # Keep dotted version pairs like 3.1 / 5.5 together when slugged from 3-1 / 5-5
            if out and out[-1].lower() in {"gemini", "sonnet", "opus", "haiku", "claude", "gpt"}:
                out.append(f"{tok}.{tokens[idx + 1]}")
                idx += 2
                continue
        out.append(tok.upper() if tok.lower() in {"gpt", "o1", "o3", "o4"} else tok.capitalize())
        idx += 1
    label = " ".join(out)
    # Restore dotted version numbers such as Gemini 3.1 Pro Preview
    label = re.sub(r"\b(\d)\.(\d)\b", r"\1.\2", label)
    return label or f"{provider.title()} ({exact_model_id})"


def _parse_model_spec(raw_spec: str) -> tuple[str, str]:
    if ":" not in raw_spec:
        raise ValueError(
            f"Invalid model spec {raw_spec!r}; expected '<provider>:<model>' (providers: {sorted(SUPPORTED_PROVIDERS)})"
        )
    provider, model_name = raw_spec.split(":", 1)
    provider = provider.strip().lower()
    model_name = model_name.strip()
    if provider not in SUPPORTED_PROVIDERS:
        raise ValueError(f"Unsupported provider {provider!r}; expected one of {sorted(SUPPORTED_PROVIDERS)}")
    if not model_name:
        raise ValueError(f"Empty model name in spec {raw_spec!r}")
    return provider, model_name


def _extract_json_object(raw_text: str) -> dict[str, Any]:
    text = raw_text.strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*", "", text)
        text = re.sub(r"\s*```$", "", text).strip()
    try:
        parsed = json.loads(text)
        if isinstance(parsed, dict):
            return parsed
    except json.JSONDecodeError:
        pass

    start = text.find("{")
    end = text.rfind("}")
    if start == -1 or end == -1 or end <= start:
        raise ValueError(f"Model output did not contain a JSON object: {raw_text[:300]!r}")
    parsed = json.loads(text[start : end + 1])
    if not isinstance(parsed, dict):
        raise ValueError(f"Expected JSON object from model, got {type(parsed).__name__}")
    return parsed


def _prediction_schema_hint(game: dict[str, Any]) -> dict[str, Any]:
    return {
        "winnerAbbr": f"{game['away']['abbr']} or {game['home']['abbr']}",
        "projectedScore": {"away": "<integer>", "home": "<integer>"},
        "spreadLean": SPREAD_LEAN_HINT,
        "totalLean": TOTAL_LEAN_HINT,
        "primaryKey": "One-sentence decisive tactical factor grounded in the verified snapshot",
        "refCall": "Assigned Head Ref — specific expected impact on tonight's matchup",
        "sentimentEdge": "AWAY +X vs HOME +Y — contrarian or locker-room takeaway",
        "hiddenMismatch": "Specific Tier 3/4 position or assistant coach duel",
        "surpriseCall": {
            "title": "Headline Crazy Surprise Call",
            "detail": "Exact play/rule mechanic grounded in 3+ verified ingredients",
            "ingredients": ["Ingredient 1", "Ingredient 2", "Ingredient 3"],
            "probability": PROBABILITY_HINT,
        },
        "bonusSleeper": {
            "title": "Secondary sleeper",
            "detail": "1-sentence sleeper projection",
            "probability": PROBABILITY_HINT,
        },
    }


def build_game_prediction_prompt(slate: dict[str, Any], game: dict[str, Any]) -> str:
    snapshot: dict[str, Any] = {
        "slateId": slate.get("slateId"),
        "week": slate.get("week"),
        "gameId": game["id"],
        "label": game["label"],
        "kickoffUtc": game["kickoffUtc"],
        "broadcast": game["broadcast"],
        "away": game["away"],
        "home": game["home"],
        "venue": game["venue"],
        "odds": game["odds"],
        "weather": game["weather"],
        "injuries": game["injuries"],
        "referee": game["referee"],
        "divisionContext": game.get("divisionContext"),
        "winScripts": game["winScripts"],
        "sentiment30d": game["sentiment30d"],
        "orgChart": game["orgChart"],
    }
    for opt_key in ("tier", "playoffStakes", "efficiencyEdge", "lineMovement"):
        if game.get(opt_key) is not None:
            snapshot[opt_key] = game[opt_key]
    schema_hint = _prediction_schema_hint(game)
    return (
        "You are an independent NFL Game Scout analyst competing in the 100-point Multi-Model Arena.\n"
        "All current-season rosters, starting QBs, depth-chart updates, injuries, weather, odds, referee tendencies, "
        "30-day sentiment, and 4-tier coaching org charts are already verified in the JSON snapshot below. "
        "Do NOT call any tools or read any files unless explicitly grounded by the API harness.\n\n"
        "Calibration instructions — weigh ALL of the following factors before locking your projection:\n"
        "1. December playoff stakes, division tiebreakers, clinching/elimination urgency, and rest advantages.\n"
        "2. Efficiency/EPA edges (passing vs. rushing offense/defense, explosive-play rate, red-zone conversion, pressure rate).\n"
        "3. Sharp line movement and key-number crossings (3, 7, 10) vs. public ticket sentiment.\n"
        "4. Weather, wind direction/gusts, playing surface, elevation, and each kicker's realistic range ceiling.\n"
        "5. Official injury reports, inactive starters, QB health/mobility, and backup drop-off.\n"
        "6. Assigned officiating crew flag splits (holding, DPI, roughing, false starts, O/U tendency).\n"
        "7. 30-day locker-room & fanbase sentiment (-5 to +5) for momentum or contrarian fade spots.\n"
        "8. Tier 3/4 position-coach and assistant-coach mismatches (cross-staff scheme familiarity, trench coaching duels).\n\n"
        "Make your own sharpest independent call (winnerAbbr MUST strictly match projectedScore unless tied), "
        "spread/total lean, decisive primaryKey, referee impact, and a grounded Crazy Surprise Call using 3+ verified ingredients.\n\n"
        "VERIFIED MATCHUP SNAPSHOT:\n"
        f"{json.dumps(snapshot, indent=2)}\n\n"
        "Return STRICTLY one raw JSON object (no markdown prose outside JSON) matching this exact structure:\n"
        f"{json.dumps(schema_hint, indent=2)}\n\n"
        f"{PLACEHOLDER_NOTE}\n"
    )


def _post_json_with_retry(
    url: str,
    payload: dict[str, Any],
    headers: dict[str, str],
    timeout_sec: int,
    label: str,
    model: str,
) -> dict[str, Any]:
    """POST a JSON body and return the decoded reply, retrying transient HTTP and network failures."""
    body_bytes = json.dumps(payload).encode("utf-8")
    last_err: Exception | None = None
    for attempt in range(len(RETRY_BACKOFFS_SEC) + 1):
        req = urllib.request.Request(
            url,
            data=body_bytes,
            headers={**headers, "Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=timeout_sec) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            err_text = exc.read().decode("utf-8", errors="replace")[:500]
            exc.close()
            last_err = RuntimeError(f"{label} HTTP {exc.code} for {model}: {err_text}")
            # A zero or spent daily quota does not clear inside a retry window.
            quota_spent = exc.code == 429 and ("limit: 0" in err_text or "requests per day" in err_text)
            if exc.code in RETRYABLE_HTTP_CODES and not quota_spent and attempt < len(RETRY_BACKOFFS_SEC):
                time.sleep(RETRY_BACKOFFS_SEC[attempt])
                continue
            raise last_err from None
        except (urllib.error.URLError, TimeoutError) as exc:
            last_err = RuntimeError(f"{label} network error for {model}: {exc}")
            if attempt < len(RETRY_BACKOFFS_SEC):
                time.sleep(RETRY_BACKOFFS_SEC[attempt])
                continue
            raise last_err from None
    assert last_err is not None
    raise last_err


def _primary_model_usage(model_usage: Any) -> tuple[str | None, dict[str, Any]]:
    """Return the modelUsage entry that wrote the answer: the one with the most output tokens.

    The claude CLI can list a helper model beside the requested one, and key order is not a promise.
    """
    if not isinstance(model_usage, dict):
        return None, {}
    entries = [(key, val) for key, val in model_usage.items() if isinstance(val, dict)]
    if not entries:
        return None, {}

    def _output_tokens(entry: tuple[str, dict[str, Any]]) -> int:
        tokens = entry[1].get("outputTokens")
        return tokens if isinstance(tokens, int) and not isinstance(tokens, bool) else 0

    return max(entries, key=_output_tokens)


def _parse_gemini_generate_content_response(
    body: dict[str, Any],
    model: str,
    label: str = "Gemini API",
) -> tuple[dict[str, Any], str, dict[str, Any]]:
    """Decode a generateContent response from Gemini API or Vertex AI, skipping thought parts."""
    candidates = body.get("candidates") or []
    if not candidates:
        raise RuntimeError(f"{label} returned no candidates for {model}: {body}")
    cand0 = candidates[0]
    parts = cand0.get("content", {}).get("parts", [])
    text_chunks = [p["text"] for p in parts if isinstance(p, dict) and not p.get("thought") and "text" in p]
    if not text_chunks:
        raise RuntimeError(f"{label} returned empty non-thought text parts for {model}")

    parsed = _extract_json_object("\n".join(text_chunks))
    exact_model = str(body.get("modelVersion") or model)
    um = body.get("usageMetadata") or {}
    usage: dict[str, Any] = {
        k: v
        for k, v in (
            ("inputTokens", um.get("promptTokenCount")),
            ("outputTokens", um.get("candidatesTokenCount")),
            ("thoughtTokens", um.get("thoughtsTokenCount")),
            ("totalTokens", um.get("totalTokenCount")),
        )
        if isinstance(v, int)
    }
    gm = cand0.get("groundingMetadata")
    if isinstance(gm, dict):
        queries = gm.get("webSearchQueries")
        if isinstance(queries, list) and queries:
            usage["searchQueries"] = [str(q) for q in queries[:10]]
    return parsed, exact_model, usage


def _build_gemini_payload(
    prompt: str,
    google_search: bool = False,
    thinking_level: str | None = None,
) -> dict[str, Any]:
    gen_cfg: dict[str, Any] = {
        "temperature": 0.35,
        "responseMimeType": "application/json",
    }
    if thinking_level is not None:
        tl = thinking_level.strip().lower()
        if tl not in VALID_THINKING_LEVELS:
            raise ValueError(f"Invalid thinking_level {thinking_level!r}; expected one of {VALID_THINKING_LEVELS}")
        gen_cfg["thinkingConfig"] = {"thinkingLevel": tl}
    payload: dict[str, Any] = {
        "contents": [{"role": "user", "parts": [{"text": prompt}]}],
        "generationConfig": gen_cfg,
    }
    if google_search:
        payload["tools"] = [{"google_search": {}}]
    return payload


def _call_gemini_generate_content(
    model: str,
    prompt: str,
    timeout_sec: int,
    google_search: bool = False,
    thinking_level: str | None = None,
) -> tuple[dict[str, Any], str, dict[str, Any]]:
    api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not api_key:
        raise RuntimeError("GEMINI_API_KEY environment variable is required for gemini:<model>")

    quoted = urllib.parse.quote(model, safe="")
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{quoted}:generateContent"
    payload = _build_gemini_payload(prompt, google_search=google_search, thinking_level=thinking_level)
    try:
        body = _post_json_with_retry(url, payload, {"x-goog-api-key": api_key}, timeout_sec, "Gemini API", model)
    except RuntimeError as exc:
        if "limit: 0" in str(exc):
            raise RuntimeError(
                f"{exc}\nHint: Free-tier GEMINI_API_KEY has limit: 0 for {model}; "
                f"use vertex:{model} with VERTEX_ACCESS_TOKEN and VERTEX_PROJECT."
            ) from None
        raise
    return _parse_gemini_generate_content_response(body, model, label="Gemini API")


def _call_vertex_generate_content(
    model: str,
    prompt: str,
    timeout_sec: int,
    google_search: bool = False,
    thinking_level: str | None = None,
) -> tuple[dict[str, Any], str, dict[str, Any]]:
    token = os.environ.get("VERTEX_ACCESS_TOKEN", "").strip()
    if not token:
        raise RuntimeError("VERTEX_ACCESS_TOKEN environment variable is required for vertex:<model>")
    project = os.environ.get("VERTEX_PROJECT", "").strip()
    if not project:
        raise RuntimeError("VERTEX_PROJECT environment variable is required for vertex:<model>")
    location = os.environ.get("VERTEX_LOCATION", "global").strip() or "global"
    host = "aiplatform.googleapis.com" if location == "global" else f"{location}-aiplatform.googleapis.com"
    quoted = urllib.parse.quote(model, safe="")
    url = f"https://{host}/v1/projects/{project}/locations/{location}/publishers/google/models/{quoted}:generateContent"
    payload = _build_gemini_payload(prompt, google_search=google_search, thinking_level=thinking_level)
    body = _post_json_with_retry(
        url,
        payload,
        {"Authorization": f"Bearer {token}"},
        timeout_sec,
        "Vertex AI",
        model,
    )
    return _parse_gemini_generate_content_response(body, model, label="Vertex AI")


def _call_claude_cli(model: str, prompt: str, timeout_sec: int) -> tuple[dict[str, Any], str, dict[str, Any]]:
    claude_bin = shutil.which("claude")
    if not claude_bin:
        raise RuntimeError("`claude` CLI binary not found on PATH for claude-cli:<model>")

    res = subprocess.run(
        [claude_bin, "-p", "--output-format", "json", "--model", model, "--max-turns", "1"],
        input=prompt,
        capture_output=True,
        text=True,
        timeout=timeout_sec,
        check=False,
    )
    if res.returncode != 0:
        raise RuntimeError(f"claude-cli failed ({res.returncode}): {res.stderr[:400] or res.stdout[:400]}")

    env = json.loads(res.stdout)
    if env.get("is_error"):
        raise RuntimeError(f"claude-cli returned error: {env.get('result')}")

    raw_result = env.get("result")
    if isinstance(raw_result, dict):
        parsed = raw_result
    elif isinstance(raw_result, str) and raw_result.strip():
        parsed = _extract_json_object(raw_result)
    elif isinstance(env.get("structured_output"), dict):
        parsed = env["structured_output"]
    else:
        raise RuntimeError(f"claude-cli envelope missing 'result': {res.stdout[:300]}")

    exact_model = model
    usage: dict[str, Any] = {}
    usage_key, mu = _primary_model_usage(env.get("modelUsage"))
    if usage_key is not None:
        exact_model = str(mu.get("canonicalModel") or usage_key or model)
        for uk in ("inputTokens", "outputTokens", "cacheReadInputTokens", "cacheCreationInputTokens"):
            if isinstance(mu.get(uk), int):
                usage[uk] = mu[uk]
    if isinstance(env.get("total_cost_usd"), (int, float)):
        usage["costUsd"] = round(float(env["total_cost_usd"]), 6)
    return parsed, exact_model, usage


def _call_anthropic_api(model: str, prompt: str, timeout_sec: int) -> tuple[dict[str, Any], str, dict[str, Any]]:
    api_key = os.environ.get("ANTHROPIC_API_KEY", "").strip()
    if not api_key:
        raise RuntimeError("ANTHROPIC_API_KEY environment variable is required for anthropic:<model>")

    payload = {
        "model": model,
        "max_tokens": 2048,
        "temperature": 0.35,
        "messages": [{"role": "user", "content": prompt}],
    }
    body = _post_json_with_retry(
        "https://api.anthropic.com/v1/messages",
        payload,
        {"x-api-key": api_key, "anthropic-version": "2023-06-01"},
        timeout_sec,
        "Anthropic API",
        model,
    )

    chunks = [b["text"] for b in body.get("content", []) if isinstance(b, dict) and b.get("type") == "text"]
    if not chunks:
        raise RuntimeError(f"Anthropic API returned no text content for {model}")
    parsed = _extract_json_object("\n".join(chunks))
    exact_model = str(body.get("model") or model)
    raw_u = body.get("usage") or {}
    usage = {
        k: v
        for k, v in (
            ("inputTokens", raw_u.get("input_tokens")),
            ("outputTokens", raw_u.get("output_tokens")),
        )
        if isinstance(v, int)
    }
    return parsed, exact_model, usage


def _call_openai_api(model: str, prompt: str, timeout_sec: int) -> tuple[dict[str, Any], str, dict[str, Any]]:
    api_key = os.environ.get("OPENAI_API_KEY", "").strip()
    if not api_key:
        raise RuntimeError("OPENAI_API_KEY environment variable is required for openai:<model>")

    payload = {
        "model": model,
        "temperature": 0.35,
        "response_format": {"type": "json_object"},
        "messages": [{"role": "user", "content": prompt}],
    }
    body = _post_json_with_retry(
        "https://api.openai.com/v1/chat/completions",
        payload,
        {"Authorization": f"Bearer {api_key}"},
        timeout_sec,
        "OpenAI API",
        model,
    )

    msg = body["choices"][0]["message"]["content"]
    parsed = _extract_json_object(msg)
    exact_model = str(body.get("model") or model)
    raw_u = body.get("usage") or {}
    usage = {
        k: v
        for k, v in (
            ("inputTokens", raw_u.get("prompt_tokens")),
            ("outputTokens", raw_u.get("completion_tokens")),
            ("totalTokens", raw_u.get("total_tokens")),
        )
        if isinstance(v, int)
    }
    return parsed, exact_model, usage


def _invoke_provider(
    provider: str,
    model: str,
    prompt: str,
    timeout_sec: int,
    google_search: bool = False,
    thinking_level: str | None = None,
) -> tuple[dict[str, Any], str, dict[str, Any], str]:
    if provider == "gemini":
        parsed, exact, usage = _call_gemini_generate_content(
            model, prompt, timeout_sec, google_search=google_search, thinking_level=thinking_level
        )
        return parsed, exact, usage, "arena-cli-gemini-api"
    if provider == "vertex":
        parsed, exact, usage = _call_vertex_generate_content(
            model, prompt, timeout_sec, google_search=google_search, thinking_level=thinking_level
        )
        return parsed, exact, usage, "arena-cli-vertex-ai"
    if provider == "claude-cli":
        parsed, exact, usage = _call_claude_cli(model, prompt, timeout_sec)
        return parsed, exact, usage, "arena-cli-claude-cli"
    if provider == "anthropic":
        parsed, exact, usage = _call_anthropic_api(model, prompt, timeout_sec)
        return parsed, exact, usage, "arena-cli-anthropic-api"
    if provider == "openai":
        parsed, exact, usage = _call_openai_api(model, prompt, timeout_sec)
        return parsed, exact, usage, "arena-cli-openai-api"
    raise ValueError(f"Unsupported provider: {provider!r}")


def run_models_for_slate(
    slate_id: str,
    model_specs: list[str],
    game_id: str | None = None,
    timeout_sec: int = 180,
    dry_run: bool = False,
    data_dir: Path = DOCS_DATA_DIR,
    allow_late: bool = False,
    google_search: bool = False,
    workers: int = 1,
    thinking_level: str | None = None,
) -> list[dict[str, Any]]:
    """Run each model spec against each target game and record the picks that came back.

    Saves atomically after each game completes so long slates never lose progress on transient errors.
    A model that echoes placeholders or contradicts its projectedScore with winnerAbbr is retried
    up to MAX_VALIDATION_RETRIES times with a corrective nudge. A model that fails is reported in the
    returned list (an item with an "error" key) and does not discard the other models' picks. A game
    whose kickoff has passed is refused unless allow_late is set, and then its picks are marked
    modelMeta.afterKickoff.
    """
    slate_path = _resolve_slate_path(slate_id, data_dir)
    if not slate_path.is_file():
        raise FileNotFoundError(f"Slate file not found: {slate_path}")
    if not model_specs:
        raise ValueError("At least one --models spec (<provider>:<model>) is required")
    if workers < 1:
        raise ValueError(f"--workers must be >= 1, got {workers}")
    norm_thinking: str | None = None
    if thinking_level is not None:
        norm_thinking = thinking_level.strip().lower()
        if norm_thinking not in VALID_THINKING_LEVELS:
            raise ValueError(f"--thinking-level must be one of {VALID_THINKING_LEVELS}, got {thinking_level!r}")

    parsed_specs = [_parse_model_spec(s) for s in model_specs]
    slate = json.loads(slate_path.read_text(encoding="utf-8"))
    target_games = slate.get("games", [])
    if game_id:
        target_games = [g for g in target_games if g.get("id") == game_id]
        if not target_games:
            raise ValueError(f"Unknown gameId {game_id!r} in slate {slate_id!r}")

    summaries: list[dict[str, Any]] = []
    if dry_run:
        for game in target_games:
            prompt = build_game_prediction_prompt(slate, game)
            sha = hashlib.sha256(prompt.encode("utf-8")).hexdigest()
            for provider, model_name in parsed_specs:
                summaries.append(
                    {
                        "gameId": game["id"],
                        "provider": provider,
                        "requestedModel": model_name,
                        "modelId": _slugify_model_id(model_name),
                        "promptSha256": sha,
                        "googleSearch": bool(google_search and provider in {"gemini", "vertex"}),
                        "dryRun": True,
                    }
                )
        return summaries

    now_dt = datetime.now(timezone.utc)
    started_ids = {g["id"] for g in target_games if _iso_to_datetime(g["kickoffUtc"]) <= now_dt}
    if started_ids and not allow_late:
        raise ValueError(
            f"Kickoff has passed for {sorted(started_ids)} in slate {slate_id!r}: a pick made now is not a pre-game pick. "
            "Use --game for a game still ahead, or --allow-late to record it marked afterKickoff."
        )

    checkpoint_lock = threading.Lock()
    game_order = {g["id"]: idx for idx, g in enumerate(target_games)}
    results_by_game: dict[str, tuple[list[dict[str, Any]], list[dict[str, Any]]]] = {}

    def _run_game(game: dict[str, Any]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
        prompt = build_game_prediction_prompt(slate, game)
        prompt_sha = hashlib.sha256(prompt.encode("utf-8")).hexdigest()
        away_abbr = str(game["away"]["abbr"]).upper()
        home_abbr = str(game["home"]["abbr"]).upper()
        after_kickoff = game["id"] in started_ids

        def _run_one(spec: tuple[str, str]) -> dict[str, Any]:
            provider, req_model = spec
            use_search = bool(google_search and provider in {"gemini", "vertex"})
            current_prompt = prompt
            last_validation_err: ValueError | None = None
            t0 = time.monotonic()

            for attempt in range(MAX_VALIDATION_RETRIES + 1):
                invoke_kwargs: dict[str, Any] = {}
                if use_search:
                    invoke_kwargs["google_search"] = True
                if norm_thinking is not None and provider in {"gemini", "vertex"}:
                    invoke_kwargs["thinking_level"] = norm_thinking
                pred_obj, exact_model, usage, harness = _invoke_provider(
                    provider, req_model, current_prompt, timeout_sec, **invoke_kwargs
                )
                try:
                    winner, proj_clean, sc = _validate_prediction_payload(pred_obj, away_abbr, home_abbr, exact_model)
                    break
                except ValueError as exc:
                    last_validation_err = exc
                    if attempt >= MAX_VALIDATION_RETRIES:
                        raise
                    current_prompt = (
                        f"{prompt}\n\n"
                        f"CORRECTION REQUIRED (attempt {attempt + 2} of {MAX_VALIDATION_RETRIES + 1}): "
                        f"Your previous JSON was rejected: {exc}\n"
                        "Replace every placeholder with your own real prediction and ensure winnerAbbr strictly matches "
                        f"projectedScore ({away_abbr} vs {home_abbr}, or TIE if equal). Return ONLY one raw JSON object."
                    )
            else:
                assert last_validation_err is not None
                raise last_validation_err

            latency = round(time.monotonic() - t0, 2)
            run_utc = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
            model_id = _slugify_model_id(exact_model)
            model_label = _format_model_label(provider, exact_model)

            meta: dict[str, Any] = {
                "provider": "anthropic" if provider == "claude-cli" else provider,
                "requestedModel": req_model,
                "exactModelId": exact_model,
                "harness": harness,
                "webSearchEnabled": use_search,
                "promptSha256": prompt_sha,
                "runAtUtc": run_utc,
                "latencySec": latency,
                "usage": usage,
            }
            if norm_thinking is not None and provider in {"gemini", "vertex"}:
                meta["thinkingLevel"] = norm_thinking
            if after_kickoff:
                meta["afterKickoff"] = True

            return {
                "modelId": model_id,
                "modelLabel": model_label,
                "modelMeta": meta,
                "status": "locked",
                "publishedAtUtc": run_utc,
                "receiptUrl": f"https://github.com/TheScottyB/nfl-game-scout/commits/main/docs/data/{slate_id}.json",
                "winnerAbbr": winner,
                "projectedScore": proj_clean,
                "spreadLean": str(pred_obj["spreadLean"]),
                "totalLean": str(pred_obj["totalLean"]),
                "primaryKey": str(pred_obj["primaryKey"]),
                "refCall": str(pred_obj["refCall"]),
                "sentimentEdge": str(pred_obj["sentimentEdge"]),
                "hiddenMismatch": str(pred_obj["hiddenMismatch"]),
                "surpriseCall": sc,
                "bonusSleeper": pred_obj.get("bonusSleeper"),
                "grade": None,
            }

        entries: list[dict[str, Any]] = []
        game_failures: list[dict[str, Any]] = []
        with ThreadPoolExecutor(max_workers=min(4, len(parsed_specs))) as pool:
            futs = [(spec, pool.submit(_run_one, spec)) for spec in parsed_specs]
            for (provider, req_model), fut in futs:
                try:
                    entries.append(fut.result())
                except Exception as exc:  # noqa: BLE001 - one model failing must not discard the others' picks
                    game_failures.append(
                        {
                            "gameId": game["id"],
                            "provider": provider,
                            "requestedModel": req_model,
                            "error": f"{type(exc).__name__}: {exc}"[:600],
                        }
                    )

        game_summaries: list[dict[str, Any]] = []
        if entries:
            with checkpoint_lock:
                preds = game.setdefault("predictions", [])
                for entry in entries:
                    replaced = False
                    for idx, existing in enumerate(preds):
                        if existing.get("modelId") == entry["modelId"]:
                            preds[idx] = entry
                            replaced = True
                            break
                    if not replaced:
                        preds.append(entry)
                    game_summaries.append(
                        {
                            "gameId": game["id"],
                            "modelId": entry["modelId"],
                            "modelLabel": entry["modelLabel"],
                            "exactModelId": entry["modelMeta"]["exactModelId"],
                            "winnerAbbr": entry["winnerAbbr"],
                            "projectedScore": entry["projectedScore"],
                            "latencySec": entry["modelMeta"]["latencySec"],
                            "promptSha256": prompt_sha,
                        }
                    )
                consensus = compute_game_consensus(game)
                if consensus is not None:
                    game["consensus"] = consensus
                slate["updatedAtUtc"] = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
                errors = validate_slate_dict(slate, slate_path.name, allow_empty_predictions=True)
                if errors:
                    raise ValueError("Validation failed prior to checkpoint write:\n" + "\n".join(errors))
                _atomic_write_json(slate_path, slate)
        return game_summaries, game_failures

    if workers == 1 or len(target_games) == 1:
        for game in target_games:
            results_by_game[game["id"]] = _run_game(game)
    else:
        with ThreadPoolExecutor(max_workers=min(workers, len(target_games))) as game_pool:
            future_map = {game_pool.submit(_run_game, g): g["id"] for g in target_games}
            for fut in as_completed(future_map):
                gid = future_map[fut]
                results_by_game[gid] = fut.result()

    ordered_ids = sorted(results_by_game.keys(), key=lambda gid: game_order[gid])
    failures: list[dict[str, Any]] = []
    for gid in ordered_ids:
        g_sums, g_fails = results_by_game[gid]
        summaries.extend(g_sums)
        failures.extend(g_fails)
    return summaries + failures


def main() -> int:
    parser = argparse.ArgumentParser(description="NFL Game Scout Arena CLI")
    sub = parser.add_subparsers(dest="cmd", required=True)

    sub.add_parser("validate", help="Validate all slate JSON files under docs/data")

    p_prompt = sub.add_parser("prompt", help="Print ready-to-paste multi-model prompt for a slate")
    p_prompt.add_argument("--slate", default="2026-black-friday")

    p_run = sub.add_parser("run", help="Run multiple AI models against a slate and record exact model provenance")
    p_run.add_argument("--slate", required=True)
    p_run.add_argument(
        "--models",
        required=True,
        help="Comma-separated <provider>:<model> specs (e.g. gemini:gemini-helium,vertex:gemini-4-neon,vertex:gemini-4-carbon,claude-cli:opus)",
    )
    p_run.add_argument("--game", default=None, help="Optional single gameId to run")
    p_run.add_argument("--timeout", type=int, default=180, help="Per-model request timeout in seconds")
    p_run.add_argument("--workers", type=int, default=1, help="Number of games to evaluate in parallel (checkpointed atomically)")
    p_run.add_argument(
        "--thinking-level",
        choices=VALID_THINKING_LEVELS,
        default=None,
        help="Optional Gemini 4 / Gemini Helium thinking level (minimal|low|medium|high|xhigh)",
    )
    p_run.add_argument(
        "--google-search",
        action="store_true",
        help="Enable Google Search grounding tool (tools: [{\"google_search\": {}}]) for gemini:/vertex: providers",
    )
    p_run.add_argument("--dry-run", action="store_true", help="Print resolved specs and promptSha256 without calling APIs")
    p_run.add_argument(
        "--allow-late",
        action="store_true",
        help="Run a game whose kickoff has passed; its picks are recorded with modelMeta.afterKickoff",
    )

    p_ingest = sub.add_parser("ingest", help="Ingest a model prediction JSON object or list into a slate")
    p_ingest.add_argument("--slate", required=True)
    p_ingest.add_argument("--file", required=True, type=Path)
    p_ingest.add_argument("--game", default=None, help="Optional gameId if ingesting a single object without gameId")

    p_grade = sub.add_parser("grade", help="Record final score and 100-point rubric grade for a model prediction")
    p_grade.add_argument("--slate", required=True)
    p_grade.add_argument("--game", required=True)
    p_grade.add_argument("--away-score", required=True, type=int)
    p_grade.add_argument("--home-score", required=True, type=int)
    p_grade.add_argument("--summary", required=True)
    p_grade.add_argument("--freak-outcome", required=True)
    p_grade.add_argument("--model", required=True)
    p_grade.add_argument(
        "--breakdown",
        required=True,
        help="Comma-separated rubric scores: winner=N,scoreMargin=N,spreadTotal=N,winScriptRef=N,orgSentiment=N,surpriseBonus=N",
    )
    p_grade.add_argument("--notes", required=True)

    args = parser.parse_args()
    if args.cmd == "validate":
        errors = validate_all()
        if errors:
            for err in errors:
                print(f"ERROR: {err}", file=sys.stderr)
            return 1
        print("OK: All NFL Game Scout slates validated cleanly.")
        return 0

    if args.cmd == "prompt":
        print(build_multi_model_prompt(args.slate))
        return 0

    if args.cmd == "run":
        specs = [s.strip() for s in args.models.split(",") if s.strip()]
        summaries = run_models_for_slate(
            slate_id=args.slate,
            model_specs=specs,
            game_id=args.game,
            timeout_sec=args.timeout,
            dry_run=args.dry_run,
            allow_late=args.allow_late,
            google_search=args.google_search,
            workers=args.workers,
            thinking_level=args.thinking_level,
        )
        print(json.dumps(summaries, indent=2))
        failed = [s for s in summaries if "error" in s]
        if failed:
            print(f"ERROR: {len(failed)} model run(s) failed; the rest were recorded.", file=sys.stderr)
            return 1
        return 0

    if args.cmd == "ingest":
        count = ingest_predictions(args.slate, args.file, args.game)
        print(f"OK: Ingested {count} prediction(s) into {args.slate} and validated cleanly.")
        return 0

    if args.cmd == "grade":
        bd = _parse_breakdown(args.breakdown)
        total = grade_prediction(
            slate_id=args.slate,
            game_id=args.game,
            away_score=args.away_score,
            home_score=args.home_score,
            summary=args.summary,
            freak_outcome=args.freak_outcome,
            model_id=args.model,
            breakdown=bd,
            notes=args.notes,
        )
        print(f"OK: Graded {args.model} on {args.game}: {total}/100.")
        return 0

    return 1


if __name__ == "__main__":
    raise SystemExit(main())
