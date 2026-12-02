# Demo video script (about 3.5 minutes)

Before you start: run `./run_demo.sh` (or double-click the app link if hosted). The page opens in your browser. Start your screen recorder (Windows: Win+Alt+R. Mac: Cmd+Shift+5. Phone: built-in screen recorder). Talk slowly. Short pauses are fine.

**0:00 Intro (say)**
"Hi, I'm Rohan Thakur. This is Signal Radar, my solution for the Stockly GTM task. It scans public job boards and SEC filings to find US manufacturers with a buying signal for Stockly. Every signal has an exact quote and a source link."

**0:20 Running a scan (click: left menu "1. Run a scan")**
Say: "Here I start a scan. I can pick sources, add a search query like planner or buyer, filter by state, or paste a list of companies."
Click: tick greenhouse, lever, ashby. Type `planner, buyer` in Search query. Click **Run scan**. Wait for it to finish.
Say: "It fetched public job boards only, no logins. Raw data is cached so a run can be repeated."
(If the internet is slow, skip the wait and say "I'll use my full sample run, which also includes SEC filings.") Then in the left box "Showing run" choose "sample run (committed)".

**1:10 Ranked list (click: "2. Ranked companies")**
Say: "This is the ranked list: 55 manufacturers, 51 with a Very high or High signal. Each has a score, a tier Hot, Warm or Watch, the top signals and the Stockly modules that fit."
Click the Tier filter and remove Watch. Then pick a Signal filter, for example "Manual daily shortage reports". Say: "I can filter by tier, signal or source." Click **Download companies CSV**. Say: "And export CSV or JSON."

**1:50 Drill-down (click: "3. Company drill-down")**
Pick Saronic (rank 1). Say: "For each company I can see why it ranked. The likely buyer is a Plant Manager and this is the outreach line a sales rep could send."
Click **How the score was calculated**. Say: "The score is explainable: signal strength times confidence times recency, with more weight for different signals and for a signal confirmed by two sources."
Scroll to the evidence. Say: "Each signal shows whether it was stated directly or implied, the exact quote from the posting, and a link to the source."
Click one **Open source** link, show the real posting for 5 seconds, come back.

**2:40 Run log (click: "4. Run log")**
Say: "The run log shows the sources hit, documents fetched, matches, errors and retries, and LLM tokens and cost. This run used no LLM, so cost is zero."

**3:00 Evaluation (click: "5. Evaluation")**
Say: "I hand-labelled 112 documents, 89 of them with no signal. On the holdout set, which I never tuned on, direct matches get about 71% precision and 71% recall. Indirect matches are weak without the LLM pass, and I say so in the README. I also explain three cases where the tool got it wrong."

**3:25 Availability (say)**
"I'm available to join immediately. Thank you."
(Only say "immediately" if that is true for you. Your Dec 10 full-time start date is what was recorded.)

Stop the recording. Save as MP4. Check it is between 2 and 5 minutes.
