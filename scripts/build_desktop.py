"""Build a standalone G5 Desktop executable for the running OS."""
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]


def main():
    args = [
        sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean",
        "--name", "G5Desktop", "--onefile",
        "--specpath", str(ROOT / "build" / "desktop"),
        "--workpath", str(ROOT / "build" / "desktop"),
        "--distpath", str(ROOT / "dist"),
        "--add-data", f"{ROOT / 'config.json'}:.",
        "--add-data", f"{ROOT / 'aircraft_profiles.json'}:.",
        str(ROOT / "pc_app.py"),
    ]
    if sys.platform == "win32":
        args.insert(3, "--windowed")
    subprocess.run(args, cwd=ROOT, check=True)


if __name__ == "__main__":
    main()
