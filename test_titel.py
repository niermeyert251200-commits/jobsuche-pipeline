"""Tests für das Nachtragen leerer BA-Titel (Fall: BA liefert leeren stellenangebotsTitel).
Aufruf: .venv/Scripts/python.exe test_titel.py
Ohne Netz: der Abruf bei der BA wird durch eine Attrappe ersetzt."""

import sys
import tempfile
from pathlib import Path

import abruf
import details
from vorfilter import pruefen

DATEI_LEER = """#

- Firma: Musterverein e.V.
- Referenznummer: 10000-1234567890-S

## Anzeigentext

# pädagogische Fachkraft / Pflegefachkraft (m/w/d) - Nachtbereitschaft in Musterstadt

Die Wohnanlage Musterstadt ...
"""


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    fehler = 0

    def pruefe(name, ist, soll):
        nonlocal fehler
        fehler += ist != soll
        print(f"{'ok    ' if ist == soll else 'FEHLER'} {name}: {ist!r}")

    with tempfile.TemporaryDirectory() as tmp:
        abruf.DETAIL_ORDNER = Path(tmp)
        abruf.detaildatei("10000-1234567890-S").write_text(DATEI_LEER, encoding="utf-8")
        abruf.detaildatei("1-mit-S").write_text("# Sozialarbeiter (m/w/d)\n\n## Anzeigentext\n\nText", encoding="utf-8")

        # 1. Leerer Titel, Details gespeichert: erste Zeile des Anzeigentexts
        z = {"refnr": "10000-1234567890-S", "titel": "", "firma": "X", "entfernung_km": "28"}
        pruefe("nachgetragen (Zahl)", abruf.titel_ergaenzen([z]), 1)
        pruefe("Titel aus Anzeigentext", z["titel"],
               "pädagogische Fachkraft / Pflegefachkraft (m/w/d) - Nachtbereitschaft in Musterstadt")
        pruefe("Vorfilter mit leerem Titel (vorher)", pruefen({**z, "titel": ""}), "")
        # Titel-Regel (Leitung): nach dem Nachtragen aussortiert
        abruf.detaildatei("7-leiter-S").write_text("# \n\n## Anzeigentext\n\n# Teamleiter (m/w/d)\n", encoding="utf-8")
        z = {"refnr": "7-leiter-S", "titel": "", "firma": "X", "entfernung_km": "5"}
        abruf.titel_ergaenzen([z])
        pruefe("Vorfilter sortiert nach Nachtragen aus", pruefen(z) != "", True)

        # 2. Titel in der Detaildatei vorhanden
        z = {"refnr": "1-mit-S", "titel": "(ohne Titel)"}
        abruf.titel_ergaenzen([z])
        pruefe("Titel aus Kopfzeile", z["titel"], "Sozialarbeiter (m/w/d)")

        # 3. Vorhandener Titel bleibt unangetastet
        z = {"refnr": "1-mit-S", "titel": "Anderer Titel"}
        pruefe("nichts nachgetragen", abruf.titel_ergaenzen([z]), 0)
        pruefe("Titel bleibt", z["titel"], "Anderer Titel")

        # 4. Keine Details, kein Abruf erlaubt: "(ohne Titel)", Stelle bleibt zur Prüfung
        z = {"refnr": "2-ohne-S", "titel": "", "firma": "X", "entfernung_km": "5"}
        abruf.titel_ergaenzen([z])
        pruefe("ohne Titel", z["titel"], abruf.OHNE_TITEL)
        pruefe("bleibt im Vorfilter", pruefen(z), "")

        # 5. Abruf erlaubt (Attrappe): Titelfeld, sonst Anzeigentext, sonst Beruf
        antworten = {
            "3-S": {"stellenangebotsTitel": "Sozialpädagoge ASD"},
            "4-S": {"stellenangebotsTitel": "", "stellenangebotsBeschreibung": "\n**Schulsozialarbeit** (m/w/d)\nmehr"},
            "5-S": {"beruf": "Sozialarbeiter/in"},
            "6-S": None,
        }
        details.abrufen = lambda refnr: antworten[refnr]
        zeilen = [{"refnr": r, "titel": ""} for r in antworten]
        pruefe("abgerufen (Zahl)", abruf.titel_ergaenzen(zeilen, abrufen_erlaubt=True), 3)
        pruefe("Abruf Titelfeld", zeilen[0]["titel"], "Sozialpädagoge ASD")
        pruefe("Abruf Anzeigentext", zeilen[1]["titel"], "Schulsozialarbeit (m/w/d)")
        pruefe("Abruf Beruf", zeilen[2]["titel"], "Sozialarbeiter/in")
        pruefe("Abruf 404", zeilen[3]["titel"], abruf.OHNE_TITEL)

    print("alle bestanden" if not fehler else f"{fehler} FEHLER")
    return 1 if fehler else 0


if __name__ == "__main__":
    sys.exit(main())
