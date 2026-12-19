"""Themes de couleurs du PDF."""

THEMES = {
    "teal": {"label": "Turquoise JojoDomo", "primary": "#0b96b4", "elec": "#f59e0b", "gas": "#f97316", "water": "#0b96b4",
             "solar": "#facc15", "batt": "#22c55e", "good": "#059669", "bad": "#dc2626",
             "palette": ["#3b82f6", "#f59e0b", "#10b981", "#ec4899", "#ef4444", "#84cc16", "#14b8a6", "#6366f1", "#8b5cf6", "#0891b2"]},
    "midnight": {"label": "Bleu nuit", "primary": "#1e40af", "elec": "#f59e0b", "gas": "#ef4444", "water": "#0ea5e9",
                 "solar": "#fbbf24", "batt": "#22c55e", "good": "#059669", "bad": "#dc2626",
                 "palette": ["#1e40af", "#3b82f6", "#60a5fa", "#6366f1", "#8b5cf6", "#0ea5e9", "#14b8a6", "#a78bfa", "#38bdf8", "#312e81"]},
    "forest": {"label": "Vert nature", "primary": "#15803d", "elec": "#d97706", "gas": "#ea580c", "water": "#0891b2",
               "solar": "#eab308", "batt": "#16a34a", "good": "#15803d", "bad": "#b91c1c",
               "palette": ["#15803d", "#65a30d", "#0d9488", "#ca8a04", "#4d7c0f", "#059669", "#84cc16", "#166534", "#a3e635", "#0f766e"]},
    "sunset": {"label": "Orange chaleureux", "primary": "#ea580c", "elec": "#f59e0b", "gas": "#dc2626", "water": "#0284c7",
               "solar": "#facc15", "batt": "#16a34a", "good": "#059669", "bad": "#b91c1c",
               "palette": ["#ea580c", "#f59e0b", "#dc2626", "#db2777", "#9333ea", "#fb923c", "#f43f5e", "#c2410c", "#fbbf24", "#be123c"]},
    "mono": {"label": "Noir et blanc (impression)", "primary": "#1f2937", "elec": "#374151", "gas": "#6b7280", "water": "#4b5563",
             "solar": "#9ca3af", "batt": "#d1d5db", "good": "#374151", "bad": "#111827",
             "palette": ["#111827", "#4b5563", "#9ca3af", "#374151", "#6b7280", "#d1d5db", "#1f2937", "#a1a1aa", "#52525b", "#e5e7eb"]},
}

C = dict(THEMES["teal"])


def apply(name: str) -> None:
    C.clear()
    C.update(THEMES.get(name) or THEMES["teal"])


def names() -> list:
    return [{"id": k, "label": v["label"], "primary": v["primary"], "palette": v["palette"][:5]} for k, v in THEMES.items()]
