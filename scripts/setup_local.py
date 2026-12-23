"""Prepare a new computer to run the project. Safe to run again.

Double-click setup.cmd, or run: python scripts/setup_local.py

It checks the installed programs, installs the project's packages and writes the
six private .env files. An .env file that already exists is never changed.
"""
from pathlib import Path
import re
import secrets
import shutil
import subprocess
import sys

from local_mongo import URL, find_mongod

ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
PROVIDERS = ("bus", "train", "flight", "hotel", "experience")
PYTHON_VERSIONS = ((3, 11), (3, 14))
NODE_VERSION = (20, 9)


def missing_programs():
    problems = []
    oldest, newest = PYTHON_VERSIONS
    if not oldest <= sys.version_info[:2] <= newest:
        problems.append(f"Python 3.{oldest[1]} to 3.{newest[1]} is needed. This is {sys.version.split()[0]}. "
                        "Get it from https://www.python.org/downloads/release/python-31411/")
    node = shutil.which("node")
    version = subprocess.run([node, "--version"], capture_output=True, text=True).stdout if node else ""
    match = re.match(r"v(\d+)\.(\d+)", version)
    if not match or tuple(map(int, match.groups())) < NODE_VERSION or not shutil.which("npm"):
        problems.append("Node.js 20.9 or newer is needed. Get the LTS version from https://nodejs.org/")
    if not find_mongod():
        problems.append("MongoDB Community Server is needed. "
                        "Get it from https://www.mongodb.com/try/download/community")
    return problems


def write_env(path, values):
    name = path.relative_to(ROOT)
    if path.exists():
        print(f"  kept     {name}")
        return
    path.write_text("".join(f"{key}={value}\n" for key, value in values.items()), encoding="utf-8")
    print(f"  created  {name}")


def write_env_files():
    write_env(BACKEND / ".env", {
        "MONGO_URL": URL,
        "DB_NAME": "beckn_travel",
        "GATEWAY_URL": "http://localhost:9000",
        "BAP_ID": "travel-discovery-bap",
        "BAP_URI": "http://localhost:8000",
        "JWT_SECRET": secrets.token_hex(32),
    })
    for provider in PROVIDERS:
        write_env(ROOT / "mock_providers" / f"mock_{provider}" / ".env", {
            "PROVIDER_MONGO_URL": URL,
            "PROVIDER_DB_NAME": f"beckn_provider_{provider}",
        })


def main():
    print("1 of 4  Checking Python, Node.js and MongoDB", flush=True)
    problems = missing_programs()
    if problems:
        print("\nInstall these first, then run setup again:")
        for problem in problems:
            print(f"  - {problem}")
        return 1

    print("2 of 4  Installing the Python packages", flush=True)
    venv = BACKEND / "venv"
    python = venv / ("Scripts/python.exe" if sys.platform == "win32" else "bin/python")
    # A venv copied from another computer has the right files but does not run.
    if not python.exists() or subprocess.run([python, "-c", ""], capture_output=True).returncode:
        subprocess.run([sys.executable, "-m", "venv", "--clear", venv], check=True)
    subprocess.run([python, "-m", "pip", "install", "--quiet", "--disable-pip-version-check",
                    "-r", BACKEND / "requirements.txt"], check=True)

    print("3 of 4  Installing the website packages (this can take a few minutes)", flush=True)
    subprocess.run([shutil.which("npm"), "ci", "--no-audit", "--no-fund"], cwd=ROOT / "frontend", check=True)

    print("4 of 4  Writing the private settings files", flush=True)
    write_env_files()
    print("\nSetup is finished. Double-click start-dev.cmd to run the app.")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (subprocess.CalledProcessError, OSError) as error:
        print(f"\nSetup stopped: {error}")
        sys.exit(1)
