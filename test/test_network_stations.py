"""
Tests for Network Station features: subscription CRUD and mock remote schedule fetch.
"""
import pytest
import os
import json
import tempfile
from unittest.mock import patch, AsyncMock, MagicMock
from fastapi.testclient import TestClient


# ─── Unit tests: NetworkStationStore ─────────────────────────────────────────

class TestNetworkStationStore:
    """Test JSON-backed store using a temp file."""

    def setup_method(self):
        self.tmpdir = tempfile.mkdtemp()
        self.data_file = os.path.join(self.tmpdir, "confs", "network_stations.json")
        # Patch the data file path
        import fs42.network.models as models
        self._orig = models.NETWORK_DATA_FILE
        models.NETWORK_DATA_FILE = self.data_file
        # Create confs dir
        os.makedirs(os.path.dirname(self.data_file), exist_ok=True)

    def teardown_method(self):
        import fs42.network.models as models
        models.NETWORK_DATA_FILE = self._orig

    def test_list_empty(self):
        from fs42.network.models import NetworkStationStore
        assert NetworkStationStore.list_subscriptions() == []
        assert NetworkStationStore.list_directory() == []

    def test_upsert_subscription_creates(self):
        from fs42.network.models import NetworkStationStore, StationSubscription
        sub = StationSubscription(station_id="s1", api_base_url="http://localhost/mock")
        result = NetworkStationStore.upsert_subscription(sub)
        assert result["station_id"] == "s1"
        assert result["enabled"] is True
        assert len(NetworkStationStore.list_subscriptions()) == 1

    def test_upsert_subscription_updates(self):
        from fs42.network.models import NetworkStationStore, StationSubscription
        sub1 = StationSubscription(station_id="s1", api_base_url="http://first/", enabled=True)
        NetworkStationStore.upsert_subscription(sub1)
        sub2 = StationSubscription(station_id="s1", api_base_url="http://updated/", enabled=False)
        NetworkStationStore.upsert_subscription(sub2)
        subs = NetworkStationStore.list_subscriptions()
        assert len(subs) == 1
        assert subs[0]["api_base_url"] == "http://updated/"
        assert subs[0]["enabled"] is False

    def test_delete_subscription(self):
        from fs42.network.models import NetworkStationStore, StationSubscription
        NetworkStationStore.upsert_subscription(StationSubscription(station_id="s1", api_base_url="http://a/"))
        assert NetworkStationStore.delete_subscription("s1") is True
        assert NetworkStationStore.list_subscriptions() == []

    def test_delete_nonexistent_subscription(self):
        from fs42.network.models import NetworkStationStore
        assert NetworkStationStore.delete_subscription("nonexistent") is False

    def test_add_directory_entry(self):
        from fs42.network.models import NetworkStationStore, NetworkStationDirectoryEntry
        entry = NetworkStationDirectoryEntry(
            station_id="d1", name="Demo", description="A demo", api_base_url="http://d/", owner_id="alice"
        )
        result = NetworkStationStore.add_directory_entry(entry)
        assert result["station_id"] == "d1"
        assert result["name"] == "Demo"
        entries = NetworkStationStore.list_directory()
        assert len(entries) == 1


# ─── Integration tests: API endpoints via TestClient ─────────────────────────

@pytest.fixture
def api_client(tmp_path):
    """Create a TestClient with a fresh temp data file."""
    import fs42.network.models as models
    data_file = str(tmp_path / "confs" / "network_stations.json")
    os.makedirs(os.path.dirname(data_file), exist_ok=True)
    models.NETWORK_DATA_FILE = data_file

    # Import app (must be after patching data file)
    from fs42.fs42_server.fs42_server import fapi
    client = TestClient(fapi)
    yield client

    # Reset
    models.NETWORK_DATA_FILE = os.path.join("confs", "network_stations.json")


class TestNetworkAPI:

    def test_list_subscriptions_empty(self, api_client):
        resp = api_client.get("/network/subscriptions")
        assert resp.status_code == 200
        assert resp.json() == []

    def test_create_subscription(self, api_client):
        resp = api_client.post("/network/subscriptions", json={
            "station_id": "test-station",
            "api_base_url": "http://localhost:4242/mock-remote/test-station"
        })
        assert resp.status_code == 201
        data = resp.json()
        assert data["station_id"] == "test-station"
        assert data["enabled"] is True

    def test_list_subscriptions_after_create(self, api_client):
        api_client.post("/network/subscriptions", json={
            "station_id": "s2", "api_base_url": "http://host/"
        })
        resp = api_client.get("/network/subscriptions")
        assert resp.status_code == 200
        assert len(resp.json()) == 1

    def test_delete_subscription(self, api_client):
        api_client.post("/network/subscriptions", json={
            "station_id": "del-me", "api_base_url": "http://host/"
        })
        resp = api_client.delete("/network/subscriptions/del-me")
        assert resp.status_code == 204
        resp2 = api_client.get("/network/subscriptions")
        assert resp2.json() == []

    def test_delete_nonexistent_subscription(self, api_client):
        resp = api_client.delete("/network/subscriptions/does-not-exist")
        assert resp.status_code == 404

    def test_create_directory_entry(self, api_client):
        resp = api_client.post("/network/stations", json={
            "name": "Test Station",
            "description": "A test",
            "api_base_url": "http://test/",
            "owner_id": "alice"
        })
        assert resp.status_code == 201
        data = resp.json()
        assert data["name"] == "Test Station"
        assert "station_id" in data

    def test_list_directory_entries(self, api_client):
        api_client.post("/network/stations", json={
            "name": "ST1", "api_base_url": "http://st1/"
        })
        resp = api_client.get("/network/stations")
        assert resp.status_code == 200
        assert len(resp.json()) == 1


# ─── Integration test: mock remote schedule fetch ────────────────────────────

class TestMockRemoteAndNowPlaying:

    def test_mock_remote_schedule(self, api_client):
        """Mock remote station should return a schedule block."""
        resp = api_client.get("/mock-remote/demo-station/schedule")
        assert resp.status_code == 200
        data = resp.json()
        assert "schedule_blocks" in data
        assert len(data["schedule_blocks"]) == 1
        block = data["schedule_blocks"][0]
        assert "content_id" in block
        assert "start_time" in block

    def test_mock_remote_inventory(self, api_client):
        """Mock remote station should return inventory."""
        resp = api_client.get("/mock-remote/demo-station/inventory")
        assert resp.status_code == 200
        data = resp.json()
        assert "items" in data
        assert len(data["items"]) >= 1

    def test_mock_remote_inventory_by_id(self, api_client):
        """Mock remote station should return single item by content_id."""
        resp = api_client.get("/mock-remote/demo-station/inventory", params={"content_id": "mock-001"})
        assert resp.status_code == 200
        data = resp.json()
        assert data["item"]["content_id"] == "mock-001"
        assert "magnet_uri" in data["item"]

    def test_now_playing_via_mock(self, api_client):
        """
        End-to-end: subscribe to mock remote, then call /now and verify we get schedule + inventory.
        """
        station_id = "e2e-mock"
        mock_base = "http://testserver/mock-remote/" + station_id

        # Subscribe
        sub_resp = api_client.post("/network/subscriptions", json={
            "station_id": station_id,
            "api_base_url": mock_base,
        })
        assert sub_resp.status_code == 201

        # Fetch mock schedule data for building mock responses
        sched_data = api_client.get(f"/mock-remote/{station_id}/schedule").json()
        inv_data = api_client.get(f"/mock-remote/{station_id}/inventory",
                                   params={"content_id": sched_data["schedule_blocks"][0]["content_id"]}).json()

        mock_sched_response = MagicMock()
        mock_sched_response.status_code = 200
        mock_sched_response.raise_for_status = MagicMock()
        mock_sched_response.json = MagicMock(return_value=sched_data)

        mock_inv_response = MagicMock()
        mock_inv_response.status_code = 200
        mock_inv_response.raise_for_status = MagicMock()
        mock_inv_response.json = MagicMock(return_value=inv_data)

        async def mock_get(url, **kwargs):
            if "/schedule" in url:
                return mock_sched_response
            if "/inventory" in url:
                return mock_inv_response
            raise ValueError(f"Unexpected URL: {url}")

        mock_client = AsyncMock()
        mock_client.__aenter__ = AsyncMock(return_value=mock_client)
        mock_client.__aexit__ = AsyncMock(return_value=False)
        mock_client.get = mock_get

        with patch("fs42.fs42_server.api.network.httpx.AsyncClient", return_value=mock_client):
            now_resp = api_client.get(f"/network/subscriptions/{station_id}/now")

        assert now_resp.status_code == 200
        data = now_resp.json()
        assert data["station_id"] == station_id
        assert data["schedule_block"] is not None
        assert data["inventory_item"] is not None
        assert data["status"] in ("ok", "off_air")
        assert data["inventory_item"].get("magnet_uri") is not None

    def test_now_playing_not_subscribed(self, api_client):
        resp = api_client.get("/network/subscriptions/not-subscribed/now")
        assert resp.status_code == 404
