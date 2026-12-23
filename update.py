import hashlib, json, os, shutil, socket, subprocess, sys, tempfile, threading, time, urllib.request, webbrowser, zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
TARGET = Path(r"C:\Users\kurak\Downloads\b\account-main\account-main")
URL = "http://127.0.0.1:8784"

def check_port():
    with socket.socket() as s:
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            s.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        s.bind(("127.0.0.1",8784))

def install(root):
    if not all((root/n).is_file() for n in ['server.py','database.py','requirements.txt']):
        raise RuntimeError("Expected FieldLedger files missing at "+str(root))
    data = root/'data'
    if os.getenv('FIELDLEDGER_DATA') and Path(os.environ['FIELDLEDGER_DATA']).resolve()!=data.resolve():
        raise RuntimeError("A custom FIELDLEDGER_DATA is set. Check the workspace before upgrading.")
    if data.is_symlink() or data.is_junction():
        raise RuntimeError("Data is linked elsewhere. Check the workspace before upgrading.")
    check_port()
    changes, conflicts = {}, []
    with zipfile.ZipFile(HERE/'release.zip') as z:
        for name,old in json.loads((HERE/'base.json').read_text()).items():
            path = root/name
            if not path.resolve().is_relative_to(root.resolve()) or path.is_symlink():
                raise RuntimeError("Linked path: "+name)
            new = z.read(name)
            if path.exists():
                original=path.read_bytes()
                if original==new: continue
                if hashlib.sha256(original.replace(b'\r\n',b'\n')).hexdigest()!=old:
                    conflicts.append(name)
            changes[name]=new
    if conflicts:
        print("Local changes detected. A backup will preserve them, but the updated files will replace these versions:")
        print(*conflicts,sep='\n')
        if input("Type UPDATE to replace these files, or press Enter to stop: ")!='UPDATE':
            raise RuntimeError("Stopped without replacing files.")
    if not (data/'accounts.sqlite3').exists():
        print("No local ledger in",data,". This opens an empty workspace. No sample snapshot will be imported.")
        if input("Type NEW for an empty workspace, or press Enter to stop: ")!='NEW':
            raise RuntimeError("Stopped without creating a workspace.")
    backup=Path(tempfile.mkdtemp(prefix='FieldLedger-backup-',dir=root.parent))
    print("Backup:",backup,flush=True)
    if data.exists(): shutil.copytree(data,backup/'data')
    for name in changes:
        if (root/name).exists():
            (backup/name).parent.mkdir(parents=True,exist_ok=True)
            shutil.copy2(root/name,backup/name)
    (backup/'changed-files.json').write_text(json.dumps(list(changes),indent=2))
    check_port()
    written=[]
    try:
        for name,content in changes.items():
            path=root/name
            path.parent.mkdir(parents=True,exist_ok=True)
            with tempfile.NamedTemporaryFile(dir=path.parent,delete=False) as f:
                f.write(content)
            os.replace(f.name,path)
            written.append(name)
    except Exception:
        for name in reversed(written):
            if (backup/name).exists(): shutil.copy2(backup/name,root/name)
            else: (root/name).unlink()
        raise
    print("Updated",len(written),"files.",flush=True)
    return backup

def open_when_ready():
    for _ in range(90):
        try:
            with urllib.request.urlopen(URL+'/api/session',timeout=2) as r:
                if 'setup' in json.load(r):
                    print("Ready:",URL,flush=True)
                    webbrowser.open(URL)
                    return
        except (OSError,ValueError): pass
        time.sleep(1)

def main():
    print("Stop all FieldLedger and supervisor link windows first. Target:",TARGET)
    input("Press Enter when stopped. ")
    if not (TARGET/'server.py').exists(): raise RuntimeError("Project not found at "+str(TARGET))
    check_port()
    venv=TARGET/'.venv'
    exe=venv/'Scripts/python.exe'
    if not exe.exists(): subprocess.check_call([sys.executable,'-m','venv',str(venv)])
    subprocess.check_call([str(exe),'-m','pip','install','-r',str(HERE/'requirements.txt')])
    install(TARGET)
    os.environ['FIELDLEDGER_DATA']=str(TARGET/'data')
    for k in ['FIELDLEDGER_HTTPS','FIELDLEDGER_HOST']: os.environ.pop(k,None)
    print("Keep this window open. Press Ctrl+C to stop.",flush=True)
    threading.Thread(target=open_when_ready,daemon=True).start()
    subprocess.check_call([str(exe),'run_fieldledger.py','8784'],cwd=TARGET)

if __name__=='__main__': main()
