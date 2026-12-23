import json
import subprocess

import windows_private


def test_launcher_reuses_private_directory(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    monkeypatch.setenv("FIELDLEDGER_DATA", str(tmp_path / "old-local"))
    running = {"BackendState": "Running", "Self": {"DNSName": "ledger.example.ts.net."}}
    monkeypatch.setattr(subprocess, "run", lambda *a, **kw: subprocess.CompletedProcess([], 0, json.dumps(running)))
    monkeypatch.setattr("builtins.input", lambda _: "NEW")
    commands = []

    def record(cmd, env):
        commands.append(cmd[1:])
        assert env["FIELDLEDGER_HOST"] == "ledger.example.ts.net"
        assert env["FIELDLEDGER_DATA"] == str(tmp_path / "FieldLedger" / "private-data")
        return 0

    monkeypatch.setattr(subprocess, "call", record)
    assert windows_private.launch() == 0
    assert commands == [["private_server.py", "--create-owner"], ["private_server.py"]]
