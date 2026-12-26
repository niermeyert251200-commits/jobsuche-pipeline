"""Tests für die Remote-Ausnahme bei KI-Stellen (Remote/Homeoffice ist in Ordnung, sofern die Stelle
mit KI zu tun hat). Aufruf: .venv/Scripts/python.exe test_remote_ki.py
Ohne Netz und ohne Dateien (Firmen-Sperre wird abgeschaltet)."""

import sys

import vorfilter
from mail_parser import vorfiltern


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    vorfilter._SPERRE = (None, {}, set())  # firmen_check nicht lesen
    fehler = 0

    def pruefe(name, ist, soll):
        nonlocal fehler
        fehler += ist != soll
        print(f"{'ok    ' if ist == soll else 'FEHLER'} {name}: {ist!r}")

    # 1. KI-Erkennung im Titel
    pruefe("KI-Integration", vorfilter.ist_ki_stelle(
        "Quereinsteiger (m/w/d) Prozessautomatisierung und KI-Integration - 100% Remote"), True)
    pruefe("AI Automation", vorfilter.ist_ki_stelle("AI Automation Consultant (m/w/d) Prozesse & KI-Lösungen"), True)
    pruefe("LLM", vorfilter.ist_ki_stelle("LLM Engineer (m/w/d)"), True)
    pruefe("künstliche Intelligenz", vorfilter.ist_ki_stelle("Berater künstliche Intelligenz"), True)
    pruefe("ohne KI", vorfilter.ist_ki_stelle("Prozess- & Automatisierungsberater – Kanzleien"), False)
    pruefe("Wort mit 'ai' (Mainz)", vorfilter.ist_ki_stelle("Business Analyst Mainz"), False)
    pruefe("Support Agent ohne KI", vorfilter.ist_ki_stelle("Support Agent (m/w/d)"), False)

    # 2. BA-Vorfilter: Entfernung
    pruefe("BA: KI-Stelle 300 km bleibt", vorfilter.pruefen(
        {"titel": "AI Consultant (m/w/d) remote", "entfernung_km": "300"}), "")
    pruefe("BA: andere Stelle 300 km fliegt", vorfilter.pruefen(
        {"titel": "Business Analyst (m/w/d) remote", "entfernung_km": "300"}), f"weiter als {vorfilter.MAX_ENTFERNUNG_KM} km")

    # 3. Mail-Vorfilter: Jobware ohne Rhein-Main-Ort
    pruefe("Jobware: KI remote bleibt", vorfiltern(
        {"titel": "KI-Automatisierung Consultant (m/w/d)", "ort": "Home-Office", "quelle": "Jobware"}), "")
    pruefe("Jobware: KI in Hamburg fliegt", vorfiltern(
        {"titel": "KI-Automatisierung Consultant (m/w/d)", "ort": "Hamburg", "quelle": "Jobware"}),
        "Ort zu weit (Jobware)")
    pruefe("Jobware: ohne KI remote fliegt", vorfiltern(
        {"titel": "Business Analyst (m/w/d)", "ort": "Remote", "quelle": "Jobware"}), "Ort zu weit (Jobware)")

    print("\nAlle Tests ok." if not fehler else f"\n{fehler} Fehler.")
    sys.exit(1 if fehler else 0)


if __name__ == "__main__":
    main()
