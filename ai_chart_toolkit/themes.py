from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Any


@dataclass(frozen=True)
class Theme:
    """Color and typography theme for charts and diagrams."""

    name: str
    bg: str
    surface: str
    surface_alt: str
    text: str
    text_muted: str
    border: str
    grid: str
    accent: str
    edge: str
    palette: tuple[str, ...]
    badge_bg: str
    badge_text: str
    is_dark: bool = False


THEMES: dict[str, Theme] = {
    "light": Theme(
        name="light",
        bg="#FFFFFF",
        surface="#F8FAFC",
        surface_alt="#F1F5F9",
        text="#0F172A",
        text_muted="#475569",
        border="#CBD5E1",
        grid="#E2E8F0",
        accent="#2563EB",
        edge="#334155",
        palette=(
            "#2563EB",
            "#0EA5E9",
            "#10B981",
            "#F59E0B",
            "#EF4444",
            "#8B5CF6",
            "#EC4899",
            "#14B8A6",
        ),
        badge_bg="#DBEAFE",
        badge_text="#1D4ED8",
        is_dark=False,
    ),
    "dark": Theme(
        name="dark",
        bg="#0B1120",
        surface="#111827",
        surface_alt="#1E293B",
        text="#F8FAFC",
        text_muted="#94A3B8",
        border="#334155",
        grid="#1E293B",
        accent="#38BDF8",
        edge="#94A3B8",
        palette=(
            "#38BDF8",
            "#34D399",
            "#FBBF24",
            "#FB7185",
            "#A78BFA",
            "#F472B6",
            "#2DD4BF",
            "#60A5FA",
        ),
        badge_bg="#1E3A5F",
        badge_text="#7DD3FC",
        is_dark=True,
    ),
    "midnight": Theme(
        name="midnight",
        bg="#070B19",
        surface="#0F172A",
        surface_alt="#16203A",
        text="#F1F5F9",
        text_muted="#8FA3C7",
        border="#2B3B63",
        grid="#131C33",
        accent="#00F0FF",
        edge="#64748B",
        palette=(
            "#00F0FF",
            "#3B82F6",
            "#10B981",
            "#F59E0B",
            "#EC4899",
            "#8B5CF6",
            "#22D3EE",
            "#F97316",
        ),
        badge_bg="#172554",
        badge_text="#67E8F9",
        is_dark=True,
    ),
    "blueprint": Theme(
        name="blueprint",
        bg="#0C2B4C",
        surface="#0F345B",
        surface_alt="#14406E",
        text="#CFE6FF",
        text_muted="#8FB4DC",
        border="#CFE6FF",
        grid="#1A426C",
        accent="#7FD6FF",
        edge="#CFE6FF",
        palette=(
            "#7FD6FF",
            "#8BE0A4",
            "#FFD36B",
            "#FF8A4C",
            "#CFE6FF",
            "#A5B4FC",
            "#5EEAD4",
            "#FDA4AF",
        ),
        badge_bg="#164A80",
        badge_text="#FFD36B",
        is_dark=True,
    ),
    "warm": Theme(
        name="warm",
        bg="#FAFAF7",
        surface="#FFFFFF",
        surface_alt="#F3F1EA",
        text="#1C1917",
        text_muted="#57534E",
        border="#D6D3CD",
        grid="#EAE7DF",
        accent="#E85D2A",
        edge="#44403C",
        palette=(
            "#E85D2A",
            "#1B7EC2",
            "#0D9488",
            "#D97706",
            "#7C3AED",
            "#DC2626",
            "#2563EB",
            "#65A30D",
        ),
        badge_bg="#FFE4D6",
        badge_text="#C2410C",
        is_dark=False,
    ),
    "high_contrast": Theme(
        name="high_contrast",
        bg="#000000",
        surface="#121212",
        surface_alt="#1F1F1F",
        text="#FFFFFF",
        text_muted="#D4D4D4",
        border="#FFFFFF",
        grid="#262626",
        accent="#00FF9D",
        edge="#FFFFFF",
        palette=(
            "#00FF9D",
            "#00E1FF",
            "#FFE600",
            "#FF4D6D",
            "#BD93F9",
            "#FF9E00",
            "#FFFFFF",
            "#70E000",
        ),
        badge_bg="#262626",
        badge_text="#00FF9D",
        is_dark=True,
    ),
}

THEME_ALIASES: dict[str, str] = {
    "default": "light",
    "cad": "blueprint",
    "cyber": "midnight",
}


def list_themes() -> list[str]:
    """Return all built-in theme names."""
    return list(THEMES.keys())


def get_theme(name: str = "light", overrides: dict[str, Any] | None = None) -> Theme:
    """Resolve a theme by name with optional live field overrides."""
    key = (name or "light").strip().lower()
    key = THEME_ALIASES.get(key, key)
    base = THEMES.get(key, THEMES["light"])
    if not overrides:
        return base
    valid_fields: dict[str, Any] = {}
    for k, v in overrides.items():
        if hasattr(base, k):
            if k == "palette" and isinstance(v, list):
                valid_fields[k] = tuple(str(c) for c in v)
            else:
                valid_fields[k] = v
    return replace(base, **valid_fields) if valid_fields else base
