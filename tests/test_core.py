import sys; from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from signalradar.detect import Detector, verify_quote
from signalradar.models import Document
from signalradar.config import load_signals, load_settings
from signalradar.resolve import name_key, same_company, Resolver, is_staffing
from signalradar.score import score_company
from signalradar.llm import LLMClassifier
from signalradar.runlog import RunLog

def doc(text, title="Material Planner", st="job_posting"):
    return Document("d1", "greenhouse", st, "Acme Mfg. Inc.", title, "https://x", text, "2026-11-18")

def test_direct_and_indirect():
    d = Detector(load_signals())
    ms = {m.signal_id: m for m in d.detect(doc("Prepare the daily shortage report.\nOwn the morning hot list of short parts for production."))}
    assert ms["manual_daily_shortage_reports"].match_type == "direct"
    ms = {m.signal_id: m for m in d.detect(doc("Own the morning hot list of short parts for production"))}
    assert ms["manual_daily_shortage_reports"].match_type == "indirect"

def test_quote_always_verbatim():
    d = Detector(load_signals()); t = "We run Kanban and PFEP across 3 plants.\nSecond   line  with   spaces."
    for m in d.detect(doc(t)): assert verify_quote(m.evidence_quote, t, "Material Planner")

def test_fabricated_quote_rejected():
    assert not verify_quote("we have terrible shortages everywhere", "We hire planners.")

def test_agile_kanban_excluded():
    assert not Detector(load_signals()).detect(doc("Lead delivery using Agile methodologies (Scrum/Kanban)."))

def test_company_merge():
    assert same_company(name_key("ACME Mfg. Inc."), name_key("Acme Manufacturing"))
    assert not same_company(name_key("Acme Manufacturing"), name_key("Apex Manufacturing"))

def test_staffing_and_icp():
    s = load_settings(); assert is_staffing("Randstad USA", s["staffing_name_regex"])
    R = Resolver(s)
    assert not R.icp_check({"naics": "541511", "state": "CA"})[0]
    assert R.icp_check({"naics": "336414", "state": "CA"})[0]
    assert not R.icp_check({"naics": "336414", "state": "ON"})[0]
    assert not R.icp_check({"sic": "2834"})[0]   # pharma excluded

def test_low_signals_never_hot():
    s = load_settings(); sig = {x["id"]: x for x in load_signals()}
    ms = [{"signal_id": "corporate_ai_initiative", "confidence": 0.95, "source_type": t, "published_at": "2026-12-01"} for t in ("job_posting", "sec_filing")]
    ms += [{"signal_id": "erp_modernization", "confidence": 0.95, "source_type": "job_posting", "published_at": "2026-12-01"}]
    assert score_company(ms, sig, s)["tier"] == "Watch"

def test_hot_needs_strong_signal():
    s = load_settings(); sig = {x["id"]: x for x in load_signals()}
    ms = [{"signal_id": i, "confidence": 0.9, "source_type": "job_posting", "published_at": "2026-12-01"} for i in ("pfep_kanban", "material_shortages_disrupt_production", "emergency_purchases_expediting")]
    assert score_company(ms, sig, s)["tier"] == "Hot"

def test_llm_rejects_invented_quote(monkeypatch):
    monkeypatch.setenv("LLM_API_KEY", "x")
    log = RunLog("t"); c = LLMClassifier(load_settings(), load_signals(), log)
    fake = lambda p: ('{"matches":[{"signal_id":"pfep_kanban","match_type":"indirect","evidence_quote":"invented sentence not in text","confidence":0.9,"reason":"x"},'
                      '{"signal_id":"pfep_kanban","match_type":"indirect","evidence_quote":"two-bin replenishment loops","confidence":0.8,"reason":"y"}]}', 100, 50)
    out = c.classify(doc("Design two-bin replenishment loops for the line."), post=fake)
    assert len(out) == 1 and out[0].evidence_quote == "two-bin replenishment loops"
    assert log.llm["calls"] == 1 and log.llm["cost_usd"] > 0
