from fastapi import FastAPI, Query
from datetime import datetime, timedelta
from typing import List, Optional, Dict, Any
import httpx
from dateutil import parser as date_parser
import os

app = FastAPI(
    title="Hackeroos Insights API",
    description="MCP-style API to power Pika-Bot AI with hackathon intelligence",
    version="1.0.0",
)

# GitHub JSON with merged hackathons (updated by GH Actions)
HACKATHONS_JSON_URL = os.getenv(
    "HACKATHONS_JSON_URL",
    "https://raw.githubusercontent.com/aadarsh1282/pika-bot/main/data/hackathons.json",
)

_CACHE: List[Dict[str, Any]] = []
_CACHE_TIME: Optional[datetime] = None
CACHE_TTL_SECONDS = 600  # 10 minutes


async def _load_from_github() -> List[Dict[str, Any]]:
    async with httpx.AsyncClient(timeout=20) as client:
        resp = await client.get(HACKATHONS_JSON_URL)
        resp.raise_for_status()
        data = resp.json()
    if not isinstance(data, list):
        raise ValueError("hackathons.json must be a list")
    return data


async def _get_all(force_reload: bool = False) -> List[Dict[str, Any]]:
    global _CACHE, _CACHE_TIME
    now = datetime.utcnow()
    if (
        not force_reload
        and _CACHE
        and _CACHE_TIME
        and (now - _CACHE_TIME).total_seconds() < CACHE_TTL_SECONDS
    ):
        return _CACHE

    hacks = await _load_from_github()
    _CACHE = hacks
    _CACHE_TIME = now
    return hacks


def _parse_dt(value: Optional[str]) -> Optional[datetime]:
    if not value:
        return None
    try:
        return date_parser.parse(value)
    except Exception:
        return None


@app.get("/health")
async def health():
    return {
        "status": "ok",
        "source": "hackeroos-insights-api",
        "last_refresh": _CACHE_TIME,
    }


@app.get("/hackathons/upcoming")
async def upcoming(
    days: int = Query(30, ge=1, le=365),
    tag: Optional[str] = None,
    mode: Optional[str] = None,      # "online", "in-person", "hybrid"
    location: Optional[str] = None,  # e.g. "Australia"
    limit: int = Query(20, ge=1, le=100),
):
    hacks = await _get_all()
    now = datetime.utcnow()
    end = now + timedelta(days=days)

    results = []
    for h in hacks:
        sd = _parse_dt(h.get("startDate") or h.get("start_date"))
        if not sd or not (now <= sd <= end):
            continue

        if tag:
            tags = [t.lower() for t in (h.get("tags") or [])]
            if not any(tag.lower() in t for t in tags):
                continue

        if mode:
            if (h.get("mode") or "").lower() != mode.lower():
                continue

        if location:
            if location.lower() not in (h.get("location") or "").lower():
                continue

        results.append(h)

    results.sort(key=lambda x: _parse_dt(x.get("startDate") or x.get("start_date")) or datetime.max)
    return results[:limit]


@app.get("/hackathons/stats")
async def stats():
    hacks = await _get_all()
    now = datetime.utcnow()
    week_end = now + timedelta(days=7)

    total = len(hacks)
    upcoming = 0
    this_week = 0
    by_mode: Dict[str, int] = {}
    by_tag: Dict[str, int] = {}

    for h in hacks:
        sd = _parse_dt(h.get("startDate") or h.get("start_date"))
        mode = (h.get("mode") or "unknown").lower()
        by_mode[mode] = by_mode.get(mode, 0) + 1

        for t in (h.get("tags") or []):
            tl = t.lower()
            by_tag[tl] = by_tag.get(tl, 0) + 1

        if sd and sd >= now:
            upcoming += 1
            if sd <= week_end:
                this_week += 1

    return {
        "total": total,
        "upcoming": upcoming,
        "this_week": this_week,
        "by_mode": by_mode,
        "by_tag": by_tag,
        "as_of": now.isoformat() + "Z",
    }
