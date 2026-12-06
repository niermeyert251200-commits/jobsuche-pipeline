"""Hilfe für die Bewertung der Stellen aus Alarm-Mails (Indeed, StepStone, Jobware).

  mail_bewertung.py vorbereiten <ordner> [pakete]
      schreibt die behaltenen, noch unbewerteten Mail-Stellen (ohne BA-Dublette) als
      <ordner>/eingabe_<n>.csv, aufgeteilt in [pakete] Teile (Standard 1)
  mail_bewertung.py uebernehmen <datei.csv> [...]
      prüft fertige Bewertungen (Spalten wie daten/bewertungen.csv, refnr = kennung)
      und hängt neue Zeilen an daten/bewertungen.csv an; schon vorhandene refnr werden übersprungen
  mail_bewertung.py ersetzen <datei.csv> [...]
      wie uebernehmen, ersetzt aber vorhandene Zeilen (Neubewertung mit vollem Anzeigentext,
      gelesen im Browser); dann gilt die Grenze von 7 Punkten nicht

Bewertet wird nur nach Titel, Firma, Ort und Alarmname (Portalseiten werden nicht ausgelesen),
deshalb höchstens 7 Punkte; die Bewertungsvorgabe steht in .claude/agents/stellen-bewerter.md."""

import csv
import os
import sys
from pathlib import Path

BASIS = Path(__file__).parent
BEWERTUNGEN_DATEI = BASIS / "daten" / "bewertungen.csv"
MAIL_DATEI = BASIS / "daten" / "mail_stellen.csv"
EINGABE_SPALTEN = ["kennung", "quelle", "alarm", "titel", "firma", "ort", "erstmals_gesehen", "link"]
EMPFEHLUNGEN = {"bewerben", "prüfen", "aussortieren"}
MAX_PUNKTE = 7


def lese_csv(pfad):
    if not Path(pfad).exists():
        return []
    with open(pfad, encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f, delimiter=";"))


def kopfzeile_bewertungen():
    with open(BEWERTUNGEN_DATEI, encoding="utf-8-sig", newline="") as f:
        return next(csv.reader(f, delimiter=";"))


def vorbereiten(ordner, pakete=1):
    pakete = max(1, pakete)
    bewertet = {z.get("refnr") for z in lese_csv(BEWERTUNGEN_DATEI)}
    offen = [z for z in lese_csv(MAIL_DATEI)
             if z.get("vorfilter") == "behalten" and not z.get("ba_refnr") and z.get("kennung")
             and z["kennung"] not in bewertet]
    ordner = Path(ordner)
    ordner.mkdir(parents=True, exist_ok=True)
    if not offen:
        print("Keine unbewerteten Mail-Stellen.")
        return
    groesse = -(-len(offen) // pakete)
    for i in range(pakete):
        teil = offen[i * groesse:(i + 1) * groesse]
        if not teil:
            continue
        ziel = ordner / f"eingabe_{i + 1}.csv"
        with open(ziel, "w", encoding="utf-8-sig", newline="") as f:
            w = csv.DictWriter(f, fieldnames=EINGABE_SPALTEN, delimiter=";", extrasaction="ignore")
            w.writeheader()
            w.writerows(teil)
        print(f"{ziel}: {len(teil)} Stellen")


def uebernehmen(dateien, ersetzen=False):
    kopf = kopfzeile_bewertungen()
    bewertet = {z.get("refnr") for z in lese_csv(BEWERTUNGEN_DATEI)}
    mail = {z.get("kennung"): z for z in lese_csv(MAIL_DATEI)}
    neu, fehler = [], []
    for datei in dateien:
        for nr, z in enumerate(lese_csv(datei), start=2):
            ort = f"{Path(datei).name} Zeile {nr}"
            if set(kopf) - set(z):
                sys.exit(f"Abbruch: {datei} hat nicht die Spalten {';'.join(kopf)}")
            empfehlung = (z["empfehlung"] or "").strip().lower()
            try:
                punkte = int(z["punkte"])
            except (TypeError, ValueError):
                fehler.append(f"{ort}: Punkte '{z['punkte']}' keine Zahl")
                continue
            if z["refnr"] not in mail:
                fehler.append(f"{ort}: refnr {z['refnr']} ist keine bekannte Mail-Stelle")
                continue
            if empfehlung not in EMPFEHLUNGEN:
                fehler.append(f"{ort}: Empfehlung '{z['empfehlung']}' unbekannt")
                continue
            if z["refnr"] in bewertet and not ersetzen:
                continue
            z["punkte"], z["empfehlung"] = str(punkte if ersetzen else min(punkte, MAX_PUNKTE)), empfehlung
            # Bewerter lassen den Link oft leer; er steht in mail_stellen.csv (Fehler 23.11.2026).
            if "link" in kopf and not (z.get("link") or "").strip():
                z["link"] = mail[z["refnr"]].get("link", "")
            neu.append({k: z.get(k, "") for k in kopf})
            bewertet.add(z["refnr"])
    for f in fehler:
        print("  übersprungen:", f)
    gesperrt = (f"Abbruch: {BEWERTUNGEN_DATEI.name} ist gesperrt (in Excel geöffnet?). "
                "Bitte schließen und noch einmal starten. Nichts geändert.")
    if neu and ersetzen:
        ersatz = {z["refnr"]: z for z in neu}
        alle = lese_csv(BEWERTUNGEN_DATEI)
        geblieben = [ersatz.pop(z.get("refnr"), z) for z in alle]
        # Erst in eine Nebendatei schreiben, dann tauschen: bei einem Abbruch bleibt bewertungen.csv heil.
        temp = BEWERTUNGEN_DATEI.with_name(BEWERTUNGEN_DATEI.name + ".tmp")
        with open(temp, "w", encoding="utf-8-sig", newline="") as f:
            w = csv.DictWriter(f, fieldnames=kopf, delimiter=";", extrasaction="ignore")
            w.writeheader()
            w.writerows(geblieben + list(ersatz.values()))
        try:
            os.replace(temp, BEWERTUNGEN_DATEI)
        except PermissionError:
            temp.unlink(missing_ok=True)
            sys.exit(gesperrt)
    elif neu:
        try:
            # Fehlt am Dateiende der Zeilenumbruch, würde die erste neue Zeile an die letzte angeklebt.
            ohne_umbruch = False
            with open(BEWERTUNGEN_DATEI, "rb") as f:
                if f.seek(0, os.SEEK_END) > 0:
                    f.seek(-1, os.SEEK_END)
                    ohne_umbruch = f.read(1) not in (b"\n", b"\r")
            with open(BEWERTUNGEN_DATEI, "a", encoding="utf-8", newline="") as f:
                if ohne_umbruch:
                    f.write("\r\n")
                csv.DictWriter(f, fieldnames=kopf, delimiter=";").writerows(neu)
        except PermissionError:
            sys.exit(gesperrt)
    zaehlen = {e: sum(1 for z in neu if z["empfehlung"] == e) for e in sorted(EMPFEHLUNGEN)}
    print(f"In daten/bewertungen.csv {'ersetzt/ergänzt' if ersetzen else 'angehängt'}: {len(neu)} ({zaehlen}), Fehler: {len(fehler)}")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    if len(sys.argv) >= 3 and sys.argv[1] == "vorbereiten":
        vorbereiten(sys.argv[2], int(sys.argv[3]) if len(sys.argv) > 3 else 1)
    elif len(sys.argv) >= 3 and sys.argv[1] == "uebernehmen":
        uebernehmen(sys.argv[2:])
    elif len(sys.argv) >= 3 and sys.argv[1] == "ersetzen":
        uebernehmen(sys.argv[2:], ersetzen=True)
    else:
        print(__doc__)
