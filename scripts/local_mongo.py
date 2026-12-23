"""Run the project's own MongoDB on this computer, without an account or password.

    python scripts/local_mongo.py          start it and keep it running
    python scripts/local_mongo.py --wait   wait until it is ready to use

Providers book seats inside transactions, which MongoDB only allows on a replica
set, so this starts a replica set with one member. It uses its own port and data
folder and leaves any MongoDB that is already installed as a service alone.
"""
import argparse
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time

HOST = "127.0.0.1"
PORT = 27018
REPLICA_SET = "rs0"
URL = f"mongodb://{HOST}:{PORT}/?replicaSet={REPLICA_SET}"


def data_folder():
    # Outside the project, because OneDrive and similar tools lock database files.
    base = os.environ.get("LOCALAPPDATA") or Path.home() / ".local" / "share"
    return Path(base) / "beckn-travel-discovery" / "mongodb"


def find_mongod():
    """The newest installed mongod. The Windows installer does not add it to PATH."""
    installed = Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "MongoDB" / "Server"

    def version(path):
        return [int(part) if part.isdigit() else 0 for part in path.parents[1].name.split(".")]

    found = sorted(installed.glob("*/bin/mongod.exe"), key=version)
    return str(found[-1]) if found else shutil.which("mongod")


def wait_until_ready(seconds, still_running=lambda: True):
    from pymongo import MongoClient
    from pymongo.errors import OperationFailure, PyMongoError

    deadline = time.monotonic() + seconds
    with MongoClient(HOST, PORT, directConnection=True, serverSelectionTimeoutMS=1000) as client:
        while time.monotonic() < deadline and still_running():
            try:
                if client.admin.command("hello").get("isWritablePrimary"):
                    return True
                client.admin.command("replSetInitiate", {
                    "_id": REPLICA_SET, "members": [{"_id": 0, "host": f"{HOST}:{PORT}"}],
                })
            except OperationFailure:
                pass  # Already initiated, and still becoming primary.
            except PyMongoError:
                pass  # Not accepting connections yet.
            time.sleep(0.5)
    return False


def run():
    mongod = find_mongod()
    if not mongod:
        print("MongoDB was not found. Install MongoDB Community Server, then try again.")
        return 1
    folder = data_folder()
    folder.mkdir(parents=True, exist_ok=True)
    log = folder.parent / "mongodb.log"
    process = subprocess.Popen([
        mongod, "--port", str(PORT), "--bind_ip", HOST, "--replSet", REPLICA_SET,
        "--dbpath", str(folder), "--logpath", str(log), "--logappend",
    ])
    try:
        if wait_until_ready(60, lambda: process.poll() is None):
            print(f"MongoDB is ready on {HOST}:{PORT}. Keep this window open while you use the app.", flush=True)
        else:
            print(f"MongoDB did not start. The reason is at the end of {log}", flush=True)
            if process.poll() is None:
                process.terminate()
        return process.wait()
    except KeyboardInterrupt:
        process.terminate()
        return process.wait()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--wait", action="store_true")
    if parser.parse_args().wait:
        sys.exit(0 if wait_until_ready(60) else 1)
    sys.exit(run())
