"""Marking a competition Packed, Shipped or Judged, with or without its beers (needs fastapi and httpx)."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

try:
    from fastapi.testclient import TestClient

    from app.config import Settings
    from app.main import create_app
except (ImportError, RuntimeError) as exc:
    raise unittest.SkipTest(f"API test dependencies missing: {exc}") from exc


class TestCompetitionStatus(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        settings = Settings(root / "data" / "hb.db", root / "uploads", 1, "America/Los_Angeles")
        client = TestClient(create_app(settings))
        self.client = client.__enter__()
        self.addCleanup(client.__exit__, None, None, None)
        comp = self.client.post("/api/competitions", json={"name": "Cup", "shipping_deadline": "2027-02-12"}).json()
        self.comp_id = comp["id"]
        for name in ("Pils", "Stout"):
            self.client.post("/api/entries", json={"competition_id": self.comp_id, "beer_name": name})

    def _statuses(self) -> list[str]:
        return sorted(e["entry_status"] for e in self.client.get("/api/dashboard").json()["entries"])

    def _mark(self, status: str, apply: bool | None = None):
        body = {"manual_status": status}
        if apply is not None:
            body["apply_to_entries"] = apply
        res = self.client.patch(f"/api/competitions/{self.comp_id}/status", json=body)
        self.assertEqual(res.status_code, 200, res.text)
        return res.json()

    def test_competition_only_by_default(self) -> None:
        self.assertEqual(self._mark("shipped")["status"], "Shipped")
        self.assertEqual(self._statuses(), ["Planned", "Planned"])

    def test_shipped_marks_beers_and_keeps_judged(self) -> None:
        entry = self.client.get("/api/dashboard").json()["entries"][0]
        self.client.put(
            f"/api/entries/{entry['id']}",
            json={"competition_id": self.comp_id, "beer_id": entry["beer_id"], "entry_status": "Judged"},
        )
        self._mark("shipped", True)
        self.assertEqual(self._statuses(), ["Judged", "Shipped"])
        self._mark("judged", True)
        self.assertEqual(self._statuses(), ["Judged", "Judged"])

    def test_packed_marks_beers_and_keeps_later_ones(self) -> None:
        entry = self.client.get("/api/dashboard").json()["entries"][0]
        url = f"/api/entries/{entry['id']}"
        body = {"competition_id": self.comp_id, "beer_id": entry["beer_id"]}
        self.client.put(url, json={**body, "entry_status": "Shipped"})
        self.assertEqual(self._mark("packed", True)["status"], "Packed")
        self.assertEqual(self._statuses(), ["Packed", "Shipped"])
        self._mark("shipped", True)
        self.assertEqual(self._statuses(), ["Shipped", "Shipped"])

    def test_packing_one_entry_at_a_time(self) -> None:
        entries = self.client.get("/api/dashboard").json()["entries"]
        for i, entry in enumerate(entries):
            res = self.client.put(
                f"/api/entries/{entry['id']}",
                json={"competition_id": self.comp_id, "beer_id": entry["beer_id"],
                      "beer_status": "Packaged", "entry_status": "Packed"},
            )
            self.assertEqual(res.status_code, 200, res.text)
            comp = self.client.get("/api/dashboard").json()["competitions"][0]
            self.assertEqual(comp["packed"], i == len(entries) - 1)
        # A later change to the beer leaves the packed entry alone.
        beer = entries[0]["beer_id"]
        self.client.put(f"/api/beers/{beer}", json={"name": "Pils", "status": "Conditioning"})
        self.assertEqual(self._statuses(), ["Packed", "Packed"])

    def test_auto_ignores_apply(self) -> None:
        self._mark("auto", True)
        self.assertEqual(self._statuses(), ["Planned", "Planned"])


if __name__ == "__main__":
    unittest.main()
