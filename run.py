"""Local launcher. Does not use or modify an existing parent installation."""
import argparse
import hashlib
import os
from pathlib import Path
import secrets
import shutil
import subprocess
import sys
import venv

ROOT = Path(__file__).resolve().parent
os.chdir(ROOT)
py = ROOT / ".venv" / ("Scripts/python.exe" if os.name=="nt" else "bin/python")

def run(*args, cwd=ROOT):
    subprocess.run(args, cwd=cwd, check=True)

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--setup",action="store_true",help="Install and seed only")
    parser.add_argument("--build",action="store_true",help="Rebuild React")
    parser.add_argument("--test",action="store_true",help="Run isolated test suite")
    args = parser.parse_args()
    if not Path(".env").exists():
        config = Path(".env.example").read_text(encoding="utf8")
        Path(".env").write_text(config.replace("JWT_SECRET=","JWT_SECRET="+secrets.token_urlsafe(48)),encoding="utf8")
        print("Created private .env. Add GEMINI_API_KEY locally for AI chat. Manual orders work without a key.")
    if not py.exists():
        venv.create(ROOT/".venv",with_pip=True)
    stamp = ROOT/".venv"/"requirements.sha256"
    digest = hashlib.sha256(Path("requirements.txt").read_bytes()).hexdigest()
    if not stamp.exists() or stamp.read_text()!=digest:
        run(py,"-m","pip","install","-r","requirements.txt")
        stamp.write_text(digest)
    if args.test:
        run(py,"-m","pytest","-q")
        return
    if args.build or not Path("frontend/dist/index.html").is_file():
        npm = shutil.which("npm.cmd" if os.name=="nt" else "npm")
        if not npm:
            raise SystemExit("Install Node.js 24 to rebuild the frontend.")
        run(npm,"ci",cwd=ROOT/"frontend")
        run(npm,"run","build",cwd=ROOT/"frontend")
    run(py,"scripts/seed_database.py")
    if not args.setup:
        print("Open http://127.0.0.1:8000 after startup. Press Ctrl+C to stop.",flush=True)
        run(py,"-m","uvicorn","backend.app.main:app","--host","127.0.0.1","--port","8000")

if __name__=="__main__":
    try:
        main()
    except KeyboardInterrupt:
        pass
