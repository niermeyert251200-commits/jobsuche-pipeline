"""Sortiert eindeutig unpassende Stellen aus daten/stellen.csv aus, bevor der
Bewerter sie bekommt. Ergebnis: daten/vorfilter.csv mit Spalten vorfilter und grund."""

import csv
import os
import re
import sys

from abruf import CSV_DATEI, SPALTEN, titel_ergaenzen
from konfig import UMKREIS_KM

ZIEL_DATEI = CSV_DATEI.parent / "vorfilter.csv"
MAX_ENTFERNUNG_KM = UMKREIS_KM

# Je Grund eine Liste regulärer Ausdrücke, geprüft gegen den Titel (ohne Groß/klein).
AUSSCHLUSS = {
    "Technik (SPS, Elektro, Mechatronik)": [
        r"\bSPS\b", r"\bIPC\b", r"\bS7\b", r"Elektro", r"Mechatronik",
        r"Servicetechniker", r"Inbetriebnehmer", r"Eplan",
    ],
    "Berufserfahrung oder Führung verlangt": [
        r"(?<!\()\bSenior\b", r"\bLead\b", r"\bHead of\b", r"\bPrincipal\b",
        r"Leiter", r"Leitung", r"Teamlead", r"Architect", r"Architekt",
        r"Managing Consultant", r"\bDirector\b",
    ],
    # keine Vollzeit-Einstiegsstelle, wie HART in mail_parser.py.
    "Praktikum/Werkstudent/Ausbildung": [
        r"Praktik", r"Werkstudent", r"Werksstudent", r"Ausbildung", r"Duales Studium", r"Abschlussarbeit",
        r"Masterarbeit", r"Bachelorarbeit", r"Minijob", r"Aushilfe",
    ],
    "fachfremd": [
        r"Buchhalter", r"\bSales\b", r"Account Executive", r"Key Account",
    ],
}

# Diese Wörter heben den Ausschluss wegen Erfahrung auf.
EINSTIEG = [r"Junior", r"Einstieg", r"Trainee", r"Absolvent"]
# Vor Ort bevorzugt: "remote" im Titel hebt die Entfernungsgrenze nicht auf.
REMOTE = []
# AUSNAHME: Remote/Homeoffice ist in Ordnung, wenn die Stelle mit KI zu tun hat:
# Stellen mit KI-Bezug im Titel fallen nicht wegen Entfernung/Remote raus.
KI_TITEL = [
    r"\bKI\b", r"\bAI\b", r"künstliche[nr]? Intelligenz", r"artificial intelligence", r"\bLLMs?\b",
    r"\bGenAI\b", r"generative[nr]? (AI|KI)", r"\bAgentic\b", r"\bChatGPT\b", r"Machine Learning",
]
REMOTE_ORT = [r"remote", r"home ?-?office", r"deutschlandweit", r"bundesweit", r"ortsunabhängig"]


def ist_ki_stelle(titel):
    """True, wenn der Titel einen KI-Bezug hat (dann ist Remote/Homeoffice ok)."""
    return trifft(KI_TITEL, titel or "")


def trifft(muster, text):
    return any(re.search(m, text, re.IGNORECASE) for m in muster)


def _firmen_sperre():
    """Firmen, bei denen das Limit (firmen_check.py, 1 je Firma) erreicht ist.
    Gibt (je_firma, refnrs im Log) zurück; scheitert das Lesen, wird nichts gesperrt."""
    try:
        import firmen_check
        je = firmen_check.bewerbungen_je_firma()
        refnrs = {z.get("refnr", "") for z in firmen_check.lese_log()}
        return firmen_check, je, refnrs
    except Exception as fehler:  # Log kaputt o. ä.: Vorfilter läuft trotzdem
        print(f"Hinweis: Firmen-Sperre nicht geprüft ({fehler})")
        return None, {}, set()


_SPERRE = None


def pruefen(zeile):
    """Gibt den Grund zum Aussortieren zurück, oder "" wenn die Stelle bleibt."""
    global _SPERRE
    titel = zeile.get("titel") or ""
    if _SPERRE is None:
        _SPERRE = _firmen_sperre()
    fc, je, refnrs = _SPERRE
    if fc and zeile.get("refnr") not in refnrs and not fc.ist_frei(zeile.get("firma") or "", je):
        return "Firma schon beworben (1 je Firma)"
    try:
        entfernung = float(zeile.get("entfernung_km").replace(",", "."))
    except (AttributeError, ValueError):  # leer, fehlt oder None (zu kurze CSV-Zeile)
        entfernung = 0
    if entfernung > MAX_ENTFERNUNG_KM and not trifft(REMOTE, titel) and not ist_ki_stelle(titel):
        return f"weiter als {MAX_ENTFERNUNG_KM} km"
    for grund, muster in AUSSCHLUSS.items():
        if grund.startswith("Berufserfahrung") and trifft(EINSTIEG, titel):
            continue
        if trifft(muster, titel):
            return grund
    return ""


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    with open(CSV_DATEI, encoding="utf-8-sig", newline="") as f:
        stellen = list(csv.DictReader(f, delimiter=";"))

    # Leere Titel (BA-Lücke) aus den gespeicherten Details nachtragen, sonst "(ohne Titel)";
    # nachgetragene Titel auch in stellen.csv sichern, damit shortlist.py und Co. sie haben.
    if titel_ergaenzen(stellen):
        tmp = CSV_DATEI.with_name(CSV_DATEI.name + ".tmp")
        with open(tmp, "w", encoding="utf-8-sig", newline="") as f:
            schreiber = csv.DictWriter(f, fieldnames=SPALTEN, delimiter=";", extrasaction="ignore")
            schreiber.writeheader()
            schreiber.writerows(stellen)
        try:
            os.replace(tmp, CSV_DATEI)
        except PermissionError:
            tmp.unlink(missing_ok=True)
            print(f"Hinweis: {CSV_DATEI.name} gesperrt, nachgetragene Titel nur in {ZIEL_DATEI.name}.")

    gruende = {}
    for zeile in stellen:
        grund = pruefen(zeile)
        zeile["vorfilter"] = "aussortiert" if grund else "behalten"
        zeile["grund"] = grund
        if grund:
            gruende.setdefault(grund, []).append(zeile["titel"])

    # Erst in eine Nebendatei schreiben, dann tauschen: bei einem Abbruch bleibt die alte Datei heil.
    temp = ZIEL_DATEI.with_name(ZIEL_DATEI.name + ".tmp")
    with open(temp, "w", encoding="utf-8-sig", newline="") as f:
        schreiber = csv.DictWriter(f, fieldnames=SPALTEN + ["vorfilter", "grund"],
                                   delimiter=";", extrasaction="ignore")
        schreiber.writeheader()
        schreiber.writerows(stellen)
    try:
        os.replace(temp, ZIEL_DATEI)
    except PermissionError:
        temp.unlink(missing_ok=True)
        sys.exit(f"Abbruch: {ZIEL_DATEI.name} ist gesperrt (in Excel geöffnet?). Nichts überschrieben.")

    aussortiert = sum(len(titel) for titel in gruende.values())
    print(f"Stellen: {len(stellen)}, behalten: {len(stellen) - aussortiert}, "
          f"aussortiert: {aussortiert}")
    for grund, titel in gruende.items():
        print(f"\n{grund}: {len(titel)}")
        for t in titel:
            print(f"  - {t}")


if __name__ == "__main__":
    main()
