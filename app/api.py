"""FastAPI backend. Run:  uvicorn app.api:app --port 8000   (docs at /docs)"""
import threading, json
from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel
from typing import Optional, List
from signalradar.pipeline import run_scan, load_run, list_runs, to_csv, guess_registry_entry, diff_runs
from signalradar.config import load_signals
from signalradar.evaluate import evaluate

app = FastAPI(title="Signal Radar", version="1.0")
JOBS = {}

class ScanRequest(BaseModel):
    sources: List[str] = ["greenhouse", "lever", "ashby", "sec_edgar"]
    query: Optional[str] = None
    states: Optional[List[str]] = None
    companies: Optional[List[str]] = None
    max_sec_docs: int = 40
    use_cache: bool = True

def _run(job_id, req):
    try:
        r = run_scan(req.dict(), progress=lambda m: JOBS[job_id]["progress"].append(m))
        JOBS[job_id].update(status="done", run_id=r["run_id"])
    except Exception as e:
        JOBS[job_id].update(status="error", error=str(e))

@app.post("/scans")
def start_scan(req: ScanRequest):
    """Start a scan from a query, a region, or a list of companies. Returns a job id to poll."""
    job_id = f"job{len(JOBS) + 1}"
    JOBS[job_id] = {"status": "running", "progress": []}
    threading.Thread(target=_run, args=(job_id, req), daemon=True).start()
    return {"job_id": job_id}

@app.get("/scans/{job_id}")
def scan_status(job_id: str):
    if job_id not in JOBS: raise HTTPException(404, "unknown job")
    return JOBS[job_id]

@app.get("/runs")
def runs(): return list_runs()

def _get(run_id):
    r = load_run(run_id)
    if not r: raise HTTPException(404, "no run found")
    return r

@app.get("/companies")
def companies(run_id: Optional[str] = None, tier: Optional[str] = None, signal: Optional[str] = None, source: Optional[str] = None):
    """Ranked list. Filter by tier (Hot|Warm|Watch), signal id, or source type (job_posting|sec_filing)."""
    out = _get(run_id)["companies"]
    if tier: out = [c for c in out if c["tier"].lower() == tier.lower()]
    if signal: out = [c for c in out if any(s["signal_id"] == signal for s in c["signals"])]
    if source: out = [c for c in out if source in c["source_types"]]
    return [{k: v for k, v in c.items() if k not in ("signals", "score_breakdown")} for c in out]

@app.get("/companies/{rank}")
def company(rank: int, run_id: Optional[str] = None):
    """Drill-down: every signal with quote, source URL, confidence, plus score explanation and sales hand-off."""
    for c in _get(run_id)["companies"]:
        if c["rank"] == rank: return c
    raise HTTPException(404, "no such company rank")

@app.get("/lookup")
def lookup(domain: str):
    """Single-company lookup by domain."""
    r = run_scan({"companies": [domain], "sources": ["greenhouse", "lever", "ashby", "sec_edgar"], "max_sec_docs": 6})
    return {"run_id": r["run_id"], "companies": r["companies"], "dropped": r["dropped"]}

@app.get("/runs/{run_id}/log")
def run_log(run_id: str): return _get(run_id)["log"]

@app.get("/export")
def export(run_id: Optional[str] = None, format: str = "csv", kind: str = "companies"):
    r = _get(run_id)
    if format == "json": return r["companies"]
    return PlainTextResponse(to_csv(r, kind), media_type="text/csv")

@app.get("/signals")
def signals(): return load_signals()

@app.get("/evaluation")
def evaluation(split: str = "gold"): 
    r = evaluate(split)
    return {k: v for k, v in r.items() if k != "per_doc"}

@app.get("/runs/{run_id}/new-since/{prev_run_id}")
def new_since(run_id: str, prev_run_id: str):
    """Scheduled-refresh view: only evidence that was not in the previous run."""
    return diff_runs(_get(run_id), _get(prev_run_id))
