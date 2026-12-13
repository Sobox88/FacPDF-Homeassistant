def compute_lighting_score(lights_states: list[dict], selected_lights: list[str], prev_hours: float | None = None) -> dict:
    selected_set = set(selected_lights)
    on_now = []
    total_count = 0
    for s in lights_states:
        eid = s.get("entity_id", "")
        if selected_set and eid not in selected_set:
            continue
        if not eid.startswith("light."):
            continue
        total_count += 1
        if s.get("state") == "on":
            on_now.append(eid)

    ratio_on = (len(on_now) / total_count) if total_count else 0.0
    score = max(0, min(100, round(100 - ratio_on * 40)))
    delta_txt = "N/A"
    if prev_hours is not None and prev_hours > 0:
        pct = ((ratio_on * 100) - prev_hours) / prev_hours * 100
        delta_txt = f"{pct:+.1f}%"

    return {
        "lights_total": total_count,
        "lights_on_now": len(on_now),
        "score": score,
        "trend_vs_prev": delta_txt,
    }


def summarize_persons(persons_states: list[dict], selected_persons: list[str]) -> list[dict]:
    selected_set = set(selected_persons)
    out = []
    for s in persons_states:
        eid = s.get("entity_id", "")
        if selected_set and eid not in selected_set:
            continue
        attrs = s.get("attributes") or {}
        out.append({
            "entity_id": eid,
            "name": attrs.get("friendly_name") or eid,
            "state": s.get("state", "unknown"),
        })
    return out
