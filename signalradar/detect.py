"""Signal detection. Keyword pass (direct) + pattern pass (indirect) + optional LLM pass. No quote, no signal."""
import re
from .models import Match, Document

def norm(s): return re.sub(r"\s+", " ", s or "").strip()

def split_segments(text):
    out = []
    for line in (text or "").split("\n"):
        line = norm(line)
        if len(line) < 12: continue
        for seg in re.split(r"(?<=[.;!?])\s+(?=[A-Z0-9•\-])", line):
            seg = seg.strip()
            if len(seg) >= 12: out.append(seg)
    return out

def trim_quote(seg, start, end, cap=360):
    """Return a verbatim slice of the sentence that always contains the whole match, cut at word boundaries."""
    if len(seg) <= cap: return seg
    room = max(cap - (end - start), 0)
    a = max(0, start - room // 2)
    b = min(len(seg), end + room // 2 + (room // 2 - (start - a)))
    if a > 0:
        sp = seg.find(" ", a)
        a = sp + 1 if 0 <= sp < start else a
    if b < len(seg):
        sp = seg.rfind(" ", end, b)
        b = sp if sp > end else b
    return seg[a:b].strip()

def verify_quote(quote, doc_text, title=""):
    """The anti-hallucination rule: the quote must appear word for word in the source text."""
    q = norm(quote).strip(" .…\"'")
    return len(q) >= 12 and q in norm(title + "\n" + doc_text)

class Detector:
    def __init__(self, signals):
        self.signals = [s for s in signals]
        self.compiled = []
        for s in signals:
            self.compiled.append((s,
                [re.compile(p, re.I) for p in s.get("direct", []) or []],
                [re.compile(p, re.I) for p in s.get("indirect", []) or []],
                [re.compile(p, re.I) for p in s.get("exclude", []) or []]))

    def detect(self, doc: Document):
        segs = split_segments(doc.text)
        full = norm(doc.title + "\n" + doc.text)
        matches = []
        for s, direct, indirect, exclude in self.compiled:
            best = None
            for seg in segs:
                if any(x.search(seg) for x in exclude): continue
                for kind, pats, base in (("direct", direct, 0.85), ("indirect", indirect, 0.62)):
                    for p in pats:
                        m = p.search(seg)
                        if not m: continue
                        conf = base
                        if len(norm(m.group(0))) > 25: conf += 0.04   # longer phrase = more specific
                        if doc.source_type == "job_posting" and p.search(doc.title or ""): conf += 0.05
                        cand = (kind == "direct", conf, seg, m)
                        if best is None or cand[:2] > best[:2]:
                            best = cand
            if not best: continue
            is_direct, conf, seg, m = best
            quote = trim_quote(seg, m.start(), m.end())
            if quote not in full:   # quote must be verbatim
                continue
            matches.append(Match(
                signal_id=s["id"], match_type="direct" if is_direct else "indirect",
                evidence_quote=quote, confidence=round(min(conf, 0.95), 2),
                reason=(f"States the signal: '{norm(m.group(0))[:80]}'" if is_direct else
                        f"Implied by the work described: '{norm(m.group(0))[:80]}'"),
                method="keyword" if is_direct else "pattern",
                doc_id=doc.doc_id, company=doc.company, source=doc.source, source_type=doc.source_type,
                source_url=doc.url, published_at=doc.published_at))
        return matches
