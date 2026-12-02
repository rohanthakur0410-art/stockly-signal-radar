import os, yaml
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CONFIG_DIR = ROOT / "config"
DATA_DIR = Path(os.environ.get("SR_DATA_DIR", ROOT / "data"))
CACHE_DIR = DATA_DIR / "cache"
RUNS_DIR = DATA_DIR / "runs"
for d in (CACHE_DIR, RUNS_DIR):
    d.mkdir(parents=True, exist_ok=True)

STRENGTH_LABEL = {"very_high": "Very high", "high": "High", "medium_high": "Medium-high",
                  "conditional": "Conditional", "low": "Low"}

def load_settings():
    s = yaml.safe_load((CONFIG_DIR / "settings.yaml").read_text())
    contact = os.environ.get("SEC_CONTACT")
    if contact:
        s["sec_user_agent"] = f"SignalRadar research {contact}"
    return s

def load_signals():
    return yaml.safe_load((CONFIG_DIR / "signals.yaml").read_text())["signals"]

def load_companies():
    p = CONFIG_DIR / "companies.yaml"
    return yaml.safe_load(p.read_text())["companies"] if p.exists() else []
