"""Dateien so schreiben, dass bei einem Abbruch (Wächter, Absturz, Ausnahme) die alte Fassung heil bleibt:
erst vollständig in eine Nebendatei, dann tauschen.

    with ersetzen(LOG) as f:                       # CSV: UTF-8 mit BOM, wie Excel es braucht
        csv.writer(f, delimiter=";").writerows(zeilen)
    with ersetzen(ziel, "wb") as f:
        f.write(roh)
"""
import os
from contextlib import contextmanager


@contextmanager
def ersetzen(pfad, art="w", encoding="utf-8-sig"):
    neben = pfad.with_name(pfad.name + ".tmp")
    try:
        with open(neben, art, **({} if "b" in art else {"encoding": encoding, "newline": ""})) as f:
            yield f
        os.replace(neben, pfad)
    except BaseException:
        neben.unlink(missing_ok=True)
        raise
