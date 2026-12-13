import os
import httpx


class HAClient:
    def __init__(self, base_url: str | None = None, token: str | None = None):
        self.base_url = (base_url or os.environ.get("HA_URL") or "http://supervisor/core/api").rstrip("/")
        self.token = token or os.environ.get("HA_TOKEN") or os.environ.get("SUPERVISOR_TOKEN") or ""

    def _headers(self) -> dict:
        headers = {"Content-Type": "application/json"}
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"
        return headers

    async def get_states(self) -> list[dict]:
        async with httpx.AsyncClient(timeout=20.0) as client:
            resp = await client.get(f"{self.base_url}/states", headers=self._headers())
            resp.raise_for_status()
            return resp.json()

    async def scan_entities(self) -> dict:
        states = await self.get_states()
        energy, persons, lights, weather = [], [], [], []
        for s in states:
            eid = s.get("entity_id", "")
            attrs = s.get("attributes") or {}
            name = attrs.get("friendly_name") or eid
            item = {"entity_id": eid, "name": name, "state": s.get("state")}
            if eid.startswith("person."):
                persons.append(item)
            elif eid.startswith("light."):
                lights.append(item)
            elif eid.startswith("weather."):
                weather.append(item)
            elif eid.startswith("sensor."):
                dc = attrs.get("device_class", "")
                unit = attrs.get("unit_of_measurement", "")
                if dc in ("energy", "water", "gas") or unit in ("kWh", "Wh", "m³", "m3", "L"):
                    energy.append(item)
        return {
            "energy": sorted(energy, key=lambda x: x["entity_id"]),
            "persons": sorted(persons, key=lambda x: x["entity_id"]),
            "lights": sorted(lights, key=lambda x: x["entity_id"]),
            "weather": sorted(weather, key=lambda x: x["entity_id"]),
        }
