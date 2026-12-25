"""Startet alle test_*.py dieses Ordners nacheinander (ohne Netz, je Datei höchstens 120 s). Fehlercode 1, wenn eine durchfällt
oder nichts prüft.
Aufruf: .venv/Scripts/python.exe alle_tests.py
Vor jedem Commit von selbst: einmal im Projektordner `git config core.hooksPath .githooks` ausführen."""
import re
import subprocess
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")
ORDNER = Path(__file__).resolve().parent
dateien, rot = sorted(ORDNER.glob("test_*.py")), []
for datei in dateien:
    try:
        lauf = subprocess.run([sys.executable, "-X", "utf8", datei.name], cwd=ORDNER, capture_output=True, text=True, encoding="utf-8",
                              errors="replace", timeout=120, stdin=subprocess.DEVNULL)
        ausgabe = (lauf.stdout + lauf.stderr).strip()
        # Eine Datei, die nichts geprüft hat, ist rot
        gut = lauf.returncode == 0 and ausgabe and not re.search(r"\b0/0\b|\bRan 0 tests|NO TESTS RAN", ausgabe)
    except subprocess.TimeoutExpired:
        gut, ausgabe = False, "nach 120 s abgebrochen"
    print(f"{'ok  ' if gut else 'ROT '} {datei.name}")
    if not gut:
        rot.append(datei.name)
        print("     " + "\n     ".join(ausgabe.splitlines()[-15:]))
print(f"{len(dateien) - len(rot)} von {len(dateien)} Testdateien bestanden")
sys.exit(1 if rot or not dateien else 0)
