"""Client Home Assistant : REST + WebSocket (tableau de bord Energie, statistiques)."""
import json
import os
from datetime import datetime, timedelta

import httpx
import websockets

ENERGY_UNITS = {"Wh": 0.001, "kWh": 1.0, "MWh": 1000.0}
VOLUME_UNITS = {"L": 0.001, "m³": 1.0, "m3": 1.0, "gal": 0.00378541, "ft³": 0.0283168, "CCF": 2.83168}


class HA:
    def __init__(self):
        self.base = (os.environ.get("HA_URL") or "http://supervisor/core/api").rstrip("/")
        self.token = os.environ.get("SUPERVISOR_TOKEN") or os.environ.get("HA_TOKEN") or ""
        self.root = self.base[:-4] if self.base.endswith("/api") else self.base

    @property
    def ws_url(self) -> str:
        if "supervisor" in self.base:
            return self.root.replace("http", "ws", 1) + "/websocket"
        return self.root.replace("http", "ws", 1) + "/api/websocket"

    def _headers(self) -> dict:
        return {"Authorization": f"Bearer {self.token}", "Content-Type": "application/json"}

    async def get_json(self, path: str, params: dict | None = None):
        async with httpx.AsyncClient(timeout=30.0) as c:
            r = await c.get(f"{self.base}{path}", headers=self._headers(), params=params)
            r.raise_for_status()
            return r.json()

    async def post_json(self, path: str, body: dict):
        async with httpx.AsyncClient(timeout=20.0) as c:
            r = await c.post(f"{self.base}{path}", headers=self._headers(), json=body)
            r.raise_for_status()
            try:
                return r.json()
            except Exception:
                return None

    async def notify_services(self) -> list[str]:
        """Noms des services notify.* disponibles."""
        out = []
        for dom in await self.get_json("/services"):
            if dom.get("domain") == "notify":
                out = [f"notify.{k}" for k in (dom.get("services") or {}) if k not in ("send_message", "persistent_notification")]
        return sorted(out)

    async def get_state(self, entity_id: str) -> dict | None:
        async with httpx.AsyncClient(timeout=15.0) as c:
            r = await c.get(f"{self.base}/states/{entity_id}", headers=self._headers())
            if r.status_code == 404:
                return None
            r.raise_for_status()
            return r.json()

    async def get_states(self) -> list[dict]:
        return await self.get_json("/states")

    async def ha_config(self) -> dict:
        return await self.get_json("/config")

    async def fetch_bytes(self, path: str) -> bytes | None:
        """Telecharge une image (entity_picture) relative a la racine HA."""
        if not path:
            return None
        url = path if path.startswith("http") else f"{self.root}{path}"
        try:
            async with httpx.AsyncClient(timeout=15.0, follow_redirects=True) as c:
                r = await c.get(url, headers=self._headers())
                if r.status_code == 200 and r.content:
                    return r.content
        except Exception:
            pass
        return None

    async def history(self, entity_ids: list[str], start: datetime, end: datetime) -> list[list[dict]]:
        params = {
            "filter_entity_id": ",".join(entity_ids),
            "end_time": end.isoformat(),
            "minimal_response": "1",
            "no_attributes": "1",
        }
        return await self.get_json(f"/history/period/{start.isoformat()}", params)

    async def ws_call(self, messages: list[dict]) -> list:
        async with websockets.connect(self.ws_url, max_size=None) as ws:
            await ws.recv()  # auth_required
            await ws.send(json.dumps({"type": "auth", "access_token": self.token}))
            auth = json.loads(await ws.recv())
            if auth.get("type") != "auth_ok":
                raise RuntimeError("Authentification WebSocket refusee")
            results = []
            for i, msg in enumerate(messages, 1):
                await ws.send(json.dumps({**msg, "id": i}))
                while True:
                    resp = json.loads(await ws.recv())
                    if resp.get("id") == i:
                        break
                if not resp.get("success"):
                    raise RuntimeError(f"{msg.get('type')}: {resp.get('error')}")
                results.append(resp.get("result"))
            return results

    async def energy_info(self) -> dict:
        """Lit la config du tableau de bord Energie : sources (reseau, injection, solaire, batterie, gaz, eau) et appareils."""
        (prefs,) = await self.ws_call([{"type": "energy/get_prefs"}])
        names = {}
        try:
            for s in await self.get_states():
                names[s["entity_id"]] = (s.get("attributes") or {}).get("friendly_name") or s["entity_id"]
        except Exception:
            pass

        def nm(i, given=None):
            return given or names.get(i) or i

        keys = ("grid", "export", "solar", "battery", "battery_charge", "gas", "water")
        out = {k: [] for k in keys}
        seen = {k: set() for k in keys}

        def add(k, sid):
            if sid and sid not in seen[k]:
                seen[k].add(sid)
                out[k].append({"id": sid, "name": nm(sid)})

        for src in prefs.get("energy_sources", []):
            kind = src.get("type")
            if kind == "grid":
                # ancien format : flow_from / flow_to ; format recent : une source par connexion
                for f in src.get("flow_from") or []:
                    add("grid", f.get("stat_energy_from"))
                add("grid", src.get("stat_energy_from"))
                for f in src.get("flow_to") or []:
                    add("export", f.get("stat_energy_to"))
                add("export", src.get("stat_energy_to"))
            elif kind == "solar":
                add("solar", src.get("stat_energy_from"))
            elif kind == "battery":
                add("battery", src.get("stat_energy_from"))       # energie restituee
                add("battery_charge", src.get("stat_energy_to"))  # energie stockee
            elif kind in ("gas", "water"):
                add(kind, src.get("stat_energy_from"))

        out["devices"] = [
            {"id": d["stat_consumption"], "name": nm(d["stat_consumption"], d.get("name"))}
            for d in prefs.get("device_consumption", []) or []
        ]
        out["water_devices"] = [
            {"id": d["stat_consumption"], "name": nm(d["stat_consumption"], d.get("name"))}
            for d in prefs.get("device_consumption_water", []) or []
        ]
        return out

    async def daily_stats(self, ids: list[str], start: datetime, end: datetime, tz, period: str = "day"):
        """({stat_id: {'YYYY-MM-DD': valeur}}, {stat_id: unite}) ; energie en kWh, volumes en m3."""
        if not ids:
            return {}, {}
        meta, stats = await self.ws_call([
            {"type": "recorder/get_statistics_metadata", "statistic_ids": ids},
            {
                "type": "recorder/statistics_during_period",
                "start_time": start.isoformat(),
                "end_time": end.isoformat(),
                "statistic_ids": ids,
                "period": period,
                "types": ["change"],
            },
        ])
        conv = {}
        for m in meta or []:
            unit = m.get("statistics_unit_of_measurement") or m.get("unit_of_measurement") or ""
            if unit in ENERGY_UNITS:
                conv[m["statistic_id"]] = (ENERGY_UNITS[unit], "kWh")
            elif unit in VOLUME_UNITS:
                conv[m["statistic_id"]] = (VOLUME_UNITS[unit], "m³")
            else:
                conv[m["statistic_id"]] = (1.0, unit)
        out, units = {}, {}
        for sid, rows in (stats or {}).items():
            f, label = conv.get(sid, (1.0, ""))
            units[sid] = label
            per_day = {}
            for r in rows:
                ch = r.get("change")
                if ch is None:
                    continue
                s = r["start"]
                if isinstance(s, (int, float)):
                    s = datetime.fromtimestamp(s / 1000 if s > 1e11 else s, tz)
                else:
                    s = datetime.fromisoformat(s).astimezone(tz)
                key = s.strftime({"day": "%Y-%m-%d", "month": "%Y-%m", "hour": "%Y-%m-%d %H"}.get(period, "%Y-%m-%d"))
                per_day[key] = per_day.get(key, 0.0) + float(ch) * f
            out[sid] = per_day
        for sid, (_, label) in conv.items():
            units.setdefault(sid, label)
        return out, units


def intervals_to_daily(rows: list[dict], target: str, tz, end: datetime) -> dict:
    """Convertit un historique d'etats en minutes par jour passees dans l'etat `target`."""
    pts = []
    for r in rows:
        ts = r.get("last_changed") or r.get("last_updated")
        if not ts:
            continue
        pts.append((datetime.fromisoformat(ts.replace("Z", "+00:00")).astimezone(tz), r.get("state")))
    pts.sort(key=lambda x: x[0])
    daily: dict = {}
    for i, (t0, st) in enumerate(pts):
        t1 = pts[i + 1][0] if i + 1 < len(pts) else end
        if st != target or t1 <= t0:
            continue
        cur = t0
        while cur < t1:
            nxt = (cur + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
            seg_end = min(nxt, t1)
            k = cur.strftime("%Y-%m-%d")
            daily[k] = daily.get(k, 0.0) + (seg_end - cur).total_seconds() / 60.0
            cur = seg_end
    return daily
