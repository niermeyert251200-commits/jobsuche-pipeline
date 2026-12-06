"""Tests für die Absender-Zuordnung in antworten_pruefen.py (ohne Postfach).
Aufruf: .venv/Scripts/python.exe test_antworten_zuordnung.py
Anlass waren drei Antworten, die liegen blieben: Komma im dekodierten Absendernamen, Absender-Domain mit anderer
Endung als im Log (.de statt .com) und eine Absender-Domain, die nur in antwort_von stand.
Alle Firmen, Adressen und Personen sind erfunden."""

import sys

from antworten_pruefen import bewerbung_passt, bewerbung_passt_schwach, firma_aus_text
from rueckmeldung_art import absender_adresse

BERATUNG = {"datum": "2026-11-26", "firma": "Muster Consulting GmbH", "an": "bewerbung@muster-consulting.de",
            "antwort_von": "muster-consulting.de,recruitee-mail.com",
            "stelle": "Consultant (w/m/d) - Prozess- und IT-Planung Logistik (WMS), Frankfurt am Main"}
TECHNIK = {"datum": "2026-12-04", "firma": "Beispiel Tech GmbH (Beispiel Holding Europe)", "an": "coveto",
           "antwort_von": "beispieltech.com,coveto", "stelle": "Internal Control und QMS Koordinator (m/w/d)"}
GASTRO = {"datum": "2026-12-01", "firma": "Gesellschaftshaus Beispielgarten GmbH & Co. KG",
          "an": "personal@beispielgarten.de",
          "antwort_von": "beispielgarten.de,jobportal-beispiel.de,bg-gastro-beispiel.de",
          "stelle": "[Minijob] Aushilfen/Minijobber (m/w/d) im aktiven Service oder Eindeckservice"}

FAELLE = [
    # (Beschreibung, Ergebnis, soll)
    ("Komma im Namen", bewerbung_passt(
        BERATUNG, absender_adresse("o´muster, erika <e.omuster@muster-consulting.de>")), True),
    ("Domain nur in antwort_von",
     bewerbung_passt(GASTRO, absender_adresse("erika muster <e.muster@bg-gastro-beispiel.de>")), True),
    ("andere Endung: kein voller Treffer", bewerbung_passt(TECHNIK, "m.muster@beispieltech.de"), False),
    ("andere Endung: schwacher Treffer", bewerbung_passt_schwach(TECHNIK, "m.muster@beispieltech.de"), True),
    ("schwach: nicht mitten im Wort", bewerbung_passt_schwach(TECHNIK, "x@sbeispiel.de"), False),
    ("schwach: nicht in der Endung", bewerbung_passt_schwach(TECHNIK, "x@firma.beispiel"), False),
    ("Kurzes Firmenwort nie schwach", bewerbung_passt_schwach(
        {"datum": "2026-11-20", "firma": "ABCD GmbH", "an": "x@join.com", "antwort_von": ""}, "a@abcdtech.de"), False),
    ("Firma im Text", firma_aus_text("Ihre Bewerbung", "Mit freundlichen Grüßen Beispiel Tech GmbH Musterstadt",
                                     [TECHNIK]) is TECHNIK, True),
    ("Firma nicht im Text", firma_aus_text("Newsletter", "Angebote der Woche", [TECHNIK]) is None, True),
]


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    fehler = 0
    for name, ist, soll in FAELLE:
        ok = ist == soll
        fehler += not ok
        print(f"{'ok    ' if ok else 'FEHLER'} {name}: soll {soll}, ist {ist}")
    print(f"{len(FAELLE) - fehler}/{len(FAELLE)} bestanden")
    return 1 if fehler else 0


if __name__ == "__main__":
    sys.exit(main())
