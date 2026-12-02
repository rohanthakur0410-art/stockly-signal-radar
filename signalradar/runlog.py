import time, json
from collections import Counter

class RunLog:
    """Collects what a run did: sources hit, docs fetched, matches, errors/retries, LLM tokens and cost."""
    def __init__(self, run_id):
        self.run_id = run_id
        self.started = time.time()
        self.events = []
        self.counters = Counter()
        self.llm = {"calls": 0, "input_tokens": 0, "output_tokens": 0, "cost_usd": 0.0}

    def log(self, level, msg, **kw):
        self.events.append({"t": round(time.time() - self.started, 2), "level": level, "msg": msg, **kw})

    def info(self, msg, **kw): self.log("info", msg, **kw)
    def warn(self, msg, **kw): self.counters["warnings"] += 1; self.log("warn", msg, **kw)
    def error(self, msg, **kw): self.counters["errors"] += 1; self.log("error", msg, **kw)
    def count(self, key, n=1): self.counters[key] += n

    def add_llm(self, inp, out, cost):
        self.llm["calls"] += 1
        self.llm["input_tokens"] += inp
        self.llm["output_tokens"] += out
        self.llm["cost_usd"] = round(self.llm["cost_usd"] + cost, 6)

    def to_dict(self):
        return {"run_id": self.run_id, "duration_s": round(time.time() - self.started, 1),
                "counters": dict(self.counters), "llm": self.llm, "events": self.events[-400:]}
