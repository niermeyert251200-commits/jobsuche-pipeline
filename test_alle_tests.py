"""Test für alle_tests.py: Eine Kopie läuft in einem leeren Ordner mit guten und schlechten Testdateien.
Aufruf: .venv/Scripts/python.exe test_alle_tests.py"""
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")
fehler, zahl = [], 0
FAELLE = [  # (Name, Inhalt der Testdatei oder None, soll Fehlercode)
    ("grün", "print('10/10 bestanden ü')", 0), ("rot", "print('1/2 bestanden'); raise SystemExit(1)", 1), ("Ausnahme", "1/0", 1),
    ("nichts geprüft", "print('0/0 bestanden')", 1), ("stumm", "pass", 1), ("keine Testdatei", None, 1),
    ("fragt nach Eingabe", "input()", 1),
]
for name, inhalt, soll in FAELLE:
    with tempfile.TemporaryDirectory() as o:
        shutil.copy(Path(__file__).with_name("alle_tests.py"), o)
        if inhalt:
            (Path(o) / "test_a.py").write_text("print('1/1')", encoding="utf-8")
            (Path(o) / "test_b.py").write_text(inhalt, encoding="utf-8")
        ist = subprocess.run([sys.executable, "alle_tests.py"], cwd=o, capture_output=True, timeout=60).returncode
    zahl += 1
    if ist != soll:
        fehler.append(f"{name}: soll {soll}, ist {ist}")
print("FEHLER:\n  " + "\n  ".join(fehler) if fehler else f"{zahl}/{zahl} bestanden")
sys.exit(1 if fehler else 0)
