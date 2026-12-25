"""Tests ohne Netz: Welche Stellen gelten als dieselbe, was geschieht mit dem zweiten Ort, Orts- und Wortfilter, Versanddatum,
Excel-Ausgabe. Alle Firmen sind erfunden. Aufruf: .venv/Scripts/python.exe test_dubletten.py"""
import contextlib
import csv
import datetime
import io
import sys
import tempfile
import time
from email.message import EmailMessage
from pathlib import Path
from unittest import mock

from openpyxl import Workbook, load_workbook

import firmen_check
import mail_parser
import shortlist
import vorfilter

sys.stdout.reconfigure(encoding="utf-8")
vorfilter._SPERRE = (None, {}, set())  # echtes Bewerbungslog nicht lesen
fehler, zahl = [], 0


def pruefe(name, tun, soll):
    global zahl
    zahl += 1
    try:
        ist = tun()
    except Exception as e:
        ist = f"{type(e).__name__}: {e}"
    if ist != soll:
        fehler.append(f"{name}: soll {soll!r}, ist {ist!r}")


def still(tun):
    aus = io.StringIO()
    aus.reconfigure = lambda **k: None
    with contextlib.redirect_stdout(aus):
        return tun()


def schreibe(pfad, spalten, zeilen):
    with open(pfad, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=spalten, delimiter=";", restval="")
        w.writeheader()
        w.writerows(zeilen)


def zeile(refnr, titel="Business Analyst (m/w/d)", firma="Nordlicht AG", ort="", quelle="BA", **mehr):
    return {"refnr": refnr, "Titel": titel, "Firma": firma, "Ort": ort, "Quelle": quelle, "Punkte": 5, "Empfehlung": "prüfen",
            "Fazit": "", "veröffentlicht": "", "Tage": "", "neu": "", **mehr}


def gleich(firma_a, firma_b, titel_a="Business Analyst (m/w/d)", titel_b="Business Analyst (w/m/x)", ort=""):
    return shortlist.gleiche_stelle(zeile("a", titel_a, firma_a, ort), zeile("b", titel_b, firma_b, ort))


for a, b, soll in (("Nordlicht AG", "Nordlicht Services GmbH", True), ("Nordlicht Solutions GmbH", "Südwind Solutions AG", False),
                   ("Nordlicht Software GmbH", "Südwind Software AG", False), ("Sparkasse Nordheim", "Sparkasse Südheim", False),
                   ("Stadt Nordheim", "Magistrat der Stadt Nordheim", True)):
    pruefe(f"gleiche Stelle: {a} / {b}", lambda: gleich(a, b), soll)
pruefe("nur der Ort im Firmennamen gleich", lambda: gleich("Bankhaus Nordheim", "Nordheim School", ort="Nordheim"), False)
pruefe("Klammer mit Fachbereich", lambda: gleich("Nordlicht AG", "Nordlicht AG", "Business Analyst (Finance)", "Business Analyst (Marketing)"), False)
for zusatz in ("(m/w/d)", "(mwd)", "(w/m/x)", "(all genders)", "(gn)", "(k.A.)", "(m|w|d)", "(d/m/w)", "(m/w/divers)", "(M/F/D)"):
    pruefe(f"Zusatz {zusatz}", lambda: gleich("Nordlicht AG", "Nordlicht AG", f"Business Analyst {zusatz}", "Business Analyst"), True)


def zusammen(zeilen, mail, offline=()):
    """Durch beide Schritte von shortlist.main; Ergebnis: {refnr: (Ort, Plattform)}."""
    with tempfile.TemporaryDirectory() as o:
        schreibe(Path(o) / "off.csv", ["refnr", "offline_seit"], [{"refnr": r, "offline_seit": s} for r, s in offline])
        with mock.patch.multiple(shortlist, OFFLINE_DATEI=Path(o) / "off.csv", LOG_DATEI=Path(o) / "log.csv"):
            shortlist.quelle_und_offline(zeilen, mail, {})
        shortlist.doppelte_zusammenfassen(zeilen, {}, mail)
    return {z["refnr"]: (z["Ort"], z["Quelle"]) for z in zeilen}


def mail(ort, quelle="StepStone", ba="", zuletzt="2026-12-10"):
    return {"ort": ort, "quelle": quelle, "ba_refnr": ba, "erstmals_gesehen": "2026-12-01", "zuletzt_gesehen": zuletzt}


pruefe("zwei Orte, zwei Portale", lambda: zusammen(
    [zeile("m1"), zeile("m2")], {"m1": mail("Südheim"), "m2": mail("Nordheim", "Jobware")}), {"m1": ("Südheim, Nordheim", "StepStone + Jobware")})
pruefe("zwei Orte, BA und Mail", lambda: zusammen([zeile("1-2-S", ort="Südheim")], {"m1": mail("Nordheim", ba="1-2-S")}),
       {"1-2-S": ("Südheim, Nordheim", "BA + StepStone")})
pruefe("gleicher Ort nur einmal", lambda: zusammen([zeile("1-2-S", ort="Südheim"), zeile("m1")], {"m1": mail("Südheim")}),
       {"1-2-S": ("Südheim", "BA + StepStone")})
pruefe("zwei BA-Stellen bleiben zwei", lambda: len(zusammen([zeile("1-2-S", ort="A"), zeile("1-3-S", ort="B")], {})), 2)
for zuletzt, soll in (("2026-12-20", 2), ("2026-12-10", 1)):
    pruefe(f"BA offline seit 15.12., Mail vom {zuletzt}", lambda: len(zusammen(
        [zeile("1-2-S"), zeile("m1")], {"m1": mail("", zuletzt=zuletzt)}, [("1-2-S", "2026-12-15")])), soll)


def abgleich(ba, firma, ort="", offline=()):
    with tempfile.TemporaryDirectory() as o:
        o = Path(o)
        schreibe(o / "ba.csv", ["refnr", "titel", "firma", "ort"],
                 [{"refnr": r, "titel": "Business Analyst (m/w/d)", "firma": f, "ort": x} for r, f, x in ba])
        schreibe(o / "off.csv", ["refnr", "offline_seit"], [{"refnr": r, "offline_seit": s} for r, s in offline])
        s = {"titel": "Business Analyst (w/m/d)", "firma": firma, "ort": ort, "zuletzt_gesehen": "2026-12-20"}
        with mock.patch.multiple(mail_parser, create=True, BA_DATEI=o / "ba.csv", OFFLINE_DATEI=o / "off.csv"):
            mail_parser.ba_abgleich({"x": s})
        return s["ba_refnr"]


for a, b, soll in (("Nordlicht AG", "Nordlicht Services GmbH", "1"), ("Nordlicht-Gruppe", "Nordlicht Gruppe", "1"),
                   ("Deutsche Nordlicht AG", "Deutsche Südwind GmbH", ""), ("Stadtwerke Nordheim", "Stadtwerke Südheim", ""), ("", "", "")):
    pruefe(f"BA-Abgleich {a!r} / {b!r}", lambda: abgleich([("1", a, "")], b), soll)
zwei = [("1", "Nordlicht AG", "Nordheim"), ("2", "Nordlicht AG", "Südheim")]
pruefe("BA-Abgleich: Stelle am selben Ort", lambda: [abgleich(zwei, "Nordlicht AG", x) for x in ("Nordheim", "Südheim", "")], ["1", "2", "2"])
pruefe("BA-Anzeige offline, Mail danach", lambda: abgleich(zwei[:1], "Nordlicht AG", offline=[("1", "2026-12-15")]), "")
pruefe("BA-Anzeige nach der Mail offline", lambda: abgleich(zwei[:1], "Nordlicht AG", offline=[("1", "2026-12-24")]), "1")


def jobware_mail(ort, tag):
    m = EmailMessage()
    m["From"], m["Subject"], m["Date"] = "jobagent@jobware.de", "Stellen", f"Tue, {tag} Dec 2026 10:00:00 +0100"
    link = f"https://jobmailer.jobware.de/{tag}"
    m.set_content(f'<p>x</p><a href="{link}">Business Analyst (m/w/d)</a><a href="{link}">über Nordlicht AG</a><p>{ort}</p>', subtype="html")
    return m.as_bytes()


def parser_lauf():
    with tempfile.TemporaryDirectory() as o:
        o = Path(o)
        for ort, tag in (("Hamburg", "01"), ("Mainz", "08")):
            (o / f"2026-12-{tag}_x.eml").write_bytes(jobware_mail(ort, tag))
        with mock.patch.multiple(mail_parser, create=True, MAIL_ORDNER=o, ZIEL_DATEI=o / "z.csv", BA_DATEI=o / "ba.csv",
                                 OFFLINE_DATEI=o / "off.csv", MINIJOB_DATEI=o / "mj.csv"):
            still(mail_parser.main)
        with open(o / "z.csv", encoding="utf-8-sig", newline="") as f:
            return [(z["ort"], z["vorfilter"]) for z in csv.DictReader(f, delimiter=";")]


pruefe("Alarm-Mails: fern zuerst, nah danach", parser_lauf, [("Hamburg, Mainz", "behalten")])
for ort, soll in (("Langen (Hessen)", ""), ("Erlangen", "Ort zu weit (Jobware)"), ("Langenhagen", "Ort zu weit (Jobware)"),
                  ("Frankfurt (Oder)", "Ort zu weit (Jobware)"), ("Frankfurt am Main", ""), ("60311 Frankfurt", ""), ("Gießen", ""),
                  ("Raum Frankfurt/Main", ""), ("Hamburg, Mainz", "")):
    pruefe(f"Jobware-Ort {ort}", lambda: mail_parser.vorfiltern({"titel": "Business Analyst", "ort": ort, "quelle": "Jobware"}), soll)
for titel, soll in (("Trainee Sparkasse", ""), ("Referent Krankenkasse", ""), ("Trainee Postbank", ""), ("Mitarbeiter Kasse", "fachfremd (Mail)"),
                    ("Mitarbeiter Post", "fachfremd (Mail)")):
    pruefe(f"Titel {titel}", lambda: mail_parser.vorfiltern({"titel": titel, "ort": "", "quelle": "Indeed"}), soll)


def dauer():
    start = time.perf_counter()
    mail_parser.normalisiert("Analyst (" + "m " * 13 + "Büro")
    return time.perf_counter() - start < 0.2


pruefe("lange offene Klammer hängt nicht", dauer, True)
pruefe("Zusätze fallen weg", lambda: [mail_parser.normalisiert(f"A {z}") for z in ("(m/w/d)", "( m | w )", "(all genders)", "(gn)", "()")], ["a"] * 5)

# Firmen-Sperre
je = {"": [{}], "sparkasse nordheim": [{}]}
pruefe("Log-Zeile ohne Firma sperrt nicht alles", lambda: firmen_check.ist_frei("", je), True)
pruefe("Sparkassen sind eigene Firmen", lambda: [firmen_check.ist_frei(f"Sparkasse {x}", je) for x in ("Nordheim", "Südheim")], [False, True])

# Versanddatum
for datum, status, soll in (("2026-12-01", "gesendet 02.12.", "2026-12-02"), ("2026-12-30", "gesendet 02.01.", "2027-01-02"),
                            ("2027-01-02", "gesendet 30.12.", "2026-12-30"), ("2026-12-01", "gesendet 13:14", "2026-12-01"),
                            ("2026-12-01", "verworfen: offline, nicht gesendet", ""), ("2026-12-01", "Nicht gesendet", ""),
                            ("2026-12-01", "gesendet 31.02.", "2026-12-01"), ("2024-02-28", "gesendet 29.02.", "2024-02-29"), ("", "", "")):
    pruefe(f"Versand {datum} {status!r}", lambda: shortlist.gesendet_am({"datum": datum, "status": status}), soll)


# Excel-Datei mit fremdem Text
def excel():
    mappe, puffer = Workbook(), io.BytesIO()
    z = {**zeile("1", '=HYPERLINK("x")', "Öko\x0bNord"), "km": 1, "Vertrag": "", "Plus": "", "Minus": "", "Link": "https://x.de"}
    shortlist.schreibe_blatt(mappe.active, [z], {"1": ("Einladung", "ü")})
    mappe.save(puffer)
    werte = dict(zip(*([c for c in r] for r in load_workbook(puffer).active.iter_rows())))
    werte = {k.value: v for k, v in werte.items()}
    return werte["Titel"].data_type, werte["Firma"].value, werte["Status"].value


pruefe("Excel: Formel, Steuerzeichen, eigener Status", excel, ("s", "Öko Nord", "Einladung"))


def ki_aus_datei():
    with tempfile.TemporaryDirectory() as o:
        (Path(o) / "1_2_S.md").write_text("KI und LLM", encoding="utf-8")
        with mock.patch.object(shortlist, "DETAILS_ORDNER", Path(o)):
            return shortlist.ki_stufe({"refnr": "1/2.S", "Titel": "x"})


pruefe("KI-Bezug auch bei Referenznummer mit Schrägstrich", ki_aus_datei, 2)


def ganzer_lauf():
    """shortlist.main mit zu kurzen CSV-Zeilen, Semikolon und Umlaut im Titel."""
    with tempfile.TemporaryDirectory() as o:
        o = Path(o)
        (o / "s.csv").write_text("refnr;titel;firma;ort;entfernung_km;veroeffentlicht;erstmals_gesehen\r\n1-2-S;X\r\n1-3-S;Y;Z;O;5;2026-12-01;2026-12-01\r\n", "utf-8-sig")
        kopf = ["refnr", "titel", "firma", "punkte", "empfehlung", "plus1", "plus2", "minus1", "minus2", "fazit", "link"]
        schreibe(o / "b.csv", kopf, [{"refnr": "1-2-S", "titel": "Prüfer; „Süd“", "punkte": "7", "empfehlung": "bewerben"}])
        with open(o / "b.csv", "a", encoding="utf-8", newline="") as f:
            f.write("1-3-S;Zu kurz\r\n")
        namen = dict(STELLEN_DATEI="s.csv", BEWERTUNGEN_DATEI="b.csv", DETAILS_ORDNER="d", ZIEL_DATEI="z.xlsx", TEMP_DATEI="t.xlsx",
                     MAIL_DATEI="m.csv", OFFLINE_DATEI="off.csv", LOG_DATEI="l.csv", RUECKMELDUNG_DATEI="r.csv")
        with mock.patch.multiple(shortlist, BASIS=o, **{k: o / v for k, v in namen.items()}):
            still(shortlist.main)
        mappe = load_workbook(o / "z.xlsx")
        werte = [mappe[b].cell(2, 6).value for b in ("Shortlist", "Aussortiert")]
        mappe.close()
        return werte


pruefe("ganzer Lauf mit zu kurzen Zeilen", ganzer_lauf, ["Prüfer; „Süd“", "Zu kurz"])
pruefe("Tage seit heute", lambda: [shortlist.tage_seit(x) for x in (datetime.date.today().isoformat() + "T10:00", "", None, "kaputt")], [0, "", "", ""])

print("FEHLER:\n  " + "\n  ".join(fehler) if fehler else f"{zahl}/{zahl} bestanden")
sys.exit(1 if fehler else 0)
