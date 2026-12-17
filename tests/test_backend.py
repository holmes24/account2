"""Run each legacy suite under pytest with its own database and application imports."""
import os
import subprocess
import sys
from pathlib import Path

import coverage
import pytest

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def reports(tmp_path_factory):
    directory = ROOT / "outputs" / "quality"
    directory.mkdir(parents=True, exist_ok=True)
    data_file = str(tmp_path_factory.mktemp("coverage") / ".coverage")
    yield directory, data_file
    combined = coverage.Coverage(data_file=data_file)
    combined.combine(strict=True)
    combined.report()
    combined.xml_report(outfile=str(directory / "coverage.xml"))
    combined.html_report(directory=str(directory / "html"))


@pytest.mark.parametrize("suite", ["test_workflows", "test_extensions"])
def test_isolated_suite(suite, reports, tmp_path):
    directory, data_file = reports
    env = dict(os.environ, FIELDLEDGER_DATA=str(tmp_path), SCANIFY_TOKEN="",
               COVERAGE_FILE=data_file, PYTHONDONTWRITEBYTECODE="1")
    command = [sys.executable, "-B", "-m", "coverage", "run", "--parallel-mode",
               "-m", "pytest", "-q", suite + ".py", "--junitxml", str(directory / (suite + ".xml"))]
    result = subprocess.run(command, env=env, cwd=ROOT, check=False)
    assert result.returncode == 0, f"{suite} failed. See the individual pytest results above."
