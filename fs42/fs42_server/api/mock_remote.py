"""
Mock Remote Station – serves mock /inventory and /schedule endpoints
so that network station features can be tested without an external deployment.

Access via: /mock-remote/{station_id}/inventory  and  /mock-remote/{station_id}/schedule
"""
from fastapi import APIRouter
from datetime import datetime, timezone, timedelta
from typing import Optional

router = APIRouter(prefix="/mock-remote", tags=["mock-remote"])

# ─── Static mock data ────────────────────────────────────────────────────────

MOCK_INVENTORY = [
    {
        "content_id": "mock-001",
        "title": "Test Broadcast Episode 1",
        "duration_seconds": 1800,
        "magnet_uri": "magnet:?xt=urn:btih:AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA&dn=test-ep1.mp4",
        "infohash": "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA",
        "file_index": 0,
        "tags": ["demo", "test"],
    },
    {
        "content_id": "mock-002",
        "title": "Test Broadcast Episode 2",
        "duration_seconds": 1800,
        "magnet_uri": "magnet:?xt=urn:btih:BBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBB&dn=test-ep2.mp4",
        "infohash": "BBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBB",
        "file_index": 0,
        "tags": ["demo", "test"],
    },
]


def _current_block(station_id: str) -> dict:
    """Return a schedule block that started at the last 30-minute boundary."""
    now = datetime.now(timezone.utc)
    slot_start = now.replace(minute=(now.minute // 30) * 30, second=0, microsecond=0)
    slot_end = slot_start + timedelta(minutes=30)
    item = MOCK_INVENTORY[0] if now.minute < 30 else MOCK_INVENTORY[1]
    return {
        "content_id": item["content_id"],
        "title": item["title"],
        "start_time": slot_start.isoformat(),
        "end_time": slot_end.isoformat(),
        "duration_seconds": item["duration_seconds"],
        "station_id": station_id,
    }


# ─── Endpoints ───────────────────────────────────────────────────────────────

@router.get("/{station_id}/inventory")
async def mock_inventory(station_id: str, content_id: Optional[str] = None):
    """Return mock inventory for a station (optionally filtered by content_id)."""
    if content_id:
        items = [i for i in MOCK_INVENTORY if i["content_id"] == content_id]
        if items:
            return {"station_id": station_id, "item": items[0]}
        return {"station_id": station_id, "item": None}
    return {"station_id": station_id, "items": MOCK_INVENTORY}


@router.get("/{station_id}/schedule")
async def mock_schedule(station_id: str, start: Optional[str] = None, end: Optional[str] = None):
    """Return mock schedule (current 30-minute block)."""
    block = _current_block(station_id)
    return {"station_id": station_id, "schedule_blocks": [block]}


@router.get("/{station_id}/override")
async def mock_override(station_id: str):
    """Return empty override (no active overrides in mock mode)."""
    return {"station_id": station_id, "override": None}
