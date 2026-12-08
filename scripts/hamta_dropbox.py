#!/usr/bin/env python3
"""Hämta Health Auto Exports senaste JSON-filer från Dropbox till en lokal mapp.

Miljövariabler: DROPBOX_APP_KEY, DROPBOX_APP_SECRET, DROPBOX_REFRESH_TOKEN och
DROPBOX_PATH (mappen som appen skriver till, t.ex. "/Health Auto Export/im27").
Filerna sparas i mappen som ges som argument och ska ligga utanför repot.
"""
from __future__ import annotations

import json
import os
import sys
import urllib.parse
import urllib.request
from pathlib import Path

ANTAL = 21  # de senaste filerna räcker för två veckor även med en fil per dag och några extra


def _post(url: str, body: bytes | None, headers: dict) -> bytes:
    req = urllib.request.Request(url, data=body if body is not None else b"", headers=headers, method="POST")
    with urllib.request.urlopen(req, timeout=60) as r:
        return r.read()


def main() -> None:
    if len(sys.argv) != 2:
        sys.exit("Användning: hamta_dropbox.py <målmapp>")
    mal = Path(sys.argv[1])
    mal.mkdir(parents=True, exist_ok=True)
    env = {k: os.environ.get(k) for k in ("DROPBOX_APP_KEY", "DROPBOX_APP_SECRET", "DROPBOX_REFRESH_TOKEN", "DROPBOX_PATH")}
    if not all(env.values()):
        sys.exit("Saknar DROPBOX_APP_KEY/DROPBOX_APP_SECRET/DROPBOX_REFRESH_TOKEN/DROPBOX_PATH.")

    tok = json.loads(_post("https://api.dropboxapi.com/oauth2/token", urllib.parse.urlencode({
        "grant_type": "refresh_token", "refresh_token": env["DROPBOX_REFRESH_TOKEN"],
        "client_id": env["DROPBOX_APP_KEY"], "client_secret": env["DROPBOX_APP_SECRET"]}).encode(),
        {"Content-Type": "application/x-www-form-urlencoded"}))["access_token"]
    auth = {"Authorization": f"Bearer {tok}"}

    svar = json.loads(_post("https://api.dropboxapi.com/2/files/list_folder",
                            json.dumps({"path": env["DROPBOX_PATH"], "recursive": True}).encode(),
                            {**auth, "Content-Type": "application/json"}))
    poster = svar["entries"]
    while svar.get("has_more"):
        svar = json.loads(_post("https://api.dropboxapi.com/2/files/list_folder/continue",
                                json.dumps({"cursor": svar["cursor"]}).encode(),
                                {**auth, "Content-Type": "application/json"}))
        poster += svar["entries"]
    filer = sorted((p for p in poster if p[".tag"] == "file" and p["name"].lower().endswith(".json")),
                   key=lambda p: p["server_modified"])[-ANTAL:]
    if not filer:
        sys.exit(f"Inga JSON-filer i {env['DROPBOX_PATH']}.")
    for i, f in enumerate(filer):
        data = _post("https://content.dropboxapi.com/2/files/download", None,
                     {**auth, "Dropbox-API-Arg": json.dumps({"path": f["id"]}),
                      # Dropbox avvisar urllibs standard-Content-Type på nedladdningar.
                      "Content-Type": "text/plain; charset=dropbox-cors-hack"})
        # Prefix med ordningsnummer så att nyare filer läses sist och vinner för samma dag.
        (mal / f"{i:03d}.json").write_bytes(data)
    print(f"Hämtade {len(filer)} filer från Dropbox.")


if __name__ == "__main__":
    main()
