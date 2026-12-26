"""Erzeugt ausgabe/shortlist.xlsx aus daten/bewertungen.csv und daten/stellen.csv.
Blatt "Shortlist": Empfehlung bewerben oder prüfen, Blatt "Aussortiert": der Rest,
Blatt "Beworben": alle Bewerbungen aus daten/bewerbungen_log.csv mit Rückmeldung und Tagen seit Versand.
Stellen mit gesendeter Bewerbung bekommen in der Shortlist automatisch den Status "beworben".
Status und Notiz aus einer vorhandenen shortlist.xlsx werden je refnr übernommen."""

import csv
import datetime
import os
import re
import shutil
import sys
from pathlib import Path

from openpyxl import Workbook, load_workbook
from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.datavalidation import DataValidation

from firmen_check import firma_schluessel, verschickt
from konfig import SUCHORT

BASIS = Path(__file__).parent
STELLEN_DATEI = BASIS / "daten" / "stellen.csv"
BEWERTUNGEN_DATEI = BASIS / "daten" / "bewertungen.csv"
DETAILS_ORDNER = BASIS / "daten" / "details"
ZIEL_DATEI = BASIS / "ausgabe" / "shortlist.xlsx"
TEMP_DATEI = BASIS / "ausgabe" / "shortlist.neu.xlsx"

STATUS_WERTE = ["offen", "beworben", "Absage", "uninteressant"]
SHORTLIST_EMPFEHLUNGEN = {"bewerben", "prüfen"}
FARBEN = {
    "bewerben": PatternFill("solid", fgColor="C6EFCE"),
    "prüfen": PatternFill("solid", fgColor="FFEB9C"),
}
VERTRAG_TEXT = {
    "BEFRISTET": "befristet",
    "UNBEFRISTET": "unbefristet",
    "KEINE_ANGABE": "keine Angabe",
}

# Spalte -> Breite; Plus, Minus und Fazit werden umgebrochen.
SPALTEN = [
    ("Rang", 6), ("Punkte", 8), ("Empfehlung", 13), ("KI-Bezug", 16), ("Plattform", 16), ("Titel", 40), ("Firma", 28),
    ("Ort", 20), ("km", 6), ("online seit", 12), ("Tage online", 8), ("neu", 6), ("Vertrag", 13),
    ("Plus", 55), ("Minus", 55), ("Fazit", 55), ("Link", 14),
    ("Status", 14), ("Notiz", 30), ("refnr", 24),
]
UMBRUCH = {"Plus", "Minus", "Fazit"}

# KI-Bezug : Stellen mit KI- bzw. Automatisierungsbezug im Titel oder im Anzeigentext
# rücken bei gleicher Punktzahl nach oben. Stufe 2 = KI, 1 = Automatisierung, 0 = nichts erkannt.
KI_MUSTER = [r"\bKI\b", r"\bAI\b", r"künstliche[nrs]? Intelligenz", r"artificial intelligence", r"\bLLMs?\b",
             r"\bGenAI\b", r"generative[nr]? (AI|KI)", r"\bagent(en|ic)?\b", r"KI-\w+", r"\bChatGPT\b",
             r"\bCopilot\b", r"machine learning", r"\bRAG\b", r"sprachmodell", r"\bOpenAI\b", r"\bClaude\b"]
AUTO_MUSTER = [r"automatisier", r"\bautomation\b", r"\bRPA\b", r"power automate", r"\bn8n\b", r"low[- ]?code",
               r"workflow", r"\bpython\b", r"process mining", r"celonis", r"digitalisierung"]
KI_STUFE_TEXT = {2: "KI", 1: "Automatisierung", 0: ""}


def anzahl_treffer(muster, text):
    return sum(len(re.findall(m, text, re.IGNORECASE)) for m in muster)


def detaildatei(refnr):
    """Gleiche Umwandlung wie details.py: "/" und "." im Dateinamen werden zu "_"."""
    return DETAILS_ORDNER / (re.sub(r"[^\w-]", "_", refnr) + ".md")


def ki_stufe(z):
    """2, wenn KI im Titel steht oder mindestens 2 KI-Treffer im Anzeigentext/in der Bewertung; 1 bei Automatisierung."""
    titel = z.get("Titel", "")
    text = " ".join([z.get("Plus", ""), z.get("Minus", ""), z.get("Fazit", "")])
    datei = detaildatei(z["refnr"])
    if datei.exists():
        text += " " + datei.read_text(encoding="utf-8", errors="ignore")
    if anzahl_treffer(KI_MUSTER, titel) or anzahl_treffer(KI_MUSTER, text) >= 2:
        return 2
    if anzahl_treffer(AUTO_MUSTER, titel) or anzahl_treffer(AUTO_MUSTER + KI_MUSTER, text) >= 2:
        return 1
    return 0


# Alter der Anzeige : Datum der ersten Veröffentlichung bei der BA farbig.
NEU_TAGE = 3  # so lange nach dem ersten Auftauchen bei uns gilt eine Stelle als "NEU"
ALTER_STUFEN = [  # (bis Tage, Füllung, Schrift)
    (7, PatternFill("solid", fgColor="00B050"), Font(bold=True, color="FFFFFF")),     # frisch: kräftig grün
    (30, PatternFill("solid", fgColor="A9D08E"), Font(bold=True)),                    # bis 1 Monat: hellgrün
    (90, None, Font(bold=True)),                                                      # bis 3 Monate: normal
    (10**6, PatternFill("solid", fgColor="BFBFBF"), Font(bold=True, color="595959")),  # älter: grau
]


def tage_seit(iso):
    """Tage seit einem Datum im Format JJJJ-MM-TT; leer, wenn es fehlt."""
    try:
        return (datetime.date.today() - datetime.date.fromisoformat(iso[:10])).days
    except (TypeError, ValueError):
        return ""


def markiere_alter(blatt, zeile, spalte, z):
    """Färbt "online seit" und "Tage online" nach Alter, schreibt das Datum als echtes Excel-Datum."""
    datum_zelle = blatt.cell(zeile, spalte["online seit"])
    tage_zelle = blatt.cell(zeile, spalte["Tage online"])
    try:
        datum_zelle.value = datetime.date.fromisoformat(z["veröffentlicht"][:10])
        datum_zelle.number_format = "DD.MM.YYYY"
    except (TypeError, ValueError):
        pass
    if z["Tage"] != "":
        for grenze, fuellung, schrift in ALTER_STUFEN:
            if z["Tage"] <= grenze:
                for zelle in (datum_zelle, tage_zelle):
                    if fuellung:
                        zelle.fill = fuellung
                    zelle.font = schrift
                break
    if z["neu"]:
        neu_zelle = blatt.cell(zeile, spalte["neu"])
        neu_zelle.fill = PatternFill("solid", fgColor="C00000")
        neu_zelle.font = Font(bold=True, color="FFFFFF")


def nur_zur_ansicht(blatt):
    """Blatt "Neueste zuerst": Status/Notiz nur anzeigen, damit sie nur im Blatt Shortlist gepflegt werden."""
    for zelle in blatt[1]:
        if zelle.value in ("Status", "Notiz"):
            zelle.value = f"{zelle.value} (bitte im Blatt Shortlist ändern)"
    blatt.data_validations.dataValidation = []


def lese_csv(pfad):
    with open(pfad, encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f, delimiter=";", restval=""))  # zu kurze Zeile: leer statt None


def lese_vertrag(refnr):
    """Liest 'Vertragsdauer' aus daten/details/<refnr>.md; leer, wenn Datei oder Feld fehlt."""
    datei = detaildatei(refnr)
    if not datei.exists():
        return ""
    treffer = re.search(r"^- Vertragsdauer:\s*(\S+)", datei.read_text(encoding="utf-8"), re.M)
    return VERTRAG_TEXT.get(treffer.group(1), treffer.group(1)) if treffer else ""


# Plattform, Offline-Stellen und Mail-Stellen 
MAIL_DATEI = BASIS / "daten" / "mail_stellen.csv"
OFFLINE_DATEI = BASIS / "daten" / "offline.csv"   # von online_pruefen.py
LOG_DATEI = BASIS / "daten" / "bewerbungen_log.csv"


def lese_csv_oder_leer(pfad):
    return lese_csv(pfad) if pfad.exists() else []


def lese_mail_stellen():
    """kennung -> Zeile aus daten/mail_stellen.csv (Stellen aus Alarm-Mails)."""
    return {z["kennung"]: z for z in lese_csv_oder_leer(MAIL_DATEI)}


def orte_vereint(a, b):
    """Gleiche Stelle an zwei Orten: beide nennen, sonst entscheidet der zufällig zuerst gesehene."""
    return a if (b or "").lower() in (a or "").lower() else ", ".join(o for o in (a, b) if o)


def quelle_und_offline(zeilen, mail_stellen, eintraege):
    """Ergänzt je Zeile die Plattform (BA, Indeed, StepStone, Jobware, manuell; mehrere mit "+"),
    füllt Ort/Datum für Mail-Stellen und schiebt offline gegangene BA-Stellen nach "Aussortiert".
    Stellen, auf die schon beworben wurde, bleiben in der Shortlist und bekommen nur einen Hinweis.
    Gibt (Anzahl offline aussortiert, Anzahl offline aber beworben) zurück."""
    auch_per_mail, orte_per_mail = {}, {}
    for m in mail_stellen.values():
        if m.get("ba_refnr"):
            auch_per_mail.setdefault(m["ba_refnr"], set()).add(m["quelle"])
            orte_per_mail.setdefault(m["ba_refnr"], []).append(m["ort"])
    offline = {z.get("refnr"): z.get("offline_seit") or "" for z in lese_csv_oder_leer(OFFLINE_DATEI)}
    beworben = {z.get("refnr") for z in lese_csv_oder_leer(LOG_DATEI)}
    raus, behalten = 0, 0
    for z in zeilen:
        m = mail_stellen.get(z["refnr"])
        if m:
            # Datum = erstes Auftauchen in einer Alarm-Mail (das Portal nennt kein Veröffentlichungsdatum)
            z["Quelle"] = m["quelle"]
            z["Ort"] = z["Ort"] or m["ort"]
            z["veröffentlicht"] = m["erstmals_gesehen"]
            z["Tage"] = tage_seit(m["erstmals_gesehen"])
            z["neu"] = "NEU" if z["Tage"] in range(NEU_TAGE) else ""
            if m.get("vorfilter") == "aussortiert" and z["Empfehlung"] != "aussortieren":
                z["Empfehlung"], z["Punkte"] = "aussortieren", min(z["Punkte"], 3)
                z["Fazit"] = f"Vorfilter: {m.get('grund', '')}. {z['Fazit']}"
        elif z["Quelle"] == "BA" and z["refnr"] in auch_per_mail:
            z["Quelle"] = " + ".join(["BA"] + sorted(auch_per_mail[z["refnr"]]))
            for ort in orte_per_mail[z["refnr"]]:
                z["Ort"] = orte_vereint(z["Ort"], ort)
        if z["refnr"] in offline:
            try:
                seit = datetime.date.fromisoformat(offline[z["refnr"]][:10]).strftime("%d.%m.%Y")
            except ValueError:  # offline_seit leer oder kaputt
                seit = offline[z["refnr"]] or "Datum unbekannt"
            status = (eintraege.get(z["refnr"]) or (None, None))[0]
            if z["refnr"] in beworben or status in ("beworben", "Absage"):
                z["Fazit"] = f"Anzeige offline (festgestellt {seit}), beworben. {z['Fazit']}"
                behalten += 1
            elif z["Empfehlung"] in SHORTLIST_EMPFEHLUNGEN:
                z["Empfehlung"] = "offline"
                z["offline_seit"] = offline[z["refnr"]][:10]
                z["Fazit"] = f"Anzeige nicht mehr bei der BA online (festgestellt {seit}). {z['Fazit']}"
                raus += 1
    return raus, behalten


def stellen_schluessel(z):
    """Titel ohne (m/w/d) und Satzzeichen; bei abgeschnittenen Titeln ("...") zählt der Anfang."""
    # nur echte Zusätze: "(Finance)" und "(Marketing)" fangen auch mit f und m an, sind aber zwei Stellen
    titel = re.sub(r"\((?:[mwdfxi]{1,4}\b|k\.?\s?a\b|gn\b|all\b|männlich|weiblich|divers)[/|,\s\w.*:-]*\)", "", z["Titel"].lower())
    return re.sub(r"[^a-zäöüß0-9]+", "", titel.replace("...", "").replace("…", ""))


FIRMA_ALLGEMEIN = {"gmbh", "ggmbh", "verein", "stadt", "magistrat", "kreisausschuss", "gemeinnuetzige",
                   "gemeinnützige", "deutschland", "bank", "und", "der", "die", "das", "für", "mbh", "gmbh", "ggmbh", "evangelischer", "evangelische", "katholische", "service",
                   "solutions", "solution", "systems", "system", "systeme", "software", "digital", "technology",
                   "technologies", "tech", "international", "europe", "germany", "management", "partner", "beratung",
                   "engineering", "business", "institut", "sparkasse", "volksbank", "stadtwerke", "deutsche",
                   "services", "gruppe", "group", "holding", "consulting", "landkreis", "kreis", "hessen"}


def firma_woerter(firma):
    return {w for w in re.findall(r"[a-zäöüß0-9]+", firma.lower()) if len(w) >= 3 and w not in FIRMA_ALLGEMEIN}


def gleiche_stelle(a, b):
    ta, tb = stellen_schluessel(a), stellen_schluessel(b)
    kurz, lang = sorted((ta, tb), key=len)
    if len(kurz) < 12 or not lang.startswith(kurz):
        return False
    if kurz != lang and "..." not in a["Titel"] + b["Titel"] and "…" not in a["Titel"] + b["Titel"]:
        return False  # unterschiedlich lang, aber keiner abgeschnitten: verschiedene Titel
    if firma_schluessel(a["Firma"]) and firma_schluessel(a["Firma"]) == firma_schluessel(b["Firma"]):
        return True
    # Ein gemeinsamer Ort macht keine gemeinsame Firma ("Sparkasse Musterstadt" / "Musterstadt School")
    orte = set(re.findall(r"[a-zäöüß0-9]+", f"{SUCHORT} {a.get('Ort') or ''} {b.get('Ort') or ''}".lower()))
    fa, fb = firma_woerter(a["Firma"]) - orte, firma_woerter(b["Firma"]) - orte
    return any(x.startswith(y) or y.startswith(x) for x in fa for y in fb)


def doppelte_zusammenfassen(zeilen, eintraege, mail_stellen):
    """Fasst eine Stelle aus Alarm-Mails mit derselben Stelle aus BA oder einer anderen Alarm-Mail
    zusammen (gleicher Titel, gemeinsames markantes Firmenwort). BA-Stellen untereinander werden nie
    zusammengefasst. Die Plattformen aller Treffer stehen dann gemeinsam in "Plattform".
    Mail-Zeilen mit Status/Notiz bleiben immer. Gibt die Anzahl entfernter Zeilen zurück."""
    behalten, weg = [], 0
    # zuerst BA und eigene Funde, dann Mail-Stellen nach Punkten
    reihenfolge = sorted(zeilen, key=lambda z: (z["refnr"] in mail_stellen, -z["Punkte"]))
    for z in reihenfolge:
        ziel = None
        status, notiz = eintraege.get(z["refnr"]) or (None, None)
        if z["refnr"] in mail_stellen and status in (None, "offen") and not notiz:
            # Kam die Stelle nach dem Offline-Tag der BA-Anzeige noch per Mail, ist sie dort weiter offen
            zuletzt = mail_stellen[z["refnr"]].get("zuletzt_gesehen") or ""
            ziel = next((k for k in behalten if gleiche_stelle(z, k)
                         and not (k.get("offline_seit") and zuletzt > k["offline_seit"])), None)
        if ziel is None:
            behalten.append(z)
            continue
        ziel["Ort"] = orte_vereint(ziel.get("Ort"), z.get("Ort"))
        for q in z["Quelle"].split(" + "):
            if q not in ziel["Quelle"].split(" + "):
                ziel["Quelle"] += " + " + q
        weg += 1
    behalten_ids = {id(k) for k in behalten}  # Identität wie vorher "z is k", aber ohne Doppelschleife
    zeilen[:] = [z for z in zeilen if id(z) in behalten_ids]
    return weg


def zahl(text, standard):
    try:
        return int(text)
    except (TypeError, ValueError):
        return standard


def aufzaehlung(*texte):
    return "\n".join(f"• {t.strip()}" for t in texte if t and t.strip())


def sortieren(zeilen):
    """Punkte absteigend, KI-Bezug absteigend, veröffentlicht absteigend, km aufsteigend (stabil von hinten)."""
    zeilen.sort(key=lambda z: z["km"] if z["km"] != "" else 10**6)
    zeilen.sort(key=lambda z: z["veröffentlicht"], reverse=True)
    zeilen.sort(key=lambda z: z.get("KI", 0), reverse=True)
    zeilen.sort(key=lambda z: z["Punkte"], reverse=True)
    return zeilen


def lese_eintraege():
    """Status und Notiz je refnr aus der vorhandenen Datei; beide Blätter."""
    eintraege = {}
    if not ZIEL_DATEI.exists():
        return eintraege
    try:
        mappe = load_workbook(ZIEL_DATEI, read_only=True)
    except Exception as fehler:
        sys.exit(f"Abbruch: Vorhandene {ZIEL_DATEI.name} nicht lesbar ({fehler}). "
                 "Nichts überschrieben, damit Status und Notiz nicht verloren gehen.")
    for blatt in mappe.worksheets:
        zeilen = blatt.iter_rows(values_only=True)
        kopf = next(zeilen, None)
        if not kopf or not {"refnr", "Status", "Notiz"} <= set(kopf):
            continue
        i_ref, i_status, i_notiz = (kopf.index(n) for n in ("refnr", "Status", "Notiz"))
        for z in zeilen:
            if z[i_ref]:
                eintraege[str(z[i_ref])] = (z[i_status], z[i_notiz])
    mappe.close()
    return eintraege


RUECKMELDUNG_DATEI = BASIS / "daten" / "rueckmeldungen_arbeitgeber.csv"
NACHFASSEN_TAGE = 14  # so lange ohne Antwort: Hinweis "nachfassen?"
BEWORBEN_SPALTEN = [("gesendet am", 12), ("Tage seit Versand", 9), ("Firma", 30), ("Stelle", 45),
                    ("Weg", 20), ("Stand", 16), ("Rückmeldung", 40), ("Hinweis", 26), ("Punkte", 8),
                    ("Status im Log", 40), ("Ordner", 40), ("refnr", 24)]


def gesendet_am(b):
    """Versanddatum aus der Log-Zeile: "gesendet 10.11. ..." oder "gesendet 13:14" (dann Spalte datum)."""
    if not verschickt(b):
        return ""
    status = re.sub(r"\bnicht gesendet", "", b["status"], flags=re.I)
    log_datum = (b.get("datum") or "")[:10]
    try:
        basis = datetime.date.fromisoformat(log_datum)
    except ValueError:
        basis = None
    treffer = re.search(r"gesendet (\d{1,2})\.(\d{1,2})\.", status)
    if treffer:
        jahr = basis.year if basis else datetime.date.today().year
        try:
            gesendet = datetime.date(jahr, int(treffer[2]), int(treffer[1]))
        except ValueError:  # z. B. "gesendet 31.02."
            return log_datum if basis else ""
        # Vorbereitet am 30.12., "gesendet 02.01." -> Folgejahr
        if basis and (basis - gesendet).days > 180:
            gesendet = gesendet.replace(year=jahr + 1)
        # Am 02.01. nachgetragen, "gesendet 30.12." -> Vorjahr
        elif basis and (gesendet - basis).days > 180:
            gesendet = gesendet.replace(year=jahr - 1)
        return gesendet.isoformat()
    return log_datum if basis else ""


def beworben_refnrs():
    return {b["refnr"] for b in lese_csv_oder_leer(LOG_DATEI) if gesendet_am(b)}


def zeile_anhaengen(blatt, werte):
    """Fremder Text bleibt Text: Steuerzeichen brechen sonst das Speichern ab, "=..." wird zur Excel-Formel."""
    blatt.append([ILLEGAL_CHARACTERS_RE.sub(" ", w) if isinstance(w, str) else w for w in werte])
    for zelle in blatt[blatt.max_row]:
        if zelle.data_type == "f":
            zelle.data_type = "s"


def schreibe_beworben(blatt, bewertungen):
    punkte = {b["refnr"]: zahl(b["punkte"], "") for b in bewertungen}
    antworten = {}
    for r in lese_csv_oder_leer(RUECKMELDUNG_DATEI):
        antworten.setdefault(r["firma"], []).append(r)
    zeilen = []
    for b in lese_csv_oder_leer(LOG_DATEI):
        datum = gesendet_am(b)
        tage = tage_seit(datum) if datum else ""
        mails = sorted(antworten.get(b["firma"], []), key=lambda r: r["mail_datum"])
        if mails:
            letzte = mails[-1]
            rueck = f"{letzte['mail_datum'][:10]}: {letzte['art']} ({letzte['betreff'][:60]})"
        else:
            rueck = "keine" if datum else ""
        hinweis = ""
        if datum and not mails and isinstance(tage, int) and tage >= NACHFASSEN_TAGE:
            hinweis = f"{tage} Tage ohne Antwort: nachfassen?"
        elif not datum:
            hinweis = "noch nicht abgeschickt"
        zeilen.append([datum, tage, b["firma"], b["stelle"], b["weg"],
                       "beworben" if datum else "vorbereitet", rueck, hinweis,
                       punkte.get(b["refnr"], ""), b["status"], b["ordner"], b["refnr"]])
    zeilen.sort(key=lambda z: (z[0] == "", z[0]), reverse=False)
    zeilen = [z for z in zeilen if z[0]][::-1] + [z for z in zeilen if not z[0]]
    blatt.append([n for n, _ in BEWORBEN_SPALTEN])
    for zelle in blatt[1]:
        zelle.font = Font(bold=True, color="FFFFFF")
        zelle.fill = PatternFill("solid", fgColor="305496")
        zelle.alignment = Alignment(vertical="center", wrap_text=True)
    gruen, gelb, grau, lila = (PatternFill("solid", fgColor=f) for f in ("C6EFCE", "FFEB9C", "EDEDED", "E4DFEC"))
    for z in zeilen:
        zeile_anhaengen(blatt, z)
        zeile = blatt.max_row
        if z[0]:
            zelle = blatt.cell(zeile, 1)
            zelle.value = datetime.date.fromisoformat(z[0])
            zelle.number_format = "DD.MM.YYYY"
        fuellung = grau if not z[0] else (gruen if z[6] not in ("", "keine") else (gelb if z[7] else None))
        for i in range(1, len(BEWORBEN_SPALTEN) + 1):
            zelle = blatt.cell(zeile, i)
            zelle.alignment = Alignment(vertical="top", wrap_text=i in (4, 7, 10))
            if fuellung:
                zelle.fill = fuellung
        if str(z[4]).startswith("KI-Agentur"):  # Initiativbewerbungen (weg "KI-Agentur ...") lila
            blatt.cell(zeile, 5).fill = lila
            blatt.cell(zeile, 5).font = Font(bold=True)
    for i, (_, breite) in enumerate(BEWORBEN_SPALTEN, start=1):
        blatt.column_dimensions[get_column_letter(i)].width = breite
    blatt.freeze_panes = "A2"
    blatt.auto_filter.ref = blatt.dimensions
    return sum(1 for z in zeilen if z[0]), sum(1 for z in zeilen if not z[0])


def schreibe_blatt(blatt, zeilen, eintraege):
    blatt.append([name for name, _ in SPALTEN])
    for zelle in blatt[1]:
        zelle.font = Font(bold=True, color="FFFFFF")
        zelle.fill = PatternFill("solid", fgColor="305496")
        zelle.alignment = Alignment(vertical="center", wrap_text=True)

    spalte = {name: i + 1 for i, (name, _) in enumerate(SPALTEN)}
    for rang, z in enumerate(zeilen, start=1):
        status, notiz = eintraege.get(z["refnr"], (None, None))
        if not str(status or "").strip():  # eigener Text wie "Einladung" bleibt stehen
            status = "offen"
        zeile_anhaengen(blatt, [
            rang, z["Punkte"], z["Empfehlung"], KI_STUFE_TEXT[z.get("KI", 0)], z["Quelle"], z["Titel"], z["Firma"], z["Ort"], z["km"],
            z["veröffentlicht"], z["Tage"], z["neu"], z["Vertrag"], z["Plus"], z["Minus"], z["Fazit"],
            "Stelle öffnen", status, notiz, z["refnr"],
        ])
        zeile = blatt.max_row
        link = blatt.cell(zeile, spalte["Link"])
        link.hyperlink = z["Link"]
        link.font = Font(color="0563C1", underline="single")
        fuellung = FARBEN.get(z["Empfehlung"])
        for i, (name, _) in enumerate(SPALTEN, start=1):
            zelle = blatt.cell(zeile, i)
            if fuellung:
                zelle.fill = fuellung
            zelle.alignment = Alignment(vertical="top", wrap_text=name in UMBRUCH or name == "Notiz")
        markiere_alter(blatt, zeile, spalte, z)

    for i, (_, breite) in enumerate(SPALTEN, start=1):
        blatt.column_dimensions[get_column_letter(i)].width = breite
    blatt.freeze_panes = "A2"
    blatt.auto_filter.ref = blatt.dimensions

    if zeilen:
        auswahl = DataValidation(type="list", formula1='"' + ",".join(STATUS_WERTE) + '"', allow_blank=False)
        buchstabe = get_column_letter(spalte["Status"])
        auswahl.add(f"{buchstabe}2:{buchstabe}{blatt.max_row}")
        blatt.add_data_validation(auswahl)


def main():
    sys.stdout.reconfigure(encoding="utf-8")

    # Gesperrt, wenn Excel die Datei offen hat: dann vor allem anderen abbrechen.
    if ZIEL_DATEI.exists():
        try:
            with open(ZIEL_DATEI, "r+b"):
                pass
        except PermissionError:
            sys.exit(f"Abbruch: {ZIEL_DATEI.name} ist gesperrt, vermutlich in Excel geöffnet. "
                     "Bitte schließen und noch einmal starten. Es wurde nichts verändert.")

    stellen = {z["refnr"]: z for z in lese_csv(STELLEN_DATEI)}
    bewertungen = lese_csv(BEWERTUNGEN_DATEI)
    eintraege = lese_eintraege()
    # Gesendete Bewerbungen (bewerbungen_log.csv) stehen in der Shortlist automatisch auf "beworben"
    for refnr in beworben_refnrs():
        status, notiz = eintraege.get(refnr, (None, None))
        if status in (None, "offen"):
            eintraege[refnr] = ("beworben", notiz)
    mail_stellen = lese_mail_stellen()

    zeilen = []
    ohne_stelle = 0
    for b in bewertungen:
        s = stellen.get(b["refnr"])
        if s is None:
            # Eigene Funde (manuell-...) stehen nicht in stellen.csv: Ort, km und Datum bleiben leer.
            if not b["refnr"].startswith("manuell-") and b["refnr"] not in mail_stellen:
                ohne_stelle += 1
            s = {}
        zeilen.append({
            "refnr": b["refnr"],
            "Punkte": zahl(b["punkte"], 0),
            "Empfehlung": b["empfehlung"].strip().lower(),
            "Titel": b["titel"] or s.get("titel", ""),  # Bewertung ohne Titel: nachgetragener aus stellen.csv
            "Firma": b["firma"],
            "Ort": s.get("ort", ""),
            "km": zahl(s.get("entfernung_km"), ""),
            "veröffentlicht": s.get("veroeffentlicht", ""),
            "Tage": tage_seit(s.get("veroeffentlicht", "")),
            "neu": "NEU" if tage_seit(s.get("erstmals_gesehen", "")) in range(NEU_TAGE) else "",
            "Vertrag": lese_vertrag(b["refnr"]),
            "Plus": aufzaehlung(b["plus1"], b["plus2"]),
            "Minus": aufzaehlung(b["minus1"], b["minus2"]),
            "Fazit": b["fazit"],
            "Link": b["link"],
            "Quelle": "manuell" if b["refnr"].startswith("manuell-") else "BA",
        })

    offline_raus, offline_beworben = quelle_und_offline(zeilen, mail_stellen, eintraege)
    doppelt = doppelte_zusammenfassen(zeilen, eintraege, mail_stellen)
    for z in zeilen:
        z["KI"] = ki_stufe(z)
    sortieren(zeilen)
    shortlist = [z for z in zeilen if z["Empfehlung"] in SHORTLIST_EMPFEHLUNGEN]
    aussortiert = [z for z in zeilen if z["Empfehlung"] not in SHORTLIST_EMPFEHLUNGEN]

    mappe = Workbook()
    erstes = mappe.active
    erstes.title = "Shortlist"
    schreibe_blatt(erstes, shortlist, eintraege)
    neueste = sorted(shortlist, key=lambda z: z["veröffentlicht"], reverse=True)
    schreibe_blatt(mappe.create_sheet("Neueste zuerst"), neueste, eintraege)
    nur_zur_ansicht(mappe["Neueste zuerst"])
    schreibe_blatt(mappe.create_sheet("Aussortiert"), aussortiert, eintraege)
    n_beworben, n_vorbereitet = schreibe_beworben(mappe.create_sheet("Beworben", 1), bewertungen)

    # Erst in eine Nebendatei schreiben, dann tauschen: bei einem Fehler bleibt die alte Datei heil.
    ZIEL_DATEI.parent.mkdir(exist_ok=True)
    mappe.save(TEMP_DATEI)
    # Sicherung der alten Datei (Status/Notiz), die letzten 10 bleiben in ausgabe/sicherung/
    if ZIEL_DATEI.exists():
        sicherung = ZIEL_DATEI.parent / "sicherung"
        sicherung.mkdir(exist_ok=True)
        shutil.copy2(ZIEL_DATEI, sicherung / f"shortlist_{datetime.datetime.now():%Y-%m-%d_%H%M%S}.xlsx")
        for alt in sorted(sicherung.glob("shortlist_*.xlsx"))[:-10]:
            alt.unlink()
    try:
        os.replace(TEMP_DATEI, ZIEL_DATEI)
    except PermissionError:
        TEMP_DATEI.unlink(missing_ok=True)
        sys.exit(f"Abbruch: {ZIEL_DATEI.name} ist gesperrt, vermutlich in Excel geöffnet. "
                 "Es wurde nichts überschrieben.")

    übernommen = sum(1 for z in zeilen if z["refnr"] in eintraege)
    print(f"{ZIEL_DATEI.relative_to(BASIS)} geschrieben: {len(shortlist)} Shortlist, "
          f"{len(aussortiert)} Aussortiert, Status/Notiz für {übernommen} Stellen übernommen.")
    print(f"Blatt Beworben: {n_beworben} abgeschickt, {n_vorbereitet} vorbereitet.")
    if doppelt:
        print(f"Mail-Stellen mit gleicher Stelle zusammengefasst (Plattformen vereint): {doppelt}")
    if offline_raus or offline_beworben:
        print(f"Offline (BA): {offline_raus} nach Aussortiert verschoben, {offline_beworben} bleiben, weil beworben.")
    if ohne_stelle:
        print(f"Hinweis: {ohne_stelle} Bewertungen ohne Eintrag in stellen.csv (Ort, km, Datum leer).")

    print("\nAnzahl je Empfehlung:")
    for name in sorted({z["Empfehlung"] for z in zeilen}):
        print(f"  {name}: {sum(1 for z in zeilen if z['Empfehlung'] == name)}")

    print("\nVerteilung der Punkte:")
    for p in range(1, 11):
        print(f"  {p:>2} Punkte: {sum(1 for z in zeilen if z['Punkte'] == p)}")

    print("\nDie zehn besten Stellen:")
    for z in zeilen[:10]:
        print(f"  {z['Punkte']:>2}  {z['Firma']}  ({z['Titel']})")


if __name__ == "__main__":
    main()
