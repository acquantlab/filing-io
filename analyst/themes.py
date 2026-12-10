"""Colour themes shared by the page (web/themes.js holds the same ids) and the exported reports.

The reports are printed on white, so light and dark print the same: the site's blue for the current period, a lighter
blue for an interim period, ink for totals, grey for the prior period.
"""
from __future__ import annotations

from reportlab.lib import colors

PRINT = {"accent": "#0052FF", "accent2": "#7AA2FF", "accent3": "#0A0B0D", "amber": "#E0B12E", "violet": "#5B616E",
         "prior": "#C9D0D8"}
THEMES = {"light": PRINT, "dark": PRINT}
DEFAULT = "light"


def palette(theme: str) -> dict:
    return THEMES.get(theme) or THEMES[DEFAULT]


def apply(theme: str) -> dict:
    """Point the report and chart colours at the theme; returns the palette (hex strings)."""
    from . import charts, pdfreport
    p = palette(theme)
    c = {k: colors.HexColor(v) for k, v in p.items()}
    charts.PINK, charts.CYAN, charts.BLUE, charts.AMBER, charts.VIOLET, charts.PRIOR = (
        c["accent"], c["accent2"], c["accent3"], c["amber"], c["violet"], c["prior"])
    pdfreport.PINK, pdfreport.CYAN, pdfreport.BLUE = c["accent"], c["accent2"], c["accent3"]
    pdfreport.ACCENT_HEX = p["accent"]
    return p
