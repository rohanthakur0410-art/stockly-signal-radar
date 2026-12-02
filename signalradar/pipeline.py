"""Pipeline: source -> extract -> resolve -> score -> output."""
import csv, io, json, re, time, uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime
from .config import RUNS_DIR, STRENGTH_LABEL, load_settings, load_signals, load_companies
from .models import Match
from .runlog import RunLog
from .sources.base import Fetcher
from .sources.ats import FETCHERS
from .sources import edgar
from .detect import Detector, norm
from .llm import LLMClassifier
from .resolve import Resolver, is_staffing, real_employer, name_key
from .score import score_company

DEFAULTS = {"sources": ["greenhouse", "lever", "ashby", "sec_edgar"], "query": None, "states": None,
            "companies": None, "max_sec_docs": 40, "use_cache": True, "use_llm": True, "icp": {}}

def _registry_match(reg, wanted):
    out = []
    w = [x.lower().strip() for x in wanted]
    for c in reg:
        names = {c["name"].lower(), (c.get("domain") or "").lower()}
        if any(x in names or name_key(x) == name_key(c["name"]) for x in w): out.append(c)
    return out

def guess_registry_entry(domain):
    label = re.sub(r"^https?://|^www\.", "", domain.lower()).split("/")[0].split(".")[0]
    return {"name": label.title(), "domain": domain, "greenhouse": label, "lever": label, "ashby": label,
            "guessed": True}

def run_scan(params=None, progress=None):
    p = {**DEFAULTS, **(params or {})}
    settings, signals = load_settings(), load_signals()
    for k, v in (p.get("icp") or {}).items(): settings["icp"][k] = v
    sig_by_id = {s["id"]: s for s in signals}
    run_id = time.strftime("%Y%m%d-%H%M%S") + "-" + uuid.uuid4().hex[:4]
    log = RunLog(run_id)
    def prog(msg):
        log.info(msg)
        if progress: progress(msg)
    f_ats = Fetcher(log, use_cache=p["use_cache"])
    f_sec = Fetcher(log, user_agent=settings["sec_user_agent"], use_cache=p["use_cache"], min_interval=0.15)
    detector = Detector(signals)
    llm = LLMClassifier(settings, signals, log) if p["use_llm"] else None
    if llm and not llm.enabled:
        log.info("LLM pass off (no LLM_API_KEY). Indirect signals use the pattern pass only.")

    reg = load_companies()
    if p["companies"]:
        sel = _registry_match(reg, p["companies"])
        known = {c["name"].lower() for c in sel}
        for w in p["companies"]:
            if "." in w and not _registry_match(reg, [w]): sel.append(guess_registry_entry(w))
        reg = sel
    prog(f"Scanning {len(reg)} registry companies on {[s for s in p['sources'] if s != 'sec_edgar']}")

    # 1. fetch
    docs = []
    def fetch_one(args):
        c, src = args
        try:
            d = FETCHERS[src](f_ats, c)
            return c, src, d
        except Exception as e:
            log.error(f"{src}:{c['name']} failed: {type(e).__name__}: {e}")
            return c, src, []
    jobs = [(c, s) for c in reg for s in ("greenhouse", "lever", "ashby") if s in p["sources"] and c.get(s)]
    with ThreadPoolExecutor(8) as ex:
        for c, src, d in ex.map(fetch_one, jobs):
            if d: log.info(f"{src}/{c.get(src)}: {len(d)} postings", source=src)
            elif c.get("guessed"): pass
            else: log.warn(f"{src}/{c.get(src)}: no postings", source=src)
            for x in d:
                x.naics_hint, x.employees = c.get("naics"), c.get("employees")
                x.meta["hq_state"] = c.get("hq_state")
            docs += d
            log.count(f"docs.{src}", len(d))
    if p["query"]:
        terms = [t.lower() for t in re.split(r"[,;]| OR ", p["query"]) if t.strip()]
        before = len(docs)
        docs = [d for d in docs if d.source_type != "job_posting" or any(t.strip() in (d.title + " " + d.text).lower() for t in terms)]
        prog(f"Query filter {terms}: {before} -> {len(docs)} postings")
    if p["states"]:
        before = len(docs)
        docs = [d for d in docs if d.state in p["states"] or not d.state]
        prog(f"Region filter {p['states']}: {before} -> {len(docs)} documents")
    if "sec_edgar" in p["sources"]:
        qs = [q for s in signals for q in (s.get("edgar_queries") or [])]
        if p["query"]: qs = [f'"{p["query"]}"'] + qs[:3] if "," not in p["query"] else qs
        ciks = None
        if p["companies"]:
            ciks = _tickers_to_ciks(f_sec, p["companies"], log)
            qs = qs or []
        if p["companies"] and not ciks:
            log.info("SEC: no CIK found for requested companies, skipping filings")
        else:
            sec = edgar.fetch_for_queries(f_sec, qs, p["max_sec_docs"], log, ciks=ciks)
            if p["states"]: sec = [d for d in sec if d.state in p["states"]]
            log.count("docs.sec_edgar", len(sec))
            prog(f"SEC EDGAR: {len(sec)} filings downloaded")
            docs += sec
    log.count("documents_fetched", len(docs))

    # 2. detect
    all_matches, matched_docs = [], {}
    by_doc = {d.doc_id: d for d in docs}
    for d in docs:
        ms = detector.detect(d)
        if llm and llm.enabled and d.source_type == "job_posting" and not any(m.match_type == "direct" for m in ms) \
                and re.search(r"plan|suppl|material|procure|purchas|inventor|logistic|production|operations|buyer|schedul", d.title, re.I):
            ms += [m for m in llm.classify(d) if m.signal_id not in {x.signal_id for x in ms}]
        for m in ms:
            all_matches.append(m); matched_docs[d.doc_id] = d
    # posting-pattern signal (difficulty hiring planners)
    pr = settings["pattern_rules"]
    rx = re.compile(pr["planner_title_regex"], re.I)
    by_co = {}
    for d in docs:
        if d.source_type == "job_posting" and rx.search(d.title): by_co.setdefault(d.company, []).append(d)
    for co, ds in by_co.items():
        old = [d for d in ds if d.published_at and (date.today() - datetime.fromisoformat(d.published_at).date()).days >= pr["planner_repost_days"]]
        if len(ds) >= pr["planner_min_open_roles"] or old:
            d = (old or ds)[0]
            why = (f"{len(ds)} planner roles open at once" if len(ds) >= pr["planner_min_open_roles"]
                   else f"planner role open since {d.published_at} (90+ days)")
            all_matches.append(Match("difficulty_hiring_planners", "indirect", d.title, 0.6 if len(ds) >= 3 else 0.55,
                                     f"Pattern across postings: {why}", "posting_pattern", d.doc_id, co, d.source, d.source_type, d.url, d.published_at))
            matched_docs[d.doc_id] = d
    log.count("matches_raw", len(all_matches))
    prog(f"Detection: {len(all_matches)} matches in {len(matched_docs)} documents")

    # 2b. website for SEC filers (SEC submissions API, public)
    seen_cik = {}
    for did, d in matched_docs.items():
        cik = d.meta.get("cik")
        if d.source == "sec_edgar" and cik and not d.domain:
            if cik not in seen_cik:
                sub = f_sec.get(f"https://data.sec.gov/submissions/CIK{int(cik):010d}.json", source="sec_edgar") or {}
                w = (sub.get("website") or "").strip()
                seen_cik[cik] = re.sub(r"^https?://(www\.)?|/.*$", "", w) or _site_from_text(d.text)
            d.domain = seen_cik[cik]
    # 3. resolve
    R = Resolver(settings)
    reg_by_name = {name_key(c["name"]): c for c in load_companies()}
    dropped = []
    for m in all_matches:
        d = by_doc[m.doc_id]
        name = d.company
        if is_staffing(name, settings["staffing_name_regex"]):
            emp = real_employer(d.text)
            if not emp:
                dropped.append({"company": name, "reason": "staffing agency, employer not named"}); log.count("dropped_staffing"); continue
            name = emp
        rc = reg_by_name.get(name_key(name), {})
        c = R.resolve(name, domain=rc.get("domain") or d.domain, state=rc.get("hq_state") or d.state, naics=rc.get("naics") or d.naics_hint,
                      sic=d.sic, employees=rc.get("employees") or d.employees,
                      location=(f"{rc['hq_state']}, US (HQ)" if rc.get("hq_state") else d.location))
        md = {**m.to_dict(), "location": d.location}
        dup = next((x for x in c["matches"] if x["signal_id"] == m.signal_id and norm(x["evidence_quote"]).lower() == norm(m.evidence_quote).lower()), None)
        if dup:   # same sentence reposted across postings: keep one row, count the rest
            dup.setdefault("also_in", []).append(m.source_url)
        else:
            c["matches"].append(md)
    # 4. ICP + score
    out = []
    for c in R.companies:
        ok, reasons = R.icp_check(c)
        if not ok:
            dropped.append({"company": c["name"], "reason": "ICP: " + "; ".join(reasons)}); log.count("dropped_icp"); continue
        sc = score_company(c["matches"], sig_by_id, settings)
        top = sorted(c["matches"], key=lambda m: -settings["strength_weights"][sig_by_id[m["signal_id"]]["strength"]] * m["confidence"])
        top_sig = sig_by_id[top[0]["signal_id"]]
        mods = sorted({mod for m in c["matches"] for mod in sig_by_id[m["signal_id"]].get("modules", [])})
        dates = [m["published_at"] for m in c["matches"] if m.get("published_at")]
        sigrows = []
        for m in sorted(c["matches"], key=lambda m: -settings["strength_weights"][sig_by_id[m["signal_id"]]["strength"]] * m["confidence"]):
            s = sig_by_id[m["signal_id"]]
            sigrows.append({"signal": s["name"], "signal_id": s["id"], "strength": STRENGTH_LABEL[s["strength"]], "match_type": m["match_type"],
                            "evidence_quote": m["evidence_quote"], "source_type": m["source_type"], "source": m["source"], "source_url": m["source_url"],
                            "date_posted": m.get("published_at"), "confidence": m["confidence"], "reason": m["reason"],
                            "stockly_alignment": s.get("modules", []), "method": m["method"], "same_text_in_n_other_postings": len(m.get("also_in", []))})
        out.append({"company": c["name"], "aliases": c["aliases"], "domain": c.get("domain"), "location": c.get("location") or c.get("state"),
                    "state": c.get("state"), "score": sc["score"], "tier": sc["tier"], "n_signals": len(sc["breakdown"]),
                    "top_signals": [r["name"] for r in sc["breakdown"][:3]], "stockly_modules": mods,
                    "last_seen": max(dates) if dates else None, "source_types": sorted({m["source_type"] for m in c["matches"]}),
                    "employees": c.get("employees"), "icp_notes": R.icp_check(c)[1],
                    "score_breakdown": sc["breakdown"], "score_explanation": sc["explanation"], "signals": sigrows,
                    "handoff": {"buyer_persona": top_sig.get("persona"), "outreach_angle": top_sig["angle"].format(company=c["name"])}})
    out.sort(key=lambda r: -r["score"])
    for i, r in enumerate(out, 1): r["rank"] = i
    log.count("companies_found", len(out))
    qualifying = [r for r in out if any(s["strength"] in ("Very high", "High") for s in r["signals"])]
    snapshot = {}
    for did, d in matched_docs.items():
        qs = [m.evidence_quote for m in all_matches if m.doc_id == did]
        snapshot[did] = {"url": d.url, "title": d.title, "source": d.source, "company": d.company, "published_at": d.published_at, "quotes": qs}
    run = {"run_id": run_id, "created": datetime.now().isoformat(timespec="seconds"), "params": p, "companies": out,
           "qualifying_companies": len(qualifying), "dropped": dropped, "evidence_docs": snapshot, "log": log.to_dict()}
    (RUNS_DIR / f"{run_id}.json").write_text(json.dumps(run, indent=1))
    prog(f"Done: {len(out)} companies ({len(qualifying)} with a Very high or High signal)")
    return run

def _site_from_text(text):
    """SEC filings usually state 'our website is www.example.com' near the front. Best effort, may be None."""
    for m in re.finditer(r"(?i)(?:web\s?site|internet)[^.]{0,120}?((?:www\.)?[a-z0-9][a-z0-9-]{1,40}\.(?:com|net|org|io))\b", text[:400_000]):
        dom = re.sub(r"^www\.", "", m.group(1).lower())
        if not any(x in dom for x in ("sec.gov", "edgar", "nyse", "nasdaq")): return dom
    return None

def _tickers_to_ciks(f, names, log):
    data = f.get("https://www.sec.gov/files/company_tickers.json", source="sec_edgar") or {}
    ciks = []
    for n in names:
        label = re.sub(r"^https?://|^www\.", "", n.lower()).split("/")[0].split(".")[0]
        for row in data.values():
            if name_key(row["title"]) == name_key(label) or row["ticker"].lower() == label or name_key(row["title"]).startswith(name_key(label) + " "):
                ciks.append(str(row["cik_str"]).zfill(10)); break
    return ciks

def load_run(run_id=None):
    files = sorted(RUNS_DIR.glob("*.json"))
    if run_id: files = [RUNS_DIR / f"{run_id}.json"]
    return json.loads(files[-1].read_text()) if files and files[-1].exists() else None

def list_runs():
    return [p.stem for p in sorted(RUNS_DIR.glob("*.json"), reverse=True)]

COMPANY_COLS = ["rank", "company", "domain", "location", "score", "tier", "n_signals", "top_signals", "stockly_modules", "last_seen", "buyer_persona", "outreach_angle"]
SIGNAL_COLS = ["company", "signal", "strength", "match_type", "evidence_quote", "source_type", "source_url", "date_posted", "confidence", "stockly_alignment", "reason"]

def to_csv(run, kind="companies"):
    buf = io.StringIO()
    if kind == "companies":
        w = csv.DictWriter(buf, COMPANY_COLS); w.writeheader()
        for r in run["companies"]:
            w.writerow({**{k: r.get(k) for k in COMPANY_COLS}, "top_signals": " | ".join(r["top_signals"]),
                        "stockly_modules": ", ".join(r["stockly_modules"]), "buyer_persona": r["handoff"]["buyer_persona"],
                        "outreach_angle": r["handoff"]["outreach_angle"]})
    else:
        w = csv.DictWriter(buf, SIGNAL_COLS); w.writeheader()
        for r in run["companies"]:
            for s in r["signals"]:
                w.writerow({**{k: s.get(k) for k in SIGNAL_COLS}, "company": r["company"], "stockly_alignment": ", ".join(s["stockly_alignment"])})
    return buf.getvalue()


def diff_runs(new, old):
    """Scheduled-mode helper: only evidence that was not in the previous run (same signal + quote)."""
    seen = {(c["company"], s["signal_id"], norm(s["evidence_quote"]).lower()) for c in old["companies"] for s in c["signals"]}
    out = []
    for c in new["companies"]:
        fresh = [s for s in c["signals"] if (c["company"], s["signal_id"], norm(s["evidence_quote"]).lower()) not in seen]
        if fresh: out.append({"company": c["company"], "tier": c["tier"], "score": c["score"], "new_signals": fresh,
                              "new_company": not any(o["company"] == c["company"] for o in old["companies"])})
    return out
