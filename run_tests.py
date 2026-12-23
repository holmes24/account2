"""Run every FieldLedger test suite, each in its own process and temporary database.

Usage (Windows):  .\.venv\Scripts\python.exe -B run_tests.py
"""
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
failed = []
for suite in ("test_workflows.py", "test_extensions.py", "test_fooding.py"):
    print(f"\n=== {suite} ===", flush=True)
    if subprocess.call([sys.executable, "-B", str(HERE / suite)], cwd=HERE):
        failed.append(suite)
print("\nAll suites passed." if not failed else f"\nFailed: {', '.join(failed)}")
sys.exit(1 if failed else 0)
