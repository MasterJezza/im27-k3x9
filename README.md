# im27

## Automatiskt veckoutfall

`scripts/veckoutfall.py` för in veckans pass från Strava i veckoschemat och flyttar fram datumen varje måndag. Det skriver bara om det som står mellan `AUTO`-markörerna i `index.html` och flyttar markeringen av aktuell vecka i upptrappningstabellen. Analys, prognos och logg skrivs fortfarande för hand.

- **Planen** ligger i `plan/vecka.json`: en veckomall plus veckor med egna pass eller ändringar. Ändra där, inte i tabellen.
- **Automatiken** körs av `.github/workflows/veckoutfall.yml` 05:30 och 22:30 och committar till `main` när något ändrats. Den kräver tre hemligheter i repots inställningar: `STRAVA_CLIENT_ID`, `STRAVA_CLIENT_SECRET`, `STRAVA_REFRESH_TOKEN` (med behörigheten `activity:read_all`).
- **Lokalt** går det också: `python3 scripts/veckoutfall.py --activities export.json`, där filen är en lista med Strava-aktiviteter, till exempel från `strava_sync.py`.
- **Apple Health** (valfritt): Health Auto Export sparar en JSON-fil med dagsvärden (Summarize Data per dag) i Dropbox. Jobbet hämtar de senaste filerna till en tillfällig mapp utanför repot och skriver veckosnitt för vilopuls, HRV, sömn och senaste vikt under veckans tabell. Kräver hemligheterna `DROPBOX_APP_KEY`, `DROPBOX_APP_SECRET`, `DROPBOX_REFRESH_TOKEN` och variabeln `DROPBOX_PATH`. Saknas de hoppas Health-delen över. Lokalt: `--health mapp-eller-fil.json`.
- **Test:** `python3 -m unittest discover -s tests`.

Matchning: ett pass räknas som genomfört när en aktivitet i samma sport finns samma dag (långpasset får ligga lör eller sön). Ett pass som gjorts en annan dag i veckan markeras som flyttat; pass utan plan visas som extra. Promenader räknas inte. Ett planerat pass som inte syns i Strava dagen efter markeras "ej registrerad".
