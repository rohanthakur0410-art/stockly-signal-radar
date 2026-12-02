"""Evaluation against the hand-labelled set (eval/gold.json). Direct and indirect are scored separately."""
import json
from collections import defaultdict
from .config import ROOT, load_signals
from .detect import Detector
from .models import Document

def load_gold(name="gold"):
    return json.loads((ROOT / "eval" / f"{name}.json").read_text())

def evaluate(name="gold"):
    det = Detector(load_signals())
    gold = load_gold(name)
    stats = {k: defaultdict(int) for k in ("direct", "indirect", "any")}
    errors = []
    per_doc = []
    for g in gold:
        doc = Document(g["doc_id"], g["source"], g["source_type"], g["company"], g["title"], g["url"], g["text"], g.get("published_at"))
        pred = {(m.signal_id, m.match_type): m for m in det.detect(doc)}
        want = {(l["signal_id"], l["match_type"]) for l in g["labels"]}
        for kind in ("direct", "indirect"):
            P = {k for k in pred if k[1] == kind}; G = {k for k in want if k[1] == kind}
            stats[kind]["tp"] += len(P & G); stats[kind]["fp"] += len(P - G); stats[kind]["fn"] += len(G - P)
        P = {k[0] for k in pred}; G = {k[0] for k in want}
        stats["any"]["tp"] += len(P & G); stats["any"]["fp"] += len(P - G); stats["any"]["fn"] += len(G - P)
        for k in set(pred) - want:
            errors.append({"doc_id": g["doc_id"], "kind": "false_positive", "signal": k[0], "predicted_type": k[1], "quote": pred[k].evidence_quote, "title": g["title"], "company": g["company"]})
        for k in want - set(pred):
            errors.append({"doc_id": g["doc_id"], "kind": "missed", "signal": k[0], "gold_type": k[1], "title": g["title"], "company": g["company"]})
        per_doc.append({"doc_id": g["doc_id"], "gold": sorted(want), "pred": sorted(pred)})
    def prf(s):
        tp, fp, fn = s["tp"], s["fp"], s["fn"]
        p = tp / (tp + fp) if tp + fp else None; r = tp / (tp + fn) if tp + fn else None
        return {"tp": tp, "fp": fp, "fn": fn, "precision": None if p is None else round(p, 3), "recall": None if r is None else round(r, 3)}
    return {"n_docs": len(gold), "n_negative_docs": sum(1 for g in gold if not g["labels"]),
            "n_labels": sum(len(g["labels"]) for g in gold), "direct": prf(stats["direct"]),
            "indirect": prf(stats["indirect"]), "signal_level_any_type": prf(stats["any"]), "errors": errors, "per_doc": per_doc}

if __name__ == "__main__":
    import sys
    for name in (sys.argv[1:] or ["gold", "holdout"]):
        r = evaluate(name)
        print("==", name, {k: v for k, v in r.items() if k not in ("errors", "per_doc")})
        for e in r["errors"]: print("  ", e)
