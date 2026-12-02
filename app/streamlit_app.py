import sys, json
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import pandas as pd
import streamlit as st
from signalradar.pipeline import run_scan, load_run, list_runs, to_csv
from signalradar.config import load_signals, STRENGTH_LABEL
from signalradar.evaluate import evaluate

st.set_page_config(page_title="Signal Radar for Stockly", page_icon="📡", layout="wide")
st.markdown("""
<style>
.block-container {padding-top: 1.6rem; max-width: 1300px;}
.hero {background: linear-gradient(120deg,#0f172a,#1e3a8a); color:#fff; padding:20px 26px; border-radius:14px; margin-bottom:14px;}
.hero h1 {margin:0; font-size:1.7rem; color:#fff;} .hero p {margin:4px 0 0; color:#cbd5e1;}
.badge {display:inline-block; padding:2px 10px; border-radius:999px; font-weight:600; font-size:0.78rem;}
.Hot {background:#fee2e2; color:#b91c1c;} .Warm {background:#ffedd5; color:#c2410c;} .Watch {background:#e2e8f0; color:#334155;}
.quote {border-left:4px solid #3b82f6; background:#f1f5f9; padding:8px 12px; border-radius:6px; font-style:italic; color:#0f172a;}
.small {color:#64748b; font-size:0.85rem;}
</style>""", unsafe_allow_html=True)
st.markdown('<div class="hero"><h1>📡 Signal Radar</h1><p>Finds US manufacturers showing buying signals for Stockly. Every signal comes with a word-for-word quote and a source link.</p></div>', unsafe_allow_html=True)

SAMPLE = ROOT / "samples" / "sample_run.json"
SIGNALS = {s["id"]: s for s in load_signals()}

def current_run():
    if "run" in st.session_state: return st.session_state["run"]
    r = load_run()
    if r: return r
    return json.loads(SAMPLE.read_text())

PAGES = ["1. Run a scan", "2. Ranked companies", "3. Company drill-down", "4. Run log", "5. Evaluation"]
_qp = st.query_params.get("page")
page = st.sidebar.radio("Go to", PAGES, index=int(_qp) - 1 if _qp and _qp.isdigit() and 1 <= int(_qp) <= 5 else 0)
runs = list_runs()
with st.sidebar:
    st.markdown("---")
    choice = st.selectbox("Showing run", ["sample run (committed)"] + runs)
    if choice.startswith("sample"): st.session_state["run"] = json.loads(SAMPLE.read_text())
    else: st.session_state["run"] = load_run(choice)
    R = st.session_state["run"]
    st.caption(f"Run {R['run_id']}")

R = st.session_state["run"]

if page.startswith("1"):
    t1, t2 = st.tabs(["Scan", "Single-company lookup"])
    with t1:
        c1, c2 = st.columns(2)
        sources = c1.multiselect("Sources", ["greenhouse", "lever", "ashby", "sec_edgar"], default=["greenhouse", "lever", "ashby"],
                                 help="Greenhouse, Lever and Ashby are public job boards. sec_edgar is SEC 10-K/10-Q filings.")
        query = c2.text_input("Search query (optional)", placeholder="planner, buyer, expediter")
        states = c1.multiselect("Region (state)", ["CA", "TX", "MA", "OH", "MN", "WA", "NY", "GA", "OR", "CO", "MD", "NV"])
        companies = c2.text_input("Or a list of companies / domains (comma separated)", placeholder="formlabs.com, Saronic")
        max_sec = st.slider("Max SEC filings to download", 5, 80, 20) if "sec_edgar" in sources else 0
        if st.button("Run scan", type="primary"):
            log_box = st.empty(); msgs = []
            def prog(m): msgs.append(m); log_box.code("\n".join(msgs))
            with st.spinner("Scanning public sources..."):
                r = run_scan({"sources": sources, "query": query or None, "states": states or None,
                              "companies": [x.strip() for x in companies.split(",") if x.strip()] or None, "max_sec_docs": max_sec}, progress=prog)
            st.session_state["run"] = r
            st.success(f"Done. {len(r['companies'])} companies. Open '2. Ranked companies'.")
    with t2:
        dom = st.text_input("Company domain", placeholder="formlabs.com")
        if st.button("Look up") and dom:
            with st.spinner("Checking job boards and SEC filings..."):
                r = run_scan({"companies": [dom.strip()], "max_sec_docs": 6})
            st.session_state["run"] = r
            if r["companies"]:
                c = r["companies"][0]; st.success(f"{c['company']}: {c['tier']}, score {c['score']}. See '3. Company drill-down'.")
            else:
                st.warning("No signals found, or the company is outside the ICP. " + (r["dropped"][0]["reason"] if r["dropped"] else ""))
    st.caption("Public job-board APIs and SEC EDGAR only. Nothing behind a login. Raw responses are cached so a run can be repeated.")

elif page.startswith("2"):
    comps = R["companies"]
    q = [c for c in comps if any(s["strength"] in ("Very high", "High") for s in c["signals"])]
    m = st.columns(5)
    m[0].metric("Companies", len(comps)); m[1].metric("With Very high / High signal", len(q))
    m[2].metric("Hot", sum(c["tier"] == "Hot" for c in comps)); m[3].metric("Warm", sum(c["tier"] == "Warm" for c in comps))
    m[4].metric("Documents scanned", R["log"]["counters"].get("documents_fetched", 0))
    f1, f2, f3 = st.columns(3)
    tiers = f1.multiselect("Tier", ["Hot", "Warm", "Watch"], default=["Hot", "Warm", "Watch"])
    sigs = f2.multiselect("Signal", [s["name"] for s in SIGNALS.values()])
    srcs = f3.multiselect("Source", ["job_posting", "sec_filing"])
    rows = []
    for c in comps:
        if c["tier"] not in tiers: continue
        if sigs and not any(s["signal"] in sigs for s in c["signals"]): continue
        if srcs and not any(x in c["source_types"] for x in srcs): continue
        rows.append({"Rank": c["rank"], "Company": c["company"], "Domain": c["domain"], "Location": c["location"], "Score": c["score"], "Tier": c["tier"],
                     "# signals": c["n_signals"], "Top signals": " | ".join(c["top_signals"]), "Stockly modules": ", ".join(c["stockly_modules"]), "Last seen": c["last_seen"]})
    df = pd.DataFrame(rows)
    st.dataframe(df, width="stretch", hide_index=True, height=520,
                 column_config={"Score": st.column_config.ProgressColumn(min_value=0, max_value=12, format="%.1f")})
    d1, d2, d3 = st.columns(3)
    d1.download_button("Download companies CSV", to_csv(R, "companies"), "signal_radar_companies.csv", "text/csv")
    d2.download_button("Download signals CSV (drill-down)", to_csv(R, "signals"), "signal_radar_signals.csv", "text/csv")
    d3.download_button("Download JSON", json.dumps(R["companies"], indent=1), "signal_radar.json", "application/json")

elif page.startswith("3"):
    names = [f"{c['rank']}. {c['company']}  ({c['tier']})" for c in R["companies"]]
    if not names: st.info("No companies in this run.")
    else:
        pick = st.selectbox("Company", names)
        c = R["companies"][names.index(pick)]
        st.markdown(f"### {c['company']} <span class='badge {c['tier']}'>{c['tier']}</span>", unsafe_allow_html=True)
        k = st.columns(4); k[0].metric("Score", c["score"]); k[1].metric("Signals", c["n_signals"]); k[2].metric("Domain", c["domain"] or "n/a"); k[3].metric("Location", str(c["location"] or "n/a"))
        if "size unknown" in " ".join(c.get("icp_notes", [])): st.caption("Employee count is not available from public sources, so size could not be checked against the 50 to 5,000 ICP range.")
        h = c["handoff"]
        st.info(f"**Likely buyer:** {h['buyer_persona']}\n\n**Outreach angle:** {h['outreach_angle']}")
        with st.expander("How the score was calculated"):
            st.write(c["score_explanation"])
            st.dataframe(pd.DataFrame(c["score_breakdown"])[["name", "strength", "weight", "confidence", "recency", "diversity", "breadth_factor", "contribution"]], hide_index=True, width="stretch")
        st.markdown("#### Evidence")
        for s in c["signals"]:
            with st.container(border=True):
                a, b = st.columns([3, 1])
                a.markdown(f"**{s['signal']}**  ·  {s['strength']}  ·  *{s['match_type']}*")
                b.markdown(f"<div class='small'>confidence {s['confidence']}</div>", unsafe_allow_html=True)
                st.markdown(f"<div class='quote'>\"{s['evidence_quote']}\"</div>", unsafe_allow_html=True)
                n = s.get("same_text_in_n_other_postings", 0)
                st.markdown(f"<div class='small'>{s['reason']} · {s['source_type'].replace('_', ' ')} · posted {s['date_posted']} · Stockly: {', '.join(s['stockly_alignment']) or 'n/a'}"
                            + (f" · same text in {n} other posting(s)" if n else "") + "</div>", unsafe_allow_html=True)
                st.markdown(f"[Open source]({s['source_url']})")

elif page.startswith("4"):
    L = R["log"]
    m = st.columns(5)
    m[0].metric("Duration (s)", L["duration_s"]); m[1].metric("Documents", L["counters"].get("documents_fetched", 0))
    m[2].metric("Matches", L["counters"].get("matches_raw", 0)); m[3].metric("Errors / retries", f"{L['counters'].get('errors', 0)} / {sum(v for k, v in L['counters'].items() if k.endswith('.retries'))}")
    m[4].metric("LLM tokens / cost", f"{L['llm']['input_tokens'] + L['llm']['output_tokens']} / ${L['llm']['cost_usd']}")
    st.markdown("**Sources hit**")
    src = {k: v for k, v in L["counters"].items() if k.startswith("docs.")}
    st.dataframe(pd.DataFrame([{"source": k[5:], "documents": v, "requests": L["counters"].get(k[5:] + ".requests", 0), "cache hits": L["counters"].get(k[5:] + ".cache_hits", 0),
                                "retries": L["counters"].get(k[5:] + ".retries", 0)} for k, v in src.items()]), hide_index=True)
    if L["llm"]["calls"] == 0: st.caption("LLM pass was off in this run (no API key set). Indirect signals came from the pattern pass only.")
    if R.get("dropped"):
        with st.expander(f"Dropped by ICP or staffing rules ({len(R['dropped'])})"): st.dataframe(pd.DataFrame(R["dropped"]), hide_index=True)
    st.markdown("**Event log**")
    st.dataframe(pd.DataFrame(L["events"]), hide_index=True, height=360)

else:
    st.subheader("Evaluation against hand-labelled documents")
    st.caption("Two sets: 'gold' was used while tuning the patterns, so its numbers are optimistic. 'holdout' was labelled after tuning and never used to tune. Trust the holdout.")
    for name, label in (("holdout", "Holdout (honest)"), ("gold", "Tuning set (optimistic)")):
        e = evaluate(name)
        st.markdown(f"#### {label}: {e['n_docs']} documents, {e['n_negative_docs']} with no signal, {e['n_labels']} labels")
        c = st.columns(3)
        for col, k in zip(c, ("direct", "indirect", "signal_level_any_type")):
            v = e[k]; col.metric(k.replace("_", " ").replace("any type", "(any type)"), f"P {v['precision']} / R {v['recall']}", help=f"tp {v['tp']}, fp {v['fp']}, fn {v['fn']}")
        with st.expander("Errors"): st.dataframe(pd.DataFrame(e["errors"]), hide_index=True)
    st.markdown("The README explains three failure cases in detail.")
