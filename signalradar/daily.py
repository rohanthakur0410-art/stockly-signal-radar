"""Scheduled mode: python -m signalradar.daily   (run from cron once a day). Prints only new evidence since the previous run."""
import json
from .pipeline import run_scan, load_run, list_runs, diff_runs

if __name__ == "__main__":
    prev = load_run()
    new = run_scan({"use_cache": False})
    delta = diff_runs(new, prev) if prev else [{"company": c["company"], "new_signals": c["signals"]} for c in new["companies"]]
    print(json.dumps({"run_id": new["run_id"], "companies_with_new_evidence": len(delta), "details": delta}, indent=1))
