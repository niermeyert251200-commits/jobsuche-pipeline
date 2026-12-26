"""Ruft Stellen von der Jobsuche-API der Bundesagentur für Arbeit ab
und hängt neue Stellen an daten/stellen.csv an."""

import csv
import re
import sys
import time
from datetime import date
from pathlib import Path

import requests

from konfig import SUCHORT, UMKREIS_KM
from sicher_schreiben import ersetzen

SUCHBEGRIFFE = [
    "Prozessautomatisierung",
    "RPA",
    "Intelligent Automation",
    "Low Code",
    "Power Automate",
    "KI Automatisierung",
    "Business Analyst",
    # weitere, breitere Begriffe:
    "Requirements Engineer",
    "Data Analyst",
    "Prozessmanagement",
    "Prozessmanager",
    "Junior Consultant",
    "Trainee",
    "Product Owner",
    "Inhouse Consultant",
    "Application Manager",
    "IT-Projektmanager",
    "Wirtschaftsinformatik",
]

URL = "https://rest.arbeitsagentur.de/jobboerse/jobsuche-service/pc/v6/jobs"
API_SCHLUESSEL = "jobboerse-jobsuche"  # öffentlicher Schlüssel der BA
LINK_BASIS = "https://www.arbeitsagentur.de/jobsuche/jobdetail/"
CSV_DATEI = Path(__file__).parent / "daten" / "stellen.csv"
SPALTEN = ["refnr", "titel", "firma", "ort", "entfernung_km",
           "veroeffentlicht", "suchbegriffe", "erstmals_gesehen", "link"]


SEITENGROESSE = 100  # mehr erlaubt die Schnittstelle nicht je Aufruf
MAX_SEITEN = 10      # höchstens 1000 Treffer je Suchbegriff
TIMEOUT = (5, 20)    # Verbindungsaufbau, Antwort (Sekunden)


def abrufen(begriff):
    """Holt alle Stellen für einen Suchbegriff, Seite für Seite (je 100), bis die
    Trefferzahl "maxErgebnisse" erreicht ist. Wirft bei Fehlern eine Ausnahme."""
    gesammelt = []
    seite = 1
    while True:
        antwort = requests.get(
            URL,
            headers={"X-API-Key": API_SCHLUESSEL},
            params={
                "was": begriff,
                "wo": SUCHORT,
                "umkreis": UMKREIS_KM,
                "angebotsart": 1,
                "arbeitszeit": "vz",
                "size": SEITENGROESSE,
                "page": seite,
            },
            timeout=TIMEOUT,
        )
        antwort.raise_for_status()
        daten = antwort.json()
        stellen = daten.get("ergebnisliste") or []
        max_ergebnisse = daten.get("maxErgebnisse") or 0
        gesammelt.extend(stellen)
        # Schluss, wenn alles da ist, eine Seite leer kommt oder die BA sich verzählt (Schutz vor Endlosschleife)
        if not stellen or len(gesammelt) >= max_ergebnisse or seite >= MAX_SEITEN:
            break
        seite += 1
        time.sleep(1)
    return gesammelt, max_ergebnisse


OHNE_TITEL = "(ohne Titel)"
DETAIL_ORDNER = CSV_DATEI.parent / "details"   # gleiche Ablage wie details.py


def detaildatei(refnr):
    return DETAIL_ORDNER / (re.sub(r"[^\w-]", "_", refnr) + ".md")


def erste_textzeile(text):
    """Erste Zeile mit Inhalt, ohne Markdown-Zeichen (#, *, >, führendes -, Backslash)."""
    for zeile in (text or "").splitlines():
        zeile = re.sub(r"^[#>\s-]+", "", zeile.replace("\\", "").replace("*", "")).strip()
        if zeile and zeile.lower() != "keine angabe":
            return zeile[:200]
    return ""


def titel_aus_details(refnr, details=None):
    """Anzeigentitel aus der v4-Detailantwort (details) oder aus der gespeicherten Datei
    daten/details/<refnr>.md: Titelfeld, sonst erste Zeile des Anzeigentexts, sonst Beruf."""
    if details is not None:
        return ((details.get("stellenangebotsTitel") or details.get("titel") or "").strip()
                or erste_textzeile(details.get("stellenangebotsBeschreibung"))
                or (details.get("beruf") or "").strip())
    datei = detaildatei(refnr)
    if not datei.exists():
        return ""
    kopf, _, anzeige = datei.read_text(encoding="utf-8").partition("## Anzeigentext")
    zeilen = kopf.splitlines()
    titel = re.sub(r"^#\s*", "", zeilen[0]).strip() if zeilen else ""
    return titel or erste_textzeile(anzeige)


def titel_ergaenzen(zeilen, abrufen_erlaubt=False):
    """Die BA lieferte für einzelne Stellen einen leeren
    stellenangebotsTitel, der Vorfilter (prüft nur den Titel) ließ die Stelle durch. Leere Titel werden
    aus den gespeicherten Details nachgetragen (abrufen_erlaubt: fehlen sie, einmal bei der BA abrufen);
    gibt es nirgends einen Titel, steht "(ohne Titel)" da und die Stelle bleibt zur Prüfung.
    Ändert die Zeilen direkt, gibt die Zahl der nachgetragenen Titel zurück."""
    nachgetragen = 0
    for z in zeilen:
        if (z.get("titel") or "").strip() not in ("", OHNE_TITEL):
            continue
        titel = titel_aus_details(z["refnr"])
        if not titel and abrufen_erlaubt:
            from details import abrufen as details_abrufen  # hier, sonst Kreis-Import
            try:
                antwort = details_abrufen(z["refnr"])
            except (requests.RequestException, ValueError) as fehler:
                print(f"  Titel für {z['refnr']} nicht abrufbar: {fehler}")
                antwort = None
            titel = titel_aus_details(z["refnr"], antwort) if antwort else ""
        if titel:
            print(f"  Titel nachgetragen ({z['refnr']}): {titel}")
            nachgetragen += 1
        z["titel"] = titel or OHNE_TITEL
    return nachgetragen


def ort_von(stelle):
    lokationen = stelle.get("stellenlokationen") or [{}]
    return ((lokationen[0] or {}).get("adresse") or {}).get("ort") or ""  # die BA liefert auch null


def bestehende_lesen():
    if not CSV_DATEI.exists():
        return []
    with open(CSV_DATEI, encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f, delimiter=";"))


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    heute = date.today().isoformat()

    # 1. Alle Begriffe abrufen. Scheitert ein Abruf, wird nichts gespeichert.
    gefunden = {}  # refnr -> Zeile
    for nr, begriff in enumerate(SUCHBEGRIFFE):
        if nr > 0:
            time.sleep(1)
        try:
            stellen, max_ergebnisse = abrufen(begriff)
        except (requests.RequestException, ValueError) as fehler:
            print(f"Abruf für '{begriff}' gescheitert: {fehler}")
            print("Abbruch. stellen.csv bleibt unverändert.")
            sys.exit(1)

        seiten = -(-len(stellen) // SEITENGROESSE) if stellen else 1
        print(f"{begriff}: {len(stellen)} Treffer" + (f" ({seiten} Seiten)" if seiten > 1 else ""))
        if len(stellen) < max_ergebnisse:
            print(f"  Hinweis: {max_ergebnisse} Treffer gemeldet, nur {len(stellen)} erhalten.")

        for stelle in stellen:
            refnr = (stelle or {}).get("referenznummer")
            if not refnr:
                continue
            if refnr in gefunden:
                begriffe = gefunden[refnr]["suchbegriffe"].split(", ")
                if begriff not in begriffe:
                    gefunden[refnr]["suchbegriffe"] += ", " + begriff
                continue
            gefunden[refnr] = {
                "refnr": refnr,
                "titel": stelle.get("stellenangebotsTitel", ""),
                "firma": stelle.get("firma", ""),
                "ort": ort_von(stelle),
                "entfernung_km": stelle.get("entfernung", ""),
                "veroeffentlicht": stelle.get("datumErsteVeroeffentlichung", ""),
                "suchbegriffe": begriff,
                "erstmals_gesehen": heute,
                "link": LINK_BASIS + refnr,
            }

    if not gefunden:
        print("Hinweis: kein einziger Treffer bei allen Suchbegriffen. Hat die BA ihre Schnittstelle geändert?")

    # 2. Mit der bestehenden CSV abgleichen: alte Zeilen bleiben, neue kommen dazu.
    bestehende = bestehende_lesen()
    bekannt = {zeile["refnr"] for zeile in bestehende}
    neue = [zeile for refnr, zeile in gefunden.items() if refnr not in bekannt]
    titel_ergaenzen(bestehende)                    # nur aus gespeicherten Details
    titel_ergaenzen(neue, abrufen_erlaubt=True)    # neue Stellen ohne Titel: Details abrufen

    # 3. Speichern
    CSV_DATEI.parent.mkdir(exist_ok=True)
    with ersetzen(CSV_DATEI) as f:
        schreiber = csv.DictWriter(f, fieldnames=SPALTEN, delimiter=";", extrasaction="ignore")
        schreiber.writeheader()
        schreiber.writerows(bestehende + neue)

    print(f"Eindeutige Stellen: {len(gefunden)}, davon neu: {len(neue)}")


if __name__ == "__main__":
    main()
