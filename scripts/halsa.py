"""Veckosnitt från Apple Health via Health Auto Export (JSON-export med Summarize Data per dag).

Läser en eller flera exportfiler ({"data": {"metrics": [...]}}) och räknar fram
snitt för innevarande och föregående vecka. Rådata sparas aldrig i repot; bara
den färdiga raden hamnar i index.html. Körs från Carls Mac (scripts/halsa_mac.sh),
eftersom exporten ligger i iCloud Drive där.
"""
from __future__ import annotations

import datetime as dt
import json
from pathlib import Path

# Health Auto Export-namn → (etikett, enhet, decimaler)
METRICS = {
    "resting_heart_rate": ("vilopuls", "", 0),
    "heart_rate_variability": ("HRV", " ms", 0),
    "sleep_analysis": ("sömn", " h", 1),
    "weight_body_mass": ("vikt", " kg", 1),
    "vo2_max": ("VO₂max-estimat", "", 1),
}
SENASTE = {"weight_body_mass": " kg", "vo2_max": ""}  # visas som senaste värde, inte snitt
MAN_KORT = ["jan", "feb", "mar", "apr", "maj", "jun", "jul", "aug", "sep", "okt", "nov", "dec"]


def _datum(s: str) -> dt.date:
    # "2026-12-07 00:00:00 +0100" eller ISO
    return dt.date.fromisoformat(s.strip()[:10])


def _varde(namn: str, p: dict) -> float | None:
    if namn == "sleep_analysis":
        # Nyare Apple Watch-data har stadier (core/deep/rem) och asleep = 0.
        v = p.get("totalSleep") or p.get("asleep") or sum(p.get(k) or 0 for k in ("core", "deep", "rem"))
        return v or None
    v = p.get("qty", p.get("Avg"))
    return float(v) if v is not None else None


def las(sokvag: str | Path) -> dict[str, dict[dt.date, float]]:
    """Returnerar {metric: {datum: värde}}. Senare filer skriver över tidigare för samma dag."""
    sokvag = Path(sokvag)
    if sokvag.is_dir():
        # Bara de senaste filerna behövs för två veckors snitt; äldst först så att nyare vinner.
        filer = sorted(sokvag.rglob("*.json"), key=lambda f: f.name)[-60:]  # filnamnen innehåller datum
    else:
        filer = [sokvag]
    if not filer:
        # Hellre ett tydligt fel än att skriva över dashboarden med "ingen data".
        # Vanligaste orsaken på Macen: processen saknar åtkomst till iCloud Drive.
        raise SystemExit(f"Hittar inga JSON-filer i {sokvag} (saknas åtkomst?). Avbryter utan ändring.")
    ut: dict[str, dict[dt.date, float]] = {m: {} for m in METRICS}
    for f in filer:
        raw = json.loads(f.read_text(encoding="utf-8"))
        metrics = (raw.get("data") or raw).get("metrics", [])
        for m in metrics:
            namn = m.get("name")
            if namn not in METRICS:
                continue
            units = (m.get("units") or "").lower()
            for p in m.get("data", []):
                try:
                    d = _datum(p["date"])
                except (KeyError, ValueError):
                    continue
                v = _varde(namn, p)
                if v is None:
                    continue
                if namn == "weight_body_mass" and units in ("lb", "lbs"):
                    v *= 0.45359237
                ut[namn][d] = float(v)
    return ut


def _snitt(serie: dict[dt.date, float], fran: dt.date, till: dt.date) -> tuple[float | None, int]:
    v = [x for d, x in serie.items() if fran <= d <= till]
    return (sum(v) / len(v), len(v)) if v else (None, 0)


def _fmt(x: float, n: int) -> str:
    return f"{x:.{n}f}".replace(".", ",") if n else str(round(x))


def rendera(data: dict[str, dict[dt.date, float]], mon: dt.date, idag: dt.date) -> str:
    till = min(idag, mon + dt.timedelta(days=6))
    forra = mon - dt.timedelta(days=7)
    delar = []
    for namn, (etikett, enhet, n) in METRICS.items():
        serie = data.get(namn, {})
        if namn in SENASTE:
            senaste = max((d for d in serie if d <= till), default=None)
            if senaste:
                delar.append(f"{etikett} {_fmt(serie[senaste], n)}{SENASTE[namn]} ({senaste.day} {MAN_KORT[senaste.month-1]})")
            continue
        nu, k = _snitt(serie, mon, till)
        if nu is None:
            continue
        txt = f"{etikett} {_fmt(nu, n)}{enhet}"
        fg, _ = _snitt(serie, forra, mon - dt.timedelta(days=1))
        if fg is not None:
            txt += f" (förra veckan {_fmt(fg, n)})"
        delar.append(txt)
    if not delar:
        return '  <p class="note">Apple Health: ingen data för veckan ännu.</p>'
    senast = max((d for s in data.values() for d in s if d <= till), default=till)
    return (f'  <p class="note"><b>Apple Health, veckosnitt:</b> {"; ".join(delar)}. '
            f'Dagsvärden t.o.m. {senast.day} {MAN_KORT[senast.month-1]}, hämtas automatiskt.</p>')
