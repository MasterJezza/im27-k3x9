#!/usr/bin/env python3
"""För in veckans faktiska utfall från Strava i dashboarden och flytta fram datumen.

Skriptet skriver bara om det som står mellan AUTO-markörerna i index.html
och flyttar klassen "now" i upptrappningstabellen. Allt annat i sidan
(analys, prognos, logg) lämnas orört.

Användning:
  python3 scripts/veckoutfall.py                      # hämtar från Strava-API (miljövariabler nedan)
  python3 scripts/veckoutfall.py --activities a.json  # använder en JSON-lista med Strava-aktiviteter
  python3 scripts/veckoutfall.py --today 2026-12-10   # låtsas att det är ett annat datum (test)

Miljövariabler för API-läget: STRAVA_CLIENT_ID, STRAVA_CLIENT_SECRET, STRAVA_REFRESH_TOKEN.
Med --health (eller HEALTH_EXPORT) läggs också veckosnitt från Apple Health in.
Endast standardbiblioteket används.
"""
from __future__ import annotations

import argparse
import copy
import datetime as dt
import html
import json
import os
import re
import sys
import urllib.parse
import urllib.request
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))  # för halsa.py även med python -I
TZ = ZoneInfo("Europe/Stockholm")

DAGAR = ["Mån", "Tis", "Ons", "Tor", "Fre", "Lör", "Sön"]
MANADER = ["januari", "februari", "mars", "april", "maj", "juni", "juli",
           "augusti", "september", "oktober", "november", "december"]
MAN_KORT = ["jan", "feb", "mar", "apr", "maj", "jun", "jul", "aug", "sep", "okt", "nov", "dec"]

SPORT = {
    "Swim": "sim",
    "Ride": "cykel", "VirtualRide": "cykel", "GravelRide": "cykel", "MountainBikeRide": "cykel", "EBikeRide": "cykel",
    "Run": "lop", "TrailRun": "lop", "VirtualRun": "lop", "Treadmill": "lop",
    "WeightTraining": "styrka", "Workout": "styrka", "Crossfit": "styrka", "Yoga": "styrka",
}
SPORTNAMN = {"sim": "Simning", "cykel": "Cykel", "lop": "Löpning", "styrka": "Styrka"}
IGNORERA = {"Walk", "Hike"}  # promenader räknas inte som träningspass i dashboarden

MARK_VECKA = ("<!-- AUTO:VECKA START -->", "<!-- AUTO:VECKA SLUT -->")
MARK_RUBRIK = ("<!-- AUTO:VECKORUBRIK START -->", "<!-- AUTO:VECKORUBRIK SLUT -->")
MARK_HALSA = ("<!-- AUTO:HALSA START -->", "<!-- AUTO:HALSA SLUT -->")


# ---------- format ----------

def dec(x: float, n: int = 1) -> str:
    return f"{x:.{n}f}".replace(".", ",")


def tid(sek: float) -> str:
    m = sek / 60
    if m < 20:
        return f"{dec(m)} min"
    if m < 60:
        return f"{round(m)} min"
    h, mm = divmod(round(m), 60)
    return f"{h}:{mm:02d}"


def hm(minuter: float) -> str:
    h, m = divmod(round(minuter), 60)
    return f"{h}:{m:02d}"


def kort_datum(d: dt.date) -> str:
    return f"{d.day} {MAN_KORT[d.month - 1]}"


def veckospann(mon: dt.date) -> str:
    son = mon + dt.timedelta(days=6)
    if mon.month == son.month:
        return f"{mon.day}–{son.day} {MANADER[son.month - 1]}"
    return f"{mon.day} {MANADER[mon.month - 1]}–{son.day} {MANADER[son.month - 1]}"


def e(s: str) -> str:
    return html.escape(s, quote=False)


# ---------- plan ----------

def vecko_id(d: dt.date) -> str:
    y, w, _ = d.isocalendar()
    return f"{y}-W{w:02d}"


def veckans_pass(plan: dict, mon: dt.date) -> tuple[list[dict], dict]:
    vid = vecko_id(mon)
    vecka = plan.get("veckor", {}).get(vid, {})
    sessions = copy.deepcopy(vecka.get("sessions") or plan["mall"])
    for key, andr in (vecka.get("andringar") or {}).items():
        for s in sessions:
            days = s.get("days") or [s["day"]]
            if (key == s["sport"]
                    or (key == "lang" and len(days) > 1)
                    or (key == f"{['mon','tis','ons','tor','fre','lor','son'][days[0]-1]}_{s['sport']}")):
                s.update(andr)
    for s in sessions:
        days = s.get("days") or [s["day"]]
        s["datum"] = [mon + dt.timedelta(days=d - 1) for d in days]
    return sessions, vecka


# ---------- matchning ----------

def normalisera(a: dict) -> dict | None:
    """Gör om en Strava-aktivitet (API- eller MCP-format) till ett enhetligt format."""
    typ = a.get("sport_type") or a.get("type")
    if typ in IGNORERA:
        return None
    sport = SPORT.get(typ)
    if not sport:
        return None
    summ = a.get("summary", a)
    start = a.get("start_date_local") or a.get("start_local")
    start = dt.datetime.fromisoformat(start.replace("Z", ""))
    return {
        "id": str(a.get("id")),
        "namn": a.get("name", ""),
        "sport": sport,
        "start": start,
        "datum": start.date(),
        "sek": summ.get("moving_time") or summ.get("elapsed_time") or 0,
        "meter": summ.get("distance") or 0,
        "puls": a.get("average_heartrate") or summ.get("average_heartrate") or summ.get("avg_heartrate"),
        "watt": a.get("average_watts") or summ.get("average_watts") or summ.get("avg_watts"),
    }


def matcha(sessions: list[dict], akt: list[dict]) -> list[dict]:
    """Returnerar aktiviteter som inte matchade något planerat pass (extra pass)."""
    over = []
    akt = sorted(akt, key=lambda a: a["start"])
    # 1) samma dag (eller tillåten flexdag)
    for a in akt:
        kand = [s for s in sessions if s["sport"] == a["sport"] and "utfall" not in s and a["datum"] in s["datum"]]
        if kand:
            kand.sort(key=lambda s: s["datum"].index(a["datum"]))
            kand[0]["utfall"] = a
        else:
            over.append(a)
    # 2) flyttat pass inom veckan: närmaste omatchade pass i samma sport
    extra = []
    for a in over:
        kand = [s for s in sessions if s["sport"] == a["sport"] and "utfall" not in s]
        if kand:
            kand.sort(key=lambda s: abs((s["datum"][0] - a["datum"]).days))
            kand[0]["utfall"] = a
            kand[0]["flyttad"] = not kand[0].get("optional")
        else:
            extra.append(a)
    return extra


# ---------- rendering ----------

def utfall_text(a: dict) -> str:
    delar = []
    if a["sport"] == "sim" and a["meter"]:
        delar.append(f"{round(a['meter'])} m")
    elif a["meter"] >= 100:
        delar.append(f"{dec(a['meter'] / 1000)} km")
    if a["watt"]:
        delar.append(f"{dec(a['watt'])} W")
    if a["puls"]:
        delar.append(f"puls {round(a['puls'])} i snitt")
    return ", ".join(delar)


def rad(datum: dt.date, titel: str, detalj: str, skip: bool) -> str:
    attr = f' data-date="{datum.isoformat()}"' + (' data-calendar-sync="skip"' if skip else "")
    return (f'      <tr{attr}><td><b>{DAGAR[datum.weekday()]}</b><br>'
            f'<time datetime="{datum.isoformat()}">{kort_datum(datum)}</time></td>'
            f'<td>{titel}</td><td>{detalj}</td></tr>')


def rendera_vecka(plan: dict, mon: dt.date, idag: dt.date, akt: list[dict]) -> tuple[str, str, dict]:
    sessions, vecka = veckans_pass(plan, mon)
    veckans = [a for a in akt if mon <= a["datum"] <= mon + dt.timedelta(days=6)]
    extra = matcha(sessions, veckans)

    rader = []  # (datum, ordning, html)
    gen = plan_rest = 0
    n_gen = n_plan = n_miss = 0
    for i, s in enumerate(sessions):
        star = "⭐ " if s.get("key") else ""
        a = s.get("utfall")
        if a:
            n_gen += 1
            gen += a["sek"] / 60
            titel = f"<b>{e(SPORTNAMN[a['sport']])} {tid(a['sek'])} · genomförd</b>"
            if s.get("flyttad"):
                titel = titel.replace("genomförd", f"genomförd, flyttad från {DAGAR[s['datum'][0].weekday()].lower()}")
            detalj = utfall_text(a)
            detalj = (detalj[0].upper() + detalj[1:] + ".") if detalj else "Registrerat i Strava."
            if s.get("kommentar"):
                detalj += " " + e(s["kommentar"])
            rader.append((a["datum"], i, rad(a["datum"], titel, detalj, True)))
            continue
        sista = s["datum"][-1]
        if s["sport"] == "vila":
            rader.append((s["datum"][0], i, rad(s["datum"][0], e(s["title"]), e(s.get("details", "")), True)))
        elif sista < idag:
            if s.get("optional"):
                rader.append((s["datum"][0], i, rad(s["datum"][0], e(s["title"]), "Valfritt, inget registrerat.", True)))
            else:
                n_miss += 1
                rader.append((s["datum"][0], i, rad(s["datum"][0], f"<b>{star}{e(s['title'])} · ej registrerad</b>",
                                                     "Inget pass i Strava. " + e(s.get("details", "")), True)))
        else:
            # Flexpass vars första dag passerat visas på nästa möjliga dag.
            visad = next((d for d in s["datum"] if d >= idag), s["datum"][0])
            if not s.get("optional"):
                n_plan += 1
                plan_rest += s.get("minutes", 0)
            titel = f"<b>{star}{e(s['title'])}</b>" if s["sport"] != "styrka" else e(s["title"])
            rader.append((visad, i, rad(visad, titel, e(s.get("details", "")), bool(s.get("optional")))))
    for j, a in enumerate(extra):
        gen += a["sek"] / 60
        n_gen += 1
        detalj = utfall_text(a)
        detalj = (detalj[0].upper() + detalj[1:] + ". " if detalj else "") + "Fanns inte i planen."
        rader.append((a["datum"], 100 + j,
                      rad(a["datum"], f"<b>{e(SPORTNAMN[a['sport']])} {tid(a['sek'])} · extra</b>", detalj, True)))
    rader.sort(key=lambda r: (r[0], r[1]))

    planerat_total = vecka.get("total") or hm(sum(s.get("minutes", 0) for s in sessions if not s.get("optional")))
    vnr = mon.isocalendar()[1]
    ord_ = lambda n, en, fl: f"{n} {en if n == 1 else fl}"
    delar = [ord_(n_gen, "genomfört", "genomförda")] if n_gen else []
    if n_plan:
        delar.append(ord_(n_plan, "planerat", "planerade"))
    if n_miss:
        delar.append(ord_(n_miss, "ej registrerat", "ej registrerade"))
    note = (f"{(', '.join(delar[:-1]) + ' och ' + delar[-1] if len(delar) > 1 else delar[0]).capitalize()} pass. "
            f"Utfall hittills {hm(gen)}" + (f", kvar enligt plan {hm(plan_rest)}, totalt cirka {hm(gen + plan_rest)}" if plan_rest else "")
            + f" mot planerade ~{planerat_total}. "
            f"Utfallet förs in automatiskt från Strava (rörlig tid), senast {idag.day} {MAN_KORT[idag.month-1]}; datumen flyttas fram varje måndag.")

    block = "\n".join([
        f'  <h3>Vecka {vnr} · {veckospann(mon)} · cirka {planerat_total}</h3>',
        f'  <table aria-label="Daterad träningsplan {veckospann(mon)}">',
        '    <thead><tr><th style="width:115px">Dag / datum</th><th>Pass</th><th>Detaljer</th></tr></thead>',
        '    <tbody>',
        *[r[2] for r in rader],
        '    </tbody>',
        '  </table>',
        f'  <p class="note">{note}</p>',
    ])
    rubrik = f"veckomall från v50 och vecka {veckospann(mon)}"
    return block, rubrik, {"vecka": vecko_id(mon), "genomforda": n_gen, "minuter": round(gen)}


def ersatt(text: str, mark: tuple[str, str], nytt: str) -> str:
    m = re.search(re.escape(mark[0]) + r".*?" + re.escape(mark[1]), text, flags=re.S)
    if not m:
        sys.exit(f"Hittar inte markören {mark[0]} i index.html")
    inne = f"{mark[0]}\n{nytt.rstrip()}\n  {mark[1]}" if "\n" in nytt else f"{mark[0]}{nytt}{mark[1]}"
    return text[:m.start()] + inne + text[m.end():]


def flytta_now(text: str, vid: str) -> str:
    def fix(m):
        tag = m.group(0)
        tag = re.sub(r'\s*class="now"', "", tag)
        if f'data-week="{vid}"' in tag:
            tag = tag.replace("<tr", '<tr class="now"', 1)
        return tag
    return re.sub(r'<tr[^>]*data-week="[^"]+"[^>]*>', fix, text)


# ---------- Strava ----------

def hamta_strava(efter: dt.datetime, fore: dt.datetime) -> list[dict]:
    cid, sec, ref = (os.environ.get(k) for k in ("STRAVA_CLIENT_ID", "STRAVA_CLIENT_SECRET", "STRAVA_REFRESH_TOKEN"))
    if not (cid and sec and ref):
        sys.exit("Saknar STRAVA_CLIENT_ID/STRAVA_CLIENT_SECRET/STRAVA_REFRESH_TOKEN.")
    data = urllib.parse.urlencode({"client_id": cid, "client_secret": sec,
                                   "grant_type": "refresh_token", "refresh_token": ref}).encode()
    with urllib.request.urlopen("https://www.strava.com/oauth/token", data=data, timeout=30) as r:
        tok = json.load(r)
    if tok.get("refresh_token") and tok["refresh_token"] != ref:
        # Strava kan rotera refresh-token. Då måste hemligheten uppdateras, annars slutar synken fungera.
        print("::warning::Strava gav en ny refresh-token. Uppdatera hemligheten STRAVA_REFRESH_TOKEN i repots inställningar.")
    q = urllib.parse.urlencode({"after": int(efter.timestamp()), "before": int(fore.timestamp()), "per_page": 100})
    req = urllib.request.Request(f"https://www.strava.com/api/v3/athlete/activities?{q}",
                                 headers={"Authorization": f"Bearer {tok['access_token']}"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.load(r)


# ---------- main ----------

def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--activities", help="JSON-fil med Strava-aktiviteter i stället för API-anrop")
    p.add_argument("--today", help="Datum att räkna från, ÅÅÅÅ-MM-DD (standard: idag i Stockholm)")
    p.add_argument("--health", default=os.environ.get("HEALTH_EXPORT"),
                   help="Health Auto Export-JSON (fil eller mapp). Utelämnas: Health-raden lämnas orörd.")
    p.add_argument("--endast-halsa", action="store_true",
                   help="Uppdatera bara Health-raden (körs från Macen), rör inte Strava-delen.")
    p.add_argument("--html", default=str(ROOT / "index.html"))
    p.add_argument("--plan", default=str(ROOT / "plan" / "vecka.json"))
    args = p.parse_args()

    idag = dt.date.fromisoformat(args.today) if args.today else dt.datetime.now(TZ).date()
    mon = idag - dt.timedelta(days=idag.weekday())
    plan = json.loads(Path(args.plan).read_text(encoding="utf-8"))

    if args.endast_halsa:
        if not args.health:
            sys.exit("--endast-halsa kräver --health eller HEALTH_EXPORT.")
        import halsa
        path = Path(args.html)
        text = path.read_text(encoding="utf-8")
        ny = ersatt(text, MARK_HALSA, halsa.rendera(halsa.las(args.health), mon, idag) + "\n")
        print("Uppdaterade Health-raden." if ny != text else "Health-raden oförändrad.")
        if ny != text:
            path.write_text(ny, encoding="utf-8")
        return

    if args.activities:
        raw = json.loads(Path(args.activities).read_text(encoding="utf-8"))
        raw = raw.get("activities", raw) if isinstance(raw, dict) else raw
    else:
        start = dt.datetime.combine(mon, dt.time(), TZ)
        raw = hamta_strava(start, start + dt.timedelta(days=7))
    akt = [a for a in (normalisera(x) for x in raw) if a]

    block, rubrik, info = rendera_vecka(plan, mon, idag, akt)
    path = Path(args.html)
    text = path.read_text(encoding="utf-8")
    ny = ersatt(text, MARK_VECKA, block)
    ny = ersatt(ny, MARK_RUBRIK, rubrik)
    ny = flytta_now(ny, info["vecka"])
    if args.health:
        import halsa
        ny = ersatt(ny, MARK_HALSA, halsa.rendera(halsa.las(args.health), mon, idag) + "\n")
    if ny != text:
        path.write_text(ny, encoding="utf-8")
        print(f"Uppdaterade {path.name}: {info}")
    else:
        print(f"Inga ändringar: {info}")


if __name__ == "__main__":
    main()
