"""Explainable scoring. score = sum over distinct signals of (weight x confidence x recency x source-diversity), with breadth decay."""
from datetime import date, datetime
from .config import STRENGTH_LABEL

def recency(published, s):
    if not published: return s["recency_floor"], None
    try: age = (date.today() - datetime.fromisoformat(published[:10]).date()).days
    except Exception: return s["recency_floor"], None
    f = 0.5 ** (max(age, 0) / s["recency_half_life_days"])
    return round(max(f, s["recency_floor"]), 3), age

def score_company(matches, signals_by_id, settings):
    sc, W = settings["scoring"], settings["strength_weights"]
    by_sig = {}
    for m in matches: by_sig.setdefault(m["signal_id"], []).append(m)
    rows = []
    for sid, ms in by_sig.items():
        sig = signals_by_id[sid]
        w = W[sig["strength"]]
        best = max(ms, key=lambda m: m["confidence"] * recency(m.get("published_at"), sc)[0])
        rec, age = recency(best.get("published_at"), sc)
        types = {m["source_type"] for m in ms}
        div = 1 + sc["source_diversity_bonus"] * (len(types) - 1)
        base = w * best["confidence"] * rec * div
        rows.append({"signal_id": sid, "name": sig["name"], "strength": sig["strength"], "weight": w,
                     "confidence": best["confidence"], "recency": rec, "age_days": age,
                     "source_types": sorted(types), "diversity": round(div, 2), "points": base,
                     "n_evidence": len(ms)})
    rows.sort(key=lambda r: -r["points"])
    total, parts = 0.0, []
    for i, r in enumerate(rows):
        d = sc["breadth_decay"][min(i, len(sc["breadth_decay"]) - 1)]
        r["breadth_factor"] = d
        r["contribution"] = round(r["points"] * d, 2)
        total += r["points"] * d
        parts.append(f"{r['name']}: {r['weight']} x conf {r['confidence']} x recency {r['recency']}"
                     + (f" x diversity {r['diversity']}" if r['diversity'] > 1 else "")
                     + (f" x breadth {d}" if d != 1 else "") + f" = {r['contribution']}")
    total = round(total, 2)
    strong = [r for r in rows if r["strength"] in ("very_high", "high") and r["confidence"] >= sc["hot_needs_strong_signal_confidence"]]
    has_core = any(r["weight"] >= 3 for r in rows)
    if total >= sc["hot_min_score"] and strong: tier = "Hot"
    elif total >= sc["warm_min_score"] and has_core: tier = "Warm"
    else: tier = "Watch"
    note = ""
    if rows and not has_core:
        note = " Only Conditional/Low signals found, so the tier is capped at Watch."
    elif total >= sc["hot_min_score"] and not strong:
        note = " Score is high but no Very high/High signal at sufficient confidence, so it is not Hot."
    return {"score": total, "tier": tier, "breakdown": rows,
            "explanation": "; ".join(parts) + f". Total {total} -> {tier}." + note}
