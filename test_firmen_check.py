"""Kleine Tests für firmen_check. Aufruf: .venv/Scripts/python.exe test_firmen_check.py
Prüft die Firmen-Schlüssel und (gegen ein Test-Log, nicht das echte) die Sperre je Firma.
Alle Firmennamen sind erfunden."""

import sys

from firmen_check import MAX_PRO_FIRMA, firma_schluessel, ist_frei, zaehlt

GLEICH = [  # (Name A, Name B, gleiche Firma?)
    ("XY Consulting GmbH", "XY Tax GmbH", True),
    ("Musterbau Germany Switzerland Austria", "Musterbau Building Technology & Automation GmbH", True),
    ("Magistrat der Stadt Musterstadt", "Stadt Musterstadt", True),
    # Versicherungs-Generalvertretung ist eine eigene Firma, nicht der Konzern
    ("Beispiel-Versicherung Generalvertretung Max Muster", "Beispiel-Versicherung Asset Management GmbH", False),
    ("Beispiel-Versicherung Generalvertretung Max Muster", "Beispiel-Versicherung SE", False),
    ("Beispiel-Versicherung Asset Management GmbH", "Beispiel-Versicherung SE", True),
    ("Beispiel-Versicherung Generalvertretung Max Muster", "Beispiel-Versicherung Generalvertretung Max Muster", True),
    ("Beispiel-Versicherung Generalvertretung Max Muster", "Beispiel-Versicherung Generalvertretung Erika Muster", False),
    # "VR" ist eine Verbundmarke vieler eigenständiger Firmen
    ("VR Musterzahlung GmbH", "VR Beispiel Finanz AG", False),
    ("VR-Musterzahlung GmbH", "VR Musterzahlung", True),
    ("Volksbank Musterland eG", "VR Musterzahlung GmbH", False),
    # "Digital" allein erkennt keine Firma
    ("Digital Muster GmbH", "Digital Beispiel GmbH", False),
    ("Digital Beispiel GmbH", "Digital Beispiel", True),
    # "Business" allein erkennt keine Firma
    ("Business Muster GmbH", "Deutsche Business Beispiel GmbH", False),
    ("Deutsche Business Beispiel GmbH", "Deutsche Business Beispiel", True),
    ("team to business GmbH", "team to business", True),
]

TEST_LOG = [{"firma": "Beispiel-Versicherung Generalvertretung Max Muster", "stelle": "[Minijob] Büroassistenz"}] * MAX_PRO_FIRMA
SPERRE = [  # (Firma, frei?)
    ("Beispiel-Versicherung Asset Management", True),
    ("Beispiel-Versicherung Generalvertretung Max Muster", False),
]


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    fehler = 0
    for a, b, soll in GLEICH:
        ist = firma_schluessel(a) == firma_schluessel(b)
        fehler += ist != soll
        print(f"{'ok    ' if ist == soll else 'FEHLER'} gleich={soll!s:<5} | {a} / {b}")
    je = {}
    for z in TEST_LOG:
        je.setdefault(firma_schluessel(z["firma"]), []).append(z)
    for firma, soll in SPERRE:
        ist = ist_frei(firma, je)
        fehler += ist != soll
        print(f"{'ok    ' if ist == soll else 'FEHLER'} frei={soll!s:<5} | {firma}")
    # "verworfen" (nie gesendet) zählt nicht, gesendet/vorbereitet schon
    ZAEHLT = [("verworfen 21.11.: Stelle offline, nicht gesendet", False), ("gesendet 18.11. 17:31", True),
              ("vorbereitet 20.11., Welle 14", True), ("", True)]
    for status, soll in ZAEHLT:
        ist = zaehlt({"status": status})
        fehler += ist != soll
        print(f"{'ok    ' if ist == soll else 'FEHLER'} zaehlt={soll!s:<5} | {status!r}")
    gesamt = len(GLEICH) + len(SPERRE) + len(ZAEHLT)
    print(f"{gesamt - fehler}/{gesamt} bestanden")
    return 1 if fehler else 0


if __name__ == "__main__":
    sys.exit(main())
