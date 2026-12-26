"""Prüft vor jeder Bewerbung, ob bei dieser Firma schon zu viele Bewerbungen laufen.

Grundlage ist daten/bewerbungen_log.csv (alles, was gesendet ODER vorbereitet ist, zählt mit).
Firmen werden über einen Schlüssel zusammengefasst, damit z. B. "XY Consulting GmbH" und
"XY Tax GmbH" als dieselbe Firma gelten.
Höchstens MAX_PRO_FIRMA Bewerbungen je Firma (bewusste Grenze: nicht wie ein Bot wirken).

Aufrufe:
  firmen_check.py "Firma GmbH" ["Firma 2" ...]   -> je Firma: frei / GESPERRT, mit den bisherigen Bewerbungen
  firmen_check.py --liste                         -> alle Firmen mit Anzahl
Als Modul: from firmen_check import firma_schluessel, bewerbungen_je_firma, ist_frei
Rückgabecode 1, wenn eine der genannten Firmen gesperrt ist.
"""

import csv
import re
import sys
from pathlib import Path

BASIS = Path(__file__).parent
LOG_DATEI = BASIS / "daten" / "bewerbungen_log.csv"
MAX_PRO_FIRMA = 1  # höchstens eine Bewerbung je Firma

RECHTSFORMEN = {"gmbh", "ag", "se", "kg", "kgaa", "co", "mbh", "ev", "e.v.", "ggmbh", "ug", "llp", "ltd", "inc",
                "sarl", "s.a.", "sa", "holding", "group", "gruppe", "germany", "deutschland", "niederlassung",
                "standort", "&", "und", "+", "-", "|"}
# Wörter, die allein keine Firma erkennen lassen: dann zählt das nächste Wort mit
ALLGEMEIN = {"deutsche", "die", "der", "das", "stadt", "magistrat", "kreis", "landkreis", "kreisausschuss",
             "gemeinde", "verein", "dr", "dr.", "des", "am", "an", "im", "von", "für", "zu",
             "st.", "sankt", "the", "bank", "universität", "universitätsklinikum", "klinikum", "hochschule",
             "digital",  # "Digital A" sperrte fälschlich "Digital B"
             "business"}  # "Deutsche Business A" sperrte fälschlich "Business B GmbH"
# Selbstständige Vertretungen/Agenturen eines Versicherers (z. B. "Beispiel-Versicherung Generalvertretung
# Max Muster") sind EIGENE Firmen und sperren den Konzern ("Beispiel-Versicherung Asset Management") nicht. Enthält der Name eines
# dieser Wörter, ist der Schlüssel der ganze bereinigte Name statt nur des ersten Firmenworts.
VERTRETUNG = {"generalvertretung", "generalagentur", "hauptvertretung", "hauptagentur", "versicherungsagentur",
              "versicherungsbüro", "bezirksdirektion", "agentur"}
# Verbundmarken, die viele EIGENSTÄNDIGE Firmen tragen ("VR Muster" ist nicht "VR Beispiel").
# Beginnt der Schlüssel damit, kommt das nächste Wort dazu; "VR-Muster" wird wie "VR Muster" behandelt.
# Ebenso Wörter, mit denen viele fremde Firmen anfangen ("Sparkasse A" ist nicht "Sparkasse B").
VERBUNDMARKEN = {"vr", "sparkasse", "kreissparkasse", "volksbank", "raiffeisenbank", "stadtwerke", "neue", "data",
                 "software", "institut", "kanzlei", "praxis"}


def firma_schluessel(name):
    woerter = [w for w in re.split(r"[\s,/()]+", (name or "").lower()) if w and w not in RECHTSFORMEN]
    if not woerter:
        return ""
    if any(w in VERTRETUNG for w in woerter):
        return " ".join(woerter)
    besonders = [w for w in woerter if w not in ALLGEMEIN]
    teile = besonders[0].split("-", 1) if besonders else []
    if teile and teile[0] in VERBUNDMARKEN:
        rest = ([teile[1]] if len(teile) > 1 and teile[1] else []) + besonders[1:]
        return f"{teile[0]} {rest[0]}" if rest else teile[0]
    # erstes Wort, das die Firma erkennen lässt ("Magistrat der Stadt Musterstadt" -> "musterstadt")
    return besonders[0] if besonders else " ".join(woerter)


def lese_log():
    if not LOG_DATEI.exists():
        return []
    with open(LOG_DATEI, encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f, delimiter=";"))


def zaehlt(b):
    """Zeilen mit Status "verworfen ..." (nie gesendet, z. B. Stelle offline) sperren die Firma nicht;
    gezählt wird nur, was gesendet oder vorbereitet ist (siehe oben)."""
    return not (b.get("status") or "").strip().lower().startswith("verworfen")


def verschickt(b):
    """Status enthält "gesendet", aber nicht nur als "nicht gesendet" ("verworfen: offline, nicht gesendet")."""
    return "gesendet" in re.sub(r"\bnicht gesendet", "", b.get("status") or "", flags=re.I)


def bewerbungen_je_firma():
    je = {}
    for b in lese_log():
        if zaehlt(b):
            je.setdefault(firma_schluessel(b.get("firma")), []).append(b)
    return je


def ist_frei(firma, je=None):
    je = bewerbungen_je_firma() if je is None else je
    schluessel = firma_schluessel(firma)
    # Ohne Firma nie gesperrt: Eine Log-Zeile ohne Firma sperrte sonst alle Mail-Stellen (die prüft der Vorfilter ohne Firma)
    return not schluessel or len(je.get(schluessel, [])) < MAX_PRO_FIRMA


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    je = bewerbungen_je_firma()
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    if sys.argv[1] == "--liste":
        for schluessel, liste in sorted(je.items(), key=lambda x: (-len(x[1]), x[0])):
            print(f"{len(liste)}/{MAX_PRO_FIRMA}  {schluessel:25} {liste[0]['firma']}")
        return 0
    gesperrt = False
    for firma in sys.argv[1:]:
        bisher = je.get(firma_schluessel(firma), [])
        frei = len(bisher) < MAX_PRO_FIRMA
        gesperrt |= not frei
        print(f"{'frei' if frei else 'GESPERRT'} ({len(bisher)}/{MAX_PRO_FIRMA}): {firma}")
        for b in bisher:
            print(f"    {b.get('datum') or ''}  {(b.get('stelle') or '')[:60]}  [{(b.get('status') or '')[:30]}]")
    return 1 if gesperrt else 0


if __name__ == "__main__":
    sys.exit(main())
