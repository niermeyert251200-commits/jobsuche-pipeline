"""Dateien so schreiben, dass bei einem Abbruch (Wächter, Absturz, Ausnahme) die alte Fassung heil bleibt:
erst vollständig in eine Nebendatei, dann tauschen.

    with ersetzen(LOG) as f:                       # CSV: UTF-8 mit BOM, wie Excel es braucht
        csv.writer(f, delimiter=";").writerows(zeilen)
    with ersetzen(ziel, "wb") as f:
        f.write(roh)
"""
import os
import shutil
import time
from contextlib import contextmanager

VERSUCHE = 5  # so oft tauschen, falls Virenscanner oder ein lesendes Skript die Datei kurz festhält (zusammen 1 s)


def tauschen(neben, pfad):
    for versuch in range(1, VERSUCHE + 1):
        try:
            return os.replace(neben, pfad)
        except PermissionError:
            if versuch == VERSUCHE:
                raise PermissionError(f"{pfad.name} ist gesperrt (in Excel geöffnet?). Nichts überschrieben.") from None
            time.sleep(0.1 * versuch)


@contextmanager
def ersetzen(pfad, art="w", encoding="utf-8-sig"):
    neben = pfad.with_name(f"{pfad.name}.{os.getpid()}.tmp")  # je Lauf eine eigene: zwei Läufe schrieben sonst ineinander
    try:
        with open(neben, art, **({} if "b" in art else {"encoding": encoding, "newline": ""})) as f:
            yield f
        if os.name != "nt" and pfad.exists():
            shutil.copymode(pfad, neben)  # Rechte der alten Datei behalten
        tauschen(neben, pfad)
    except BaseException:
        neben.unlink(missing_ok=True)
        raise


def zeile_abschliessen(pfad):
    """Vor dem Anhängen aufrufen: Fehlt am Dateiende der Zeilenumbruch, klebt die neue Zeile sonst an der letzten."""
    if not pfad.exists():
        return
    with open(pfad, "rb+") as f:
        if f.seek(0, os.SEEK_END) > 3:  # 3 Bytes: nur das BOM
            f.seek(-1, os.SEEK_END)
            if f.read(1) not in (b"\n", b"\r"):
                f.write(b"\r\n")
