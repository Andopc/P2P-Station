"""
Network Stations API – local control plane for P2P/network station subscriptions.
"""
from fastapi import APIRouter, HTTPException, status
from pydantic import BaseModel, HttpUrl
from typing import List, Optional
import httpx
from datetime import datetime, timezone

from fs42.network.models import (
    NetworkStationDirectoryEntry,
    StationSubscription,
    NetworkStationStore,
)

router = APIRouter(prefix="/network", tags=["network"])


# ─── Pydantic request / response schemas ────────────────────────────────────

class DirectoryEntryIn(BaseModel):
    station_id: Optional[str] = None
    name: str
    description: str = ""
    api_base_url: str
    owner_id: str = "local"


class DirectoryEntryOut(BaseModel):
    station_id: str
    name: str
    description: str
    api_base_url: str
    owner_id: str
    created_at: str
    updated_at: str


class SubscriptionIn(BaseModel):
    station_id: str
    api_base_url: str
    enabled: bool = True
    added_by: str = "local"


class SubscriptionOut(BaseModel):
    station_id: str
    api_base_url: str
    enabled: bool
    added_by: str
    created_at: str


class NowPlayingOut(BaseModel):
    station_id: str
    api_base_url: str
    schedule_block: Optional[dict] = None
    inventory_item: Optional[dict] = None
    status: str  # "ok" | "off_air" | "error"
    message: Optional[str] = None


# ─── Directory endpoints ─────────────────────────────────────────────────────

@router.get("/stations", response_model=List[DirectoryEntryOut])
async def list_network_stations():
    """List all known network station directory entries."""
    return NetworkStationStore.list_directory()


@router.post("/stations", response_model=DirectoryEntryOut, status_code=status.HTTP_201_CREATED)
async def create_network_station(body: DirectoryEntryIn):
    """Register a new network station in the local directory."""
    import uuid
    station_id = body.station_id or str(uuid.uuid4())
    if NetworkStationStore.get_directory_entry(station_id):
        raise HTTPException(status_code=409, detail=f"Station '{station_id}' already exists in directory.")
    entry = NetworkStationDirectoryEntry(
        station_id=station_id,
        name=body.name,
        description=body.description,
        api_base_url=body.api_base_url,
        owner_id=body.owner_id,
    )
    return NetworkStationStore.add_directory_entry(entry)


# ─── Subscription endpoints ──────────────────────────────────────────────────

@router.get("/subscriptions", response_model=List[SubscriptionOut])
async def list_subscriptions():
    """List all current subscriptions."""
    return NetworkStationStore.list_subscriptions()


@router.post("/subscriptions", response_model=SubscriptionOut, status_code=status.HTTP_201_CREATED)
async def create_subscription(body: SubscriptionIn):
    """Subscribe to a network station."""
    sub = StationSubscription(
        station_id=body.station_id,
        api_base_url=body.api_base_url,
        enabled=body.enabled,
        added_by=body.added_by,
    )
    return NetworkStationStore.upsert_subscription(sub)


@router.delete("/subscriptions/{station_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_subscription(station_id: str):
    """Remove a subscription."""
    if not NetworkStationStore.delete_subscription(station_id):
        raise HTTPException(status_code=404, detail=f"Subscription '{station_id}' not found.")


# ─── Now-playing endpoint ────────────────────────────────────────────────────

@router.get("/subscriptions/{station_id}/now", response_model=NowPlayingOut)
async def now_playing(station_id: str):
    """
    Fetch what is currently playing on a subscribed network station.
    Calls the remote station's schedule and inventory APIs.
    """
    sub = NetworkStationStore.get_subscription(station_id)
    if sub is None:
        raise HTTPException(status_code=404, detail=f"No subscription for station '{station_id}'.")
    if not sub.get("enabled", True):
        return NowPlayingOut(
            station_id=station_id,
            api_base_url=sub["api_base_url"],
            status="off_air",
            message="Subscription is disabled.",
        )

    base = sub["api_base_url"].rstrip("/")
    now_iso = datetime.now(timezone.utc).isoformat()

    schedule_block = None
    inventory_item = None

    try:
        async with httpx.AsyncClient(timeout=8.0) as client:
            # Fetch schedule
            sched_resp = await client.get(f"{base}/schedule", params={"start": now_iso, "end": now_iso})
            sched_resp.raise_for_status()
            sched_data = sched_resp.json()
            blocks = sched_data.get("schedule_blocks") or sched_data.get("blocks") or []
            if blocks:
                schedule_block = blocks[0]

            # If we have a content_id, fetch inventory
            content_id = (schedule_block or {}).get("content_id")
            if content_id:
                inv_resp = await client.get(f"{base}/inventory", params={"content_id": content_id})
                if inv_resp.status_code == 200:
                    inv_data = inv_resp.json()
                    inventory_item = inv_data.get("item") or inv_data

    except httpx.HTTPStatusError as e:
        return NowPlayingOut(
            station_id=station_id,
            api_base_url=base,
            schedule_block=schedule_block,
            status="off_air",
            message=f"Remote station returned error: {e.response.status_code}",
        )
    except Exception as e:
        return NowPlayingOut(
            station_id=station_id,
            api_base_url=base,
            status="off_air",
            message=f"Could not reach remote station: {str(e)}",
        )

    has_playable = bool(
        inventory_item and (inventory_item.get("magnet_uri") or inventory_item.get("infohash"))
    )

    return NowPlayingOut(
        station_id=station_id,
        api_base_url=base,
        schedule_block=schedule_block,
        inventory_item=inventory_item,
        status="ok" if has_playable else "off_air",
        message=None if has_playable else "No playable content found for current schedule block.",
    )
