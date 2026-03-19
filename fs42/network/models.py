"""
Network Station data models and JSON-backed storage.
All data is stored in confs/network_stations.json (created on first write).
"""
import json
import os
import uuid
from datetime import datetime, timezone
from dataclasses import dataclass, field, asdict
from typing import Optional, List

NETWORK_DATA_FILE = os.path.join("confs", "network_stations.json")


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _load_data() -> dict:
    if not os.path.exists(NETWORK_DATA_FILE):
        return {"directory": [], "subscriptions": []}
    with open(NETWORK_DATA_FILE, "r") as f:
        return json.load(f)


def _save_data(data: dict) -> None:
    os.makedirs(os.path.dirname(NETWORK_DATA_FILE), exist_ok=True)
    with open(NETWORK_DATA_FILE, "w") as f:
        json.dump(data, f, indent=2)


@dataclass
class NetworkStationDirectoryEntry:
    station_id: str
    name: str
    description: str
    api_base_url: str
    owner_id: str
    created_at: str = field(default_factory=_now_iso)
    updated_at: str = field(default_factory=_now_iso)


@dataclass
class StationSubscription:
    station_id: str
    api_base_url: str
    enabled: bool = True
    added_by: str = "local"
    created_at: str = field(default_factory=_now_iso)


@dataclass
class InventoryItem:
    content_id: str
    title: str
    duration_seconds: int
    magnet_uri: Optional[str] = None
    infohash: Optional[str] = None
    file_index: Optional[int] = None
    tags: List[str] = field(default_factory=list)


class NetworkStationStore:
    """CRUD helpers for directory entries and subscriptions."""

    # --- Directory ---

    @staticmethod
    def list_directory() -> List[dict]:
        return _load_data().get("directory", [])

    @staticmethod
    def get_directory_entry(station_id: str) -> Optional[dict]:
        for entry in _load_data().get("directory", []):
            if entry["station_id"] == station_id:
                return entry
        return None

    @staticmethod
    def add_directory_entry(entry: NetworkStationDirectoryEntry) -> dict:
        data = _load_data()
        d = asdict(entry)
        data.setdefault("directory", []).append(d)
        _save_data(data)
        return d

    # --- Subscriptions ---

    @staticmethod
    def list_subscriptions() -> List[dict]:
        return _load_data().get("subscriptions", [])

    @staticmethod
    def get_subscription(station_id: str) -> Optional[dict]:
        for sub in _load_data().get("subscriptions", []):
            if sub["station_id"] == station_id:
                return sub
        return None

    @staticmethod
    def upsert_subscription(sub: StationSubscription) -> dict:
        data = _load_data()
        subs = data.setdefault("subscriptions", [])
        d = asdict(sub)
        for i, existing in enumerate(subs):
            if existing["station_id"] == sub.station_id:
                subs[i] = d
                _save_data(data)
                return d
        subs.append(d)
        _save_data(data)
        return d

    @staticmethod
    def delete_subscription(station_id: str) -> bool:
        data = _load_data()
        before = len(data.get("subscriptions", []))
        data["subscriptions"] = [s for s in data.get("subscriptions", []) if s["station_id"] != station_id]
        if len(data["subscriptions"]) < before:
            _save_data(data)
            return True
        return False
