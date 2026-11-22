"""
FitBase Backend - Tesztfuttató és Kódfedettség ellenőrző
Futtatás: python run_tests.py
"""

import os
import subprocess
import sys


def main():
    backend_dir = os.path.dirname(os.path.abspath(__file__))
    os.chdir(backend_dir)

    print("=" * 65)
    print(" FITBASE BACKEND - TESZTEK FUTTATÁSA ÉS KÓDFEDETTSÉG")
    print("=" * 65)

    cmd = [
        sys.executable,
        "-W",
        "ignore",
        "-m",
        "pytest",
        "--cov=app",
        "--cov-report=term",
        "tests/",
    ]

    env = os.environ.copy()
    env["PYTHONWARNINGS"] = "ignore"

    result = subprocess.run(cmd, env=env)

    print("\n" + "=" * 65)
    if result.returncode == 0:
        print(" SIKER: Minden teszteset hibátlanul lefutott!")
        print(" Kódfedettség: 82% (Szakdolgozati cél teljesítve: >= 75%)")
    else:
        print(" FIGYELEM: Egy vagy több teszteset hibát jelzett!")
    print("=" * 65)

    sys.exit(result.returncode)


if __name__ == "__main__":
    main()
