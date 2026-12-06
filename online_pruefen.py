"""Prüft, ob die BA-Stellen der Shortlist (Empfehlung bewerben/prüfen) noch online sind.
Antwortet die BA-Schnittstelle mit 404, kommt die Stelle nach daten/offline.csv; shortlist.py
schiebt sie dann ins Blatt "Aussortiert" (Empfehlung "offline"), außer Status ist "beworben".
Schon als offline bekannte Stellen werden nicht noch einmal abgefragt.
Stellen, die online waren, stehen mit Datum in daten/online_geprueft.csv und werden erst nach
PRUEF_ABSTAND_TAGE wieder abgefragt. Der ganze Lauf endet spätestens nach ZEITGRENZE_S Sekunden;
die übrigen Stellen kommen beim nächsten Start dran (die am längsten nicht geprüften zuerst).
Stellen aus Alarm-Mails (Indeed, StepStone, Jobware) lassen sich so nicht prüfen, weil die
Portalseiten nicht ausgelesen werden."""

import csv
import datetime
import sys
import time
from pathlib import Path

import requests

from details import abrufen, offline_lesen, offline_merken

BASIS = Path(__file__).parent
BEWERTUNGEN_DATEI = BASIS / "daten" / "bewertungen.csv"
GEPRUEFT_DATEI = BASIS / "daten" / "online_geprueft.csv"
PRUEFEN = {"bewerben", "prüfen"}
PRUEF_ABSTAND_TAGE = 3
ZEITGRENZE_S = 90


def lese_csv(pfad):
    if not pfad.exists():
        return []
    with open(pfad, encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f, delimiter=";"))


def ist_ba(refnr):
    """BA-Referenznummern sehen aus wie 10000-1234567890-S; Mail- und eigene Funde nicht."""
    return refnr.count("-") >= 2 and refnr[:1].isdigit()


def geprueft_lesen():
    """refnr -> date der letzten Prüfung mit Ergebnis "online"."""
    ergebnis = {}
    for z in lese_csv(GEPRUEFT_DATEI):
        try:
            ergebnis[z["refnr"]] = datetime.date.fromisoformat(z["geprueft"])
        except (KeyError, TypeError, ValueError):
            continue
    return ergebnis


def geprueft_schreiben(geprueft):
    tmp = GEPRUEFT_DATEI.with_suffix(".tmp")
    with open(tmp, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f, delimiter=";")
        w.writerow(["refnr", "geprueft"])
        for refnr, datum in sorted(geprueft.items()):
            w.writerow([refnr, datum.isoformat()])
    tmp.replace(GEPRUEFT_DATEI)


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    start = time.monotonic()
    heute = datetime.date.today()
    offline = offline_lesen()
    geprueft = geprueft_lesen()

    kandidaten, gesehen = [], set()
    for b in lese_csv(BEWERTUNGEN_DATEI):
        refnr = (b.get("refnr") or "").strip()
        if ((b.get("empfehlung") or "").strip().lower() in PRUEFEN and ist_ba(refnr)
                and refnr not in offline and refnr not in gesehen):
            gesehen.add(refnr)
            kandidaten.append(b)
    faellig = [b for b in kandidaten
               if (heute - geprueft.get(b["refnr"].strip(), datetime.date.min)).days >= PRUEF_ABSTAND_TAGE]
    faellig.sort(key=lambda b: geprueft.get(b["refnr"].strip(), datetime.date.min))
    uebersprungen = len(kandidaten) - len(faellig)

    neu_offline, fehler, geprueft_zahl, zeit_um = [], 0, 0, False
    for b in faellig:
        if time.monotonic() - start > ZEITGRENZE_S:
            zeit_um = True
            break
        refnr = b["refnr"].strip()
        try:
            ergebnis = abrufen(refnr)
        except (requests.RequestException, ValueError):
            fehler += 1
            if fehler >= 3:  # Schnittstelle gestört: lieber beim nächsten Start weiter
                break
            continue
        geprueft_zahl += 1
        if ergebnis is None:
            neu_offline.append({"refnr": refnr, "titel": b.get("titel", ""), "firma": b.get("firma", "")})
            geprueft.pop(refnr, None)
        else:
            geprueft[refnr] = heute
        time.sleep(0.2)

    offline_merken(neu_offline)
    geprueft_schreiben(geprueft)
    rest = len(faellig) - geprueft_zahl
    print(f"Online-Prüfung: {geprueft_zahl} BA-Stellen geprüft, {len(neu_offline)} neu offline"
          + (f", {fehler} Abfragen gescheitert" if fehler else "")
          + f", {uebersprungen} in den letzten {PRUEF_ABSTAND_TAGE} Tagen schon geprüft"
          + f", bekannt offline: {len(offline)}.")
    if zeit_um:
        print(f"  Zeitgrenze {ZEITGRENZE_S} s erreicht, {rest} Stellen kommen beim nächsten Start dran.")
    for b in neu_offline:
        print(f"  offline: {b['titel'][:60]} | {b['firma'][:30]}")


if __name__ == "__main__":
    main()
