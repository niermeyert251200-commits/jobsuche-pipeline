"""Ruft für alle Stellen, die der Vorfilter behalten hat, die Details von der
BA-Schnittstelle ab und speichert je Stelle eine Datei daten/details/<refnr>.md."""

import base64
import csv
import datetime
import re
import sys
import time

import requests

from abruf import API_SCHLUESSEL, CSV_DATEI, TIMEOUT
from sicher_schreiben import ersetzen, zeile_abschliessen
from vorfilter import ZIEL_DATEI as VORFILTER_DATEI

DETAIL_URL = "https://rest.arbeitsagentur.de/jobboerse/jobsuche-service/pc/v4/jobdetails/"
DETAIL_ORDNER = CSV_DATEI.parent / "details"
OFFLINE_DATEI = CSV_DATEI.parent / "offline.csv"   # gemeinsam mit online_pruefen.py und shortlist.py
OFFLINE_SPALTEN = ["refnr", "offline_seit", "titel", "firma"]
MAX_FEHLER = 3


def datei_fuer(refnr):
    return DETAIL_ORDNER / (re.sub(r"[^\w-]", "_", refnr) + ".md")


def offline_lesen():
    """refnr -> offline_seit aus daten/offline.csv."""
    if not OFFLINE_DATEI.exists():
        return {}
    with open(OFFLINE_DATEI, encoding="utf-8-sig", newline="") as f:
        return {z["refnr"]: z.get("offline_seit", "") for z in csv.DictReader(f, delimiter=";")}


def offline_merken(zeilen):
    """Hängt Stellen (Dicts mit refnr, titel, firma) an daten/offline.csv an."""
    if not zeilen:
        return
    neu_datei = not OFFLINE_DATEI.exists()
    heute = datetime.date.today().isoformat()
    zeile_abschliessen(OFFLINE_DATEI)
    with open(OFFLINE_DATEI, "a", encoding="utf-8-sig" if neu_datei else "utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=OFFLINE_SPALTEN, delimiter=";")
        if neu_datei:
            w.writeheader()
        for z in zeilen:
            w.writerow({"refnr": z["refnr"], "offline_seit": heute,
                        "titel": z.get("titel", ""), "firma": z.get("firma", "")})


def abrufen(refnr):
    """Holt die Details einer Stelle. Gibt None zurück, wenn es sie nicht mehr gibt (nur bei 404). Eine leere Antwort
    ist ein Fehler: Sie gälte sonst als "offline" oder bliebe als leere Detaildatei für immer liegen."""
    kennung = base64.b64encode(refnr.encode()).decode()
    antwort = requests.get(DETAIL_URL + kennung,
                           headers={"X-API-Key": API_SCHLUESSEL}, timeout=TIMEOUT)
    if antwort.status_code == 404:
        return None
    antwort.raise_for_status()
    daten = antwort.json()
    if not isinstance(daten, dict) or not daten:
        raise ValueError("leere oder unerwartete Antwort der BA")
    return daten


def als_text(zeile, details):
    ja_nein = {True: "ja", False: "nein"}
    eintritt = (details.get("eintrittszeitraum") or {}).get("von") or "keine Angabe"
    return "\n".join([
        f"# {details.get('stellenangebotsTitel') or zeile['titel']}",  # leerer BA-Titel
        "",
        f"- Firma: {details.get('firma') or zeile['firma']}",
        f"- Ort: {zeile['ort']} ({zeile['entfernung_km']} km)",
        f"- Eintritt ab: {eintritt}",
        f"- Homeoffice möglich: {ja_nein.get(details.get('homeofficemoeglich'), 'keine Angabe')}",
        f"- Vertragsdauer: {details.get('vertragsdauer') or 'keine Angabe'}",
        f"- Veröffentlicht: {zeile['veroeffentlicht']}",
        f"- Referenznummer: {zeile['refnr']}",
        f"- Link: {zeile['link']}",
        "",
        "## Anzeigentext",
        "",
        details.get("stellenangebotsBeschreibung") or "keine Angabe",
        "",
    ])


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    if not VORFILTER_DATEI.exists():
        print("daten/vorfilter.csv fehlt. Zuerst vorfilter.py ausführen.")
        sys.exit(1)
    with open(VORFILTER_DATEI, encoding="utf-8-sig", newline="") as f:
        behalten = [z for z in csv.DictReader(f, delimiter=";")
                    if z["vorfilter"] == "behalten"]

    # Schon vorhandene Details und schon als offline bekannte Stellen (404) nicht erneut abrufen.
    offline = offline_lesen()
    offen = [z for z in behalten
             if not datei_fuer(z["refnr"]).exists() and z["refnr"] not in offline]
    print(f"Behaltene Stellen: {len(behalten)}, davon ohne Details: {len(offen)}")

    DETAIL_ORDNER.mkdir(parents=True, exist_ok=True)
    gespeichert, nicht_online, fehler_zahl = 0, [], 0
    for nr, zeile in enumerate(offen):
        if nr > 0:
            time.sleep(1)
        try:
            details = abrufen(zeile["refnr"])
        except (requests.RequestException, ValueError) as fehler:
            # Bereits gespeicherte Dateien bleiben, der nächste Lauf holt die fehlenden nach.
            fehler_zahl += 1
            print(f"Abruf für {zeile['refnr']} gescheitert: {fehler}")
            if fehler_zahl >= MAX_FEHLER:
                print(f"Abbruch nach {MAX_FEHLER} Fehlern, {gespeichert} Stellen gespeichert.")
                break
            continue
        if details is None:
            nicht_online.append(zeile)
            continue
        with ersetzen(datei_fuer(zeile["refnr"]), encoding="utf-8") as f:
            f.write(als_text(zeile, details))
        gespeichert += 1

    offline_merken(nicht_online)  # damit sie beim nächsten Lauf nicht wieder abgefragt werden
    print(f"Gespeichert: {gespeichert}, nicht mehr online: {len(nicht_online)}"
          + (f", {fehler_zahl} Abrufe gescheitert" if fehler_zahl else ""))
    for zeile in nicht_online:
        print(f"  - {zeile['titel']} ({zeile['refnr']})")


if __name__ == "__main__":
    main()
