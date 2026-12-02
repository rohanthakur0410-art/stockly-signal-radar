# Signal Radar for Stockly

Signal Radar scans public sources and returns a ranked list of US manufacturers that show a Stockly buying signal. Each signal comes with a **word-for-word quote**, a source link, a confidence, and a one-line reason. Each company gets an explainable score, a tier (Hot / Warm / Watch), a likely buyer persona, and an outreach angle a rep could send.

Built for the Analytos Labs GTM Engineer task.

## Run it (one command)

```bash
./run_demo.sh          # installs deps, opens the UI at http://localhost:8501
```

The UI opens on a committed sample run, so it works with no network. To run a fresh scan, use **1. Run a scan**.
The API: `uvicorn app.api:app --port 8000` (docs at `/docs`). Tests: `python -m pytest tests`.

## Architecture: source -> extract -> resolve -> score -> output

```
signalradar/sources/ats.py     Greenhouse, Lever, Ashby public job-board JSON APIs
signalradar/sources/edgar.py   SEC EDGAR full-text search + 10-K/10-Q text (the non-job source)
signalradar/sources/base.py    HTTP fetcher: on-disk raw cache, retries, SEC-friendly pacing
signalradar/detect.py          keyword pass (direct) + pattern pass (indirect) + quote verification
signalradar/llm.py             optional LLM pass for indirect mentions (off unless LLM_API_KEY is set)
signalradar/resolve.py         one record per company, staffing handling, ICP filter
signalradar/score.py           explainable scoring and tiers
signalradar/pipeline.py        orchestration, posting-pattern signal, hand-off fields, CSV/JSON export
signalradar/evaluate.py        precision/recall against the hand-labelled sets
app/api.py                     FastAPI: start a scan, list companies, get a company, export
app/streamlit_app.py           UI: run panel, ranked list + filters, drill-down, run log, evaluation
config/signals.yaml            the signals (edit here, no code change)
config/settings.yaml           ICP, weights, recency, tier thresholds
config/companies.yaml          seed registry of manufacturers with public job boards
```

**No quote, no signal.** Every match must have a quote that appears word for word in the source text (whitespace-normalised). The keyword and pattern passes build quotes by slicing the source, and the LLM pass has its quotes checked against the source; anything that fails is dropped and counted (`llm.rejected_quotes`).

**Direct vs indirect.** Direct means the signal is stated ("Prepare the daily shortage report"). Indirect means the work implies it ("Own the morning hot list of short parts"). Direct matches start at 0.85 confidence, indirect at 0.62. Longer, more specific phrases get a small bump.

**Posting patterns.** "Difficulty hiring experienced planners" is detected from the pattern of postings, not the text: 3 or more planner/scheduler roles open at once at one company, or a planner role open 90+ days.

## How to add a source
Write a function that returns `Document` objects (see `sources/ats.py`: about 15 lines per source). Register it in `FETCHERS` and add a `source_type`. Detection, resolution and scoring need no changes. To add a company to the Greenhouse/Lever/Ashby scan, add one row to `config/companies.yaml`.

## How to add or edit a signal
Edit `config/signals.yaml`. A signal has an id, name, strength, `direct` regexes, `indirect` regexes, optional `exclude` regexes, SEC queries, Stockly modules, a buyer persona and an outreach template. No code change. Run `python -m signalradar.evaluate` to see the effect on the labelled sets.

## Company resolution and ICP
Names are normalised (case, punctuation, Inc/LLC/Corp, "Mfg" to "Manufacturing") and merged when they match or are 0.9+ similar with the same first word, so "ACME Mfg. Inc." and "Acme Manufacturing" become one record. Evidence is merged across sources. Staffing agencies are dropped unless the posting names the real employer ("our client, X"). ICP defaults (all in `settings.yaml`): NAICS 31-33 (SIC 2000-3999 for SEC filers), US, 50-5,000 employees. Pharma and biotech (SIC 2833-2836) are excluded by default. Employee count is not available from the public sources used here, so size is flagged as unknown and not filtered (`keep_unknown_size: true`). Set it to `false` to drop companies with unknown size.

## Scoring (explainable)
For each distinct signal: `points = weight x confidence x recency x source_diversity`.
- weight: Very high 5, High 4, Medium-high 3, Conditional 1, Low 0.5
- recency: half-life 180 days, floor 0.3
- source diversity: x1.25 when the same signal is confirmed by a second source type (job posting plus 10-K)
- breadth: signals are sorted by points and multiplied by 1, 0.7, 0.5, 0.35, 0.25. Several different signals beat one repeated signal
- the company score is the sum

Tiers: **Hot** = score 6 or more and at least one Very high/High signal at 0.6+ confidence. **Warm** = score 3 or more with at least one signal of weight 3+. Everything else is **Watch**. Conditional and Low signals alone can never leave Watch. The drill-down shows the arithmetic for every signal.

## Sample run
`samples/sample_run.json`, `samples/sample_companies.csv`, `samples/sample_signals.csv`.
32 seed manufacturers on Greenhouse/Lever/Ashby plus 80 SEC 10-K/10-Q filings: 4,634 documents scanned, **55 US manufacturers found, 51 of them with at least one Very high or High signal** (14 Hot, 12 Warm, 29 Watch). Ten more companies were dropped by the ICP rules.

## Evaluation
Hand-labelled documents: `eval/gold.json` (88 docs, 71 with no signal) and `eval/holdout.json` (24 docs, 18 with no signal). Job postings plus 10-K/10-Q passages. I labelled them myself. Direct and indirect are scored separately: a hit counts only if signal id and type both match. Run `python -m signalradar.evaluate`.

| Set | Direct P / R | Indirect P / R | Signal found, any type P / R |
|---|---|---|---|
| Round 1, before any tuning (gold, original labels) | 0.57 / 0.40 | n/a (0 predicted) / 0.00 | 0.71 / 0.21 |
| Gold after tuning (optimistic: tuned on it) | 0.92 / 0.92 | 0.87 / 1.00 | 0.89 / 0.96 |
| **Holdout (labelled after tuning, never tuned on)** | **0.71 / 0.71** | **0.00 / 0.00** | **0.88 / 0.50** |

Read the holdout row. The pattern pass is precise on direct mentions and weak on indirect ones: it finds indirect signals only when the wording matches a pattern I wrote. Indirect recall is the main gap, and it is what the optional LLM pass is for.

Small samples: 14 labels on the holdout, so each miss moves the numbers a lot. Labelling is one person's judgement. Round 1 also showed my own labelling errors (see failure case 1).

### Three cases where the tool got it wrong
1. **Skydio "Head of Material Program Management" (holdout).** It flagged "Production disruptions attributable to material shortages" as a direct Very high signal, and I had it as a false positive. It is not: I had only skimmed a capped list of lines and missed that sentence. The tool was right and my label was wrong. Same thing happened to 3 round-1 "false positives", which I relabelled and marked in `gold.json`. Lesson: hand labels need a full read, and a disagreement is worth a second look from both sides. The same posting also shows a real miss: "recurring shortages, excess inventory, expedites" was not caught as "excess inventory and shortages coexist" because the pattern wants the words in a different order.
2. **Divergent "Advanced Manufacturing Operations Specialist".** "Help investigate part shortages and labor constraints impacting these work centers" was returned as a direct "material shortages disrupt production" signal. I labelled it indirect: it says shortages affect work centers, not that production stops. This is a direct vs indirect boundary call, so it counts as one false positive and one miss. The posting also says priorities "can shift rapidly based on engineering changes", which is an indirect schedule-revision signal that no pattern covers.
3. **Velo3D "Sr. Buyer".** "Operating in a high-mix, low-volume capital equipment environment" matched "increasing product variety". It describes the environment, not growing variety. A regex cannot tell "we work in high-mix" from "our variety is growing". The LLM pass should handle this better, but that is untested here (see Limitations).

## Cost per 100 documents
- Keyword + pattern passes: **$0**. Measured on this run: 4,634 documents scanned with no paid API calls.
- With the LLM pass on: not measured, because no API key was available while building. Estimate with the defaults in `settings.yaml` (Gemini 2.0 Flash, $0.10 / $0.40 per million input / output tokens, which are list prices I did not re-check): about 1,700 input and 150 output tokens per document, so about **$0.02 per 100 documents**. The run log records real tokens and cost per run. The LLM only sees job postings whose title looks supply-chain-related and that have no direct match.

## Limitations, and each site's terms
- **Sources are public only.** Greenhouse, Lever and Ashby expose public job-board JSON APIs meant for embedding listings. SEC EDGAR full-text search and filings are public, accessed with a descriptive User-Agent and a pause between requests (set `SEC_CONTACT` to your email). No LinkedIn, no logins, no scraping of rendered pages. Nothing is fetched from a site whose terms forbid it. Raw responses are cached in `data/cache/` so a run can be repeated.
- **Seed registry.** Job-board scans only cover companies listed in `config/companies.yaml` (32 manufacturers, mostly hardware and aerospace startups, because those use Greenhouse/Lever/Ashby). Large traditional manufacturers mostly use Workday, which this version does not read. The SEC source is what brings in traditional manufacturers.
- **Industry and HQ state** for the registry are entered by hand. For SEC filers they come from the filing's SIC code and business address.
- **Company size is unknown** for most companies (see ICP).
- **SEC risk-factor language is generic.** Many 10-Ks say "material shortages could disrupt production" as boilerplate. Those are real mentions but weaker evidence than a hiring signal, so SEC-only companies mostly land in Watch.
- **The LLM pass is implemented and unit-tested with a fake model, but never run against a real model.** The sample run and all numbers above are from the keyword and pattern passes alone.
- Adzuna or a Google Jobs API were not used (they need keys).
- **robots.txt:** each host's robots.txt is checked before fetching, with its crawl-delay and one request at a time per host. Ashby returns 401 for robots.txt (treated as no rules). The three job-board APIs are public JSON endpoints.
- **Company domain for SEC filers** is best effort: taken from the SEC record, else from a website mentioned in the filing text. Some stay blank.
- **Scheduled mode:** `python -m signalradar.daily` (run from cron) re-scans without cache and prints only new evidence since the last run. The API has `/runs/{id}/new-since/{prev}`. Tested on a small scale only.
- Not built: CRM push (optional in the brief).
