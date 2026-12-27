"""Run from VS Code's terminal in the Twiggy project root."""
import asyncio
import getpass
from pathlib import Path
import re
from dotenv import dotenv_values

root = Path(__file__).resolve().parent
env = root / ".env"
if not env.exists() or not (root / "run.py").exists():
    raise SystemExit("Extract this update into the project folder containing run.py and .env first.")
key = getpass.getpass("Paste Groq key (hidden), then press Enter: ").strip()
if not re.fullmatch(r"gsk_[A-Za-z0-9_-]+", key):
    raise SystemExit("Expected a Groq key starting with gsk_. No settings changed.")
model = "qwen/qwen3.8-27b"
text = env.read_text(encoding="utf-8-sig")
lines = [line for line in text.splitlines() if not re.match(
    r"^\s*(?:export\s+)?(?:OPENAI|GROQ)_(?:API_KEY|MODEL|FALLBACK)\s*=",line)]
lines += ["GROQ_API_KEY="+key, "GROQ_MODEL="+model, "GROQ_FALLBACK=true"]
temp = env.with_name(".env.groq.tmp")
with temp.open("x", encoding="utf8") as f:
    f.write("\n".join(lines)+"\n")
if dotenv_values(temp).get("GROQ_API_KEY") != key:
    temp.unlink()
    raise SystemExit("Check .env syntax. No settings changed.")
temp.replace(env)
for name in ["genie_agent/openai_backup.py","tests/test_openai_backup.py","docs/OPENAI_BACKUP.md"]:
    path = root / name
    if path.exists():
        path.unlink()
print("Groq enabled. Old backup files and OpenAI settings removed. Restart the server.")
