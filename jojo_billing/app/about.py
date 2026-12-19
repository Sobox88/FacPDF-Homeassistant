"""Version, nouveautes (changelog), verification des mises a jour, diagnostic."""
import os
import re

import httpx

HERE = os.path.dirname(os.path.abspath(__file__))
CREATOR = "Sobox88 (JojoDomo)"
REPO = "https://github.com/Sobox88/FacPDF-Homeassistant"
RAW_CONFIG = "https://raw.githubusercontent.com/Sobox88/FacPDF-Homeassistant/main/jojo_billing/config.yaml"


def _read(*names):
    for n in names:
        for base in (HERE, os.path.dirname(HERE)):
            p = os.path.join(base, n)
            if os.path.exists(p):
                with open(p, encoding="utf-8") as f:
                    return f.read()
    return ""


def version() -> str:
    m = re.search(r'^version:\s*"?([\d.]+)"?', _read("addon_config.yaml", "config.yaml"), re.M)
    return m.group(1) if m else "?"


def _vt(v: str):
    return tuple(int(x) for x in re.findall(r"\d+", v)) or (0,)


def changelog(n: int = 4) -> list[dict]:
    text = _read("CHANGELOG.md")
    out = []
    for block in re.split(r"^## ", text, flags=re.M)[1:]:
        lines = block.strip().splitlines()
        items = [re.sub(r"^-\s*", "", l).strip() for l in lines[1:] if l.strip().startswith("-")]
        out.append({"version": lines[0].strip(), "items": items})
    out.sort(key=lambda x: _vt(x["version"]), reverse=True)
    return out[:n]


async def check_update() -> dict:
    cur = version()
    try:
        async with httpx.AsyncClient(timeout=10.0) as c:
            r = await c.get(RAW_CONFIG)
            r.raise_for_status()
        m = re.search(r'^version:\s*"?([\d.]+)"?', r.text, re.M)
        latest = m.group(1) if m else None
    except Exception as exc:
        return {"current": cur, "error": str(exc)}
    return {"current": cur, "latest": latest, "update": bool(latest and _vt(latest) > _vt(cur))}


def info() -> dict:
    return {"version": version(), "creator": CREATOR, "repo": REPO, "issues": REPO + "/issues", "changelog": changelog()}
