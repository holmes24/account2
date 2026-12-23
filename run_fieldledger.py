"""Runs FieldLedger and restarts it by itself when the program files (*.py in this folder) change.

Screens (static/) are read fresh on every browser refresh already; this covers the server side, so after an
update the person only refreshes the browser. Only the top-level .py files are watched: the data folder,
.venv and node_modules are never scanned.
"""
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
PORT = sys.argv[1] if len(sys.argv) > 1 else "8784"


def stamp():
    return {p.name: p.stat().st_mtime for p in HERE.glob("*.py")}


def start():
    return subprocess.Popen([sys.executable, "-m", "uvicorn", "server:app", "--host", "127.0.0.1", "--port", PORT, "--no-access-log"], cwd=HERE)


def main():
    seen, proc = stamp(), start()
    try:
        while True:
            time.sleep(2)
            now = stamp()
            if now != seen:
                time.sleep(1)  # let an update finish writing all its files
                seen = stamp()
                print("\n  FieldLedger was updated. Restarting it now; refresh the browser in a few seconds.\n", flush=True)
                proc.terminate()
                try:
                    proc.wait(15)
                except subprocess.TimeoutExpired:
                    proc.kill()
                proc = start()
            elif proc.poll() is not None:
                print("\n  FieldLedger stopped unexpectedly. Starting it again.\n", flush=True)
                time.sleep(3)
                proc = start()
    except KeyboardInterrupt:
        pass
    finally:
        proc.terminate()


if __name__ == "__main__":
    main()
