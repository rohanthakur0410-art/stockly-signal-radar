"""Optional LLM classifier for indirect mentions. Any OpenAI-compatible endpoint. Off unless LLM_API_KEY is set.
Every quote the model returns is checked word for word against the source; failed quotes are dropped and counted."""
import os, json, re, requests
from .detect import verify_quote, norm
from .models import Match

SYSTEM = """You are Signal Radar, a GTM analyst for manufacturing.
You look for business pain, not technology buzzwords. You never report a signal without a word-for-word quote from the source.
You say whether each signal is stated (direct) or inferred (indirect). You favor precision over recall.
Return JSON only: {"matches":[{"signal_id":"","match_type":"direct|indirect","evidence_quote":"","confidence":0.0,"reason":""}]}
Use only signal_ids from the list given. Return {"matches":[]} when nothing applies."""

class LLMClassifier:
    def __init__(self, settings, signals, log):
        cfg = settings["llm"]
        self.key = os.environ.get(cfg["enabled_if_env"])
        self.enabled = bool(self.key)
        self.base = os.environ.get("LLM_BASE_URL", cfg["base_url"]).rstrip("/")
        self.model = os.environ.get("LLM_MODEL", cfg["model"])
        self.p_in, self.p_out = cfg["usd_per_1m_input"], cfg["usd_per_1m_output"]
        self.signals = {s["id"]: s for s in signals}
        self.log = log

    def _prompt(self, doc):
        sig = "\n".join(f"- {s['id']}: {s['name']}" for s in self.signals.values())
        return f"Signals:\n{sig}\n\nSource ({doc.source_type}) title: {doc.title}\nText:\n{doc.text[:6000]}"

    def classify(self, doc, post=None):
        if not self.enabled: return []
        post = post or self._call
        try:
            content, tin, tout = post(self._prompt(doc))
        except Exception as e:
            self.log.error(f"LLM call failed: {type(e).__name__}", doc=doc.doc_id); return []
        self.log.add_llm(tin, tout, tin * self.p_in / 1e6 + tout * self.p_out / 1e6)
        try:
            data = json.loads(re.search(r"\{.*\}", content, re.S).group(0))
        except Exception:
            self.log.warn("LLM returned unparseable output", doc=doc.doc_id); return []
        out = []
        for m in data.get("matches", []):
            if m.get("signal_id") not in self.signals: continue
            if not verify_quote(m.get("evidence_quote", ""), doc.text, doc.title):
                self.log.count("llm.rejected_quotes"); continue
            out.append(Match(signal_id=m["signal_id"], match_type=m.get("match_type", "indirect"),
                             evidence_quote=norm(m["evidence_quote"]).strip(), confidence=float(min(max(m.get("confidence", 0.6), 0), 0.95)),
                             reason=m.get("reason", "")[:200], method="llm", doc_id=doc.doc_id, company=doc.company,
                             source=doc.source, source_type=doc.source_type, source_url=doc.url, published_at=doc.published_at))
        return out

    def _call(self, prompt):
        r = requests.post(f"{self.base}/chat/completions", headers={"Authorization": f"Bearer {self.key}"},
                          json={"model": self.model, "temperature": 0, "messages": [
                              {"role": "system", "content": SYSTEM}, {"role": "user", "content": prompt}]}, timeout=60)
        r.raise_for_status()
        j = r.json()
        u = j.get("usage", {})
        return j["choices"][0]["message"]["content"], u.get("prompt_tokens", 0), u.get("completion_tokens", 0)
