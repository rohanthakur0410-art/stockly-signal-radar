"""SEC EDGAR full-text search (public, official). 10-K / 10-Q text about shortages, inventory reduction, supplier delays."""
import re
from datetime import date, timedelta
from ..models import Document
from .base import html_to_text

SEARCH = "https://efts.sec.gov/LATEST/search-index"

def _name(display):
    return re.sub(r"\s*\(.*$", "", display.split("  (")[0]).strip().rstrip(",")

def search_filings(f, query, forms="10-K,10-Q", months=18, ciks=None, limit=100):
    start = (date.today() - timedelta(days=30 * months)).isoformat()
    params = {"q": query, "forms": forms, "dateRange": "custom", "startdt": start, "enddt": date.today().isoformat()}
    if ciks: params["ciks"] = ",".join(ciks)
    data = f.get(SEARCH, params=params, source="sec_edgar")
    hits = ((data or {}).get("hits") or {}).get("hits", [])
    return hits[:limit]

def hit_to_doc(f, hit, max_chars=2_500_000):
    src = hit["_source"]
    adsh, _, fname = hit["_id"].partition(":")
    cik = str(int(src["ciks"][0]))
    url = f"https://www.sec.gov/Archives/edgar/data/{cik}/{adsh.replace('-', '')}/{fname}"
    raw = f.get(url, as_text=True, source="sec_edgar")
    if not raw:
        return None
    text = html_to_text(raw[:max_chars * 3])[:max_chars]
    state = (src.get("biz_states") or [None])[0]
    return Document(
        doc_id=f"sec:{adsh}:{fname}", source="sec_edgar", source_type="sec_filing",
        company=_name(src["display_names"][0]), title=f"{src.get('form')} for period {src.get('period_ending')}",
        url=url, text=text, published_at=src.get("file_date"),
        location=(src.get("biz_locations") or [None])[0], state=state,
        sic=(src.get("sics") or [None])[0], meta={"cik": cik, "form": src.get("form")})

def fetch_for_queries(f, queries, max_docs, log, ciks=None, months=18):
    seen, docs = set(), []
    for q in queries:
        hits = search_filings(f, q, ciks=ciks, months=months)
        log.info(f"SEC search '{q}' returned {len(hits)} hits", source="sec_edgar")
        for h in hits:
            if len(docs) >= max_docs: return docs
            src = h["_source"]
            key = (src["ciks"][0], src.get("period_ending"), src.get("form"))
            if key in seen: continue
            sic = (src.get("sics") or [None])[0]
            if not (sic and 2000 <= int(sic) <= 3999):   # cheap ICP prefilter before downloading a big filing
                continue
            if src.get("file_type") not in ("10-K", "10-Q"): continue   # main document only, skip exhibits
            if (src.get("biz_states") or [None])[0] not in US_STATES: continue
            seen.add(key)
            d = hit_to_doc(f, h)
            if d: docs.append(d)
    return docs

US_STATES = set("AL AK AZ AR CA CO CT DE FL GA HI ID IL IN IA KS KY LA ME MD MA MI MN MS MO MT NE NV NH NJ NM NY NC ND OH OK OR PA RI SC SD TN TX UT VT VA WA WV WI WY DC".split())
