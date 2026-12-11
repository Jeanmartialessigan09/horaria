from django import template

register = template.Library()


@register.filter
def duree(minutes):
    """150 → « 2 h 30 », 120 → « 2 h », 0 → « 0 h »."""
    try:
        m = int(minutes)
    except (TypeError, ValueError):
        return minutes
    signe = "-" if m < 0 else ""
    m = abs(m)
    return f"{signe}{m // 60} h {m % 60:02d}" if m % 60 else f"{signe}{m // 60} h"


@register.filter
def pct(valeur):
    """Pourcentage CSS avec un point décimal, quelle que soit la langue (12,5 casserait le style)."""
    try:
        return f"{float(valeur):.3f}%"
    except (TypeError, ValueError):
        return "0%"
