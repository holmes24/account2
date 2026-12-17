"""Scan a source-only copy with the local FieldLedger SonarQube container."""
import os
import shutil
import subprocess
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main():
    if not os.environ.get("SONAR_TOKEN"):
        raise SystemExit("Set SONAR_TOKEN to a local FieldLedger analysis token.")
    with tempfile.TemporaryDirectory(prefix="fieldledger-source-") as folder:
        dest = Path(folder)
        # Keep receipts, credentials, dependencies, snapshots and the generated bundle out.
        for pattern in ("*.py", "tests/*.py", "ui/**/*.tsx", "ui/**/*.ts",
                        "browser-tests/*.cjs", "static/*.css", "static/index.html",
                        "sonar-project.properties", "outputs/quality/coverage.xml",
                        "outputs/quality/browser/lcov.info"):
            for source in ROOT.glob(pattern):
                if source.is_symlink() or not source.is_file():
                    continue
                target = dest / source.relative_to(ROOT)
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(source, target)
        if not (dest / "outputs/quality/coverage.xml").is_file():
            raise SystemExit("Run python -m pytest -s before the local scan.")
        if not (dest / "outputs/quality/browser/lcov.info").is_file():
            raise SystemExit("Run the browser coverage tests before the local scan.")
        subprocess.run([
            "docker", "run", "--rm", "--network", "container:fieldledger-quality",
            "-e", "SONAR_HOST_URL=http://127.0.0.1:9000", "-e", "SONAR_TOKEN",
            "-v", f"{dest}:/usr/src:ro",
            "sonarsource/sonar-scanner-cli@sha256:8bb84373f00346f9a579adb7ccb2999f8cd050ab7167fa9ae08a16069de03c84",
            "-Dsonar.working.directory=/tmp/analysis", "-Dsonar.scm.disabled=true",
            "-Dsonar.qualitygate.wait=true",
        ], check=True)


if __name__ == "__main__":
    main()
