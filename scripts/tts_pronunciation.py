#!/usr/bin/env python3
"""Shared TTS pronunciation lexicon & shorthand normalization helper for NFL Game Scout Shorts."""

from __future__ import annotations

from functools import lru_cache
import json
from pathlib import Path
import re

DEFAULT_LEXICON_PATH = Path(__file__).resolve().parent / "tts_pronunciations.json"

_TEAM_ABBR_SPEECH: dict[str, str] = {
    "SEA": "Seattle",
    "SF": "San Francisco",
    "LV": "Las Vegas",
    "CLE": "Cleveland",
    "CAR": "Carolina",
    "TB": "Tampa Bay",
    "DEN": "Denver",
    "PIT": "Pittsburgh",
    "CHI": "Chicago",
    "DET": "Detroit",
    "PHI": "Philadelphia",
    "DAL": "Dallas",
    "KC": "Kansas City",
    "BUF": "Buffalo",
    "GB": "Green Bay",
    "LAR": "the Rams",
    "LAC": "the Chargers",
    "MIN": "Minnesota",
    "CIN": "Cincinnati",
    "WAS": "Washington",
    "NE": "New England",
    "NYG": "the Giants",
    "NYJ": "the Jets",
    "BAL": "Baltimore",
    "IND": "Indianapolis",
    "HOU": "Houston",
    "JAX": "Jacksonville",
    "TEN": "Tennessee",
    "MIA": "Miami",
    "ATL": "Atlanta",
    "ARI": "Arizona",
}

_POSITION_ABBR_SPEECH: dict[str, str] = {
    "DL": "defensive line",
    "OL": "offensive line",
    "RT": "right tackle",
    "LG": "left guard",
    "LT": "left tackle",
    "RG": "right guard",
    "CB": "cornerback",
    "WR": "wide receiver",
    "TE": "tight end",
    "LB": "linebacker",
    "DBs": "defensive backs",
    "DTs": "defensive tackles",
}

_TEAM_ABBR_RE = re.compile(
    r"(?<!\w)(?:" + "|".join(re.escape(k) for k in sorted(_TEAM_ABBR_SPEECH, key=len, reverse=True)) + r")(?!\w)"
)
_POSITION_ABBR_RE = re.compile(
    r"(?<!\w)(?:" + "|".join(re.escape(k) for k in sorted(_POSITION_ABBR_SPEECH, key=len, reverse=True)) + r")(?!\w)"
)


def normalize_tts_shorthand(text: str) -> str:
    """Expand scoreboard/scouting abbreviations and weather units into natural spoken English."""
    if not text:
        return text
    out = text
    # Weather & numeric shorthand (prevents 'Mid-60s°F' -> 'mid negative 60s', '/gm' -> 'G M', '~18' -> 'tilde 18')
    out = re.sub(r"\b[Mm]id-(\d0s)°?F?\b", r"mid \1 Fahrenheit", out)
    out = re.sub(r"(\d+)\s*-\s*(\d+)\s*°F\b", r"\1 to \2 degrees Fahrenheit", out)
    out = re.sub(r"(\d+)\s*°F\b", r"\1 degrees Fahrenheit", out)
    out = re.sub(r"(\d+)\s*-\s*(\d+)\s*mph\b", r"\1 to \2 miles per hour", out, flags=re.IGNORECASE)
    out = re.sub(r"\bmph\b", "miles per hour", out, flags=re.IGNORECASE)
    out = re.sub(r"/gm\b", " per game", out, flags=re.IGNORECASE)
    out = re.sub(r"\bO/U\b", "over under", out)
    out = re.sub(r"\bEPA/play\b", "E P A per play", out, flags=re.IGNORECASE)
    out = re.sub(r"\bS/SW\b", "south-southwest", out)
    out = re.sub(r"\bW/SW\b", "west-southwest", out)
    out = re.sub(r"~(?=\d)", "about ", out)
    # Numeric ranges ("12.8-18.1", "13–15") read as "12.8 to 18.1", never "12.8 18.1" or "12.18.1".
    out = re.sub(r"(?<![\w.])(\d+(?:\.\d+)?)\s*[-–—]\s*(\d+(?:\.\d+)?)(?![\w.])", r"\1 to \2", out)
    # Whole-number decimals ("47.0") read as "47", never "forty-seven and zero".
    out = re.sub(r"(?<![\d.])(\d+)\.0(?![\d])", r"\1", out)
    # Slashes are never spoken as "slash": "rain/drizzle" -> "rain and drizzle", "12.1 / 17.4" -> "12.1, 17.4".
    out = re.sub(r"(?<=[A-Za-z.])\s*/\s*(?=[A-Za-z])", " and ", out)
    out = re.sub(r"\s*/\s*", ", ", out)

    # Multi-word coaching titles before single-token position expansions
    out = re.sub(r"\bSr\.?\s+Def\.?\s+Asst\.?(?!\w)", "Senior Defensive Assistant", out)
    out = re.sub(r"\bDef\.?\s+Pass\s+Coord\.?(?!\w)", "Defensive Pass Coordinator", out)
    out = re.sub(r"\bPass\s+Coord\.?(?!\w)", "Pass Coordinator", out)
    out = re.sub(r"\bAsst\.?\s+OL\b", "Assistant Offensive Line", out)
    out = re.sub(r"\bAsst\.?\s+DL\b", "Assistant Defensive Line", out)
    out = re.sub(r"\bvs\.\s*", "versus ", out, flags=re.IGNORECASE)
    out = re.sub(r"\bS\s+(?=[A-Z][a-z]+)", "Safety ", out)

    # Case-sensitive team & position abbreviations (avoids corrupting lowercase 'car' or 'sea')
    out = _POSITION_ABBR_RE.sub(lambda m: _POSITION_ABBR_SPEECH[m.group(0)], out)
    out = _TEAM_ABBR_RE.sub(lambda m: _TEAM_ABBR_SPEECH[m.group(0)], out)
    return out


@lru_cache(maxsize=4)
def _load_cached_lexicon(resolved_path: Path) -> dict[str, str]:
    raw = json.loads(resolved_path.read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        raise ValueError(f"Expected JSON object in pronunciation lexicon: {resolved_path}")
    return {str(k): str(v) for k, v in raw.items()}


def load_pronunciations(path: Path = DEFAULT_LEXICON_PATH) -> dict[str, str]:
    """Load the written-to-phonetic TTS pronunciation lexicon from JSON."""
    return dict(_load_cached_lexicon(path.resolve()))


def _compile_lexicon(lexicon: dict[str, str]) -> tuple[re.Pattern[str] | None, dict[str, str]]:
    if not lexicon:
        return None, {}
    # Longest terms first so multi-word or longer substrings match before shorter ones.
    sorted_terms = sorted(lexicon.keys(), key=len, reverse=True)
    escaped = "|".join(re.escape(term) for term in sorted_terms)
    pattern = re.compile(rf"(?<!\w)(?:{escaped})(?!\w)", re.IGNORECASE)
    lower_map = {term.lower(): replacement for term, replacement in lexicon.items()}
    return pattern, lower_map


def apply_tts_pronunciations(text: str, lexicon: dict[str, str] | None = None) -> str:
    """Normalize shorthand and rewrite known tricky proper nouns for spoken TTS only."""
    if not text:
        return text
    normalized = normalize_tts_shorthand(text)
    active_lexicon = load_pronunciations() if lexicon is None else lexicon
    pattern, lower_map = _compile_lexicon(active_lexicon)
    if pattern is None:
        return normalized
    return pattern.sub(lambda match: lower_map[match.group(0).lower()], normalized)
