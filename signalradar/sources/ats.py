"""Public applicant-tracking-system job boards: Greenhouse, Lever, Ashby. No login, public JSON APIs only."""
from datetime import datetime, timezone
from ..models import Document
from .base import html_to_text

def _iso(v):
    if v is None: return None
    try:
        if isinstance(v, (int, float)):
            return datetime.fromtimestamp(v / 1000, tz=timezone.utc).date().isoformat()
        return str(v)[:10]
    except Exception:
        return None

def _state(loc):
    import re
    m = re.search(r",\s*([A-Z]{2})\b", loc or "")
    return m.group(1) if m else None

def fetch_greenhouse(f, company):
    slug = company["greenhouse"]
    data = f.get(f"https://boards-api.greenhouse.io/v1/boards/{slug}/jobs", params={"content": "true"}, source="greenhouse")
    docs = []
    for j in (data or {}).get("jobs", []):
        loc = (j.get("location") or {}).get("name")
        docs.append(Document(
            doc_id=f"gh:{slug}:{j['id']}", source="greenhouse", source_type="job_posting",
            company=company["name"], title=j.get("title", ""), url=j.get("absolute_url", ""),
            text=html_to_text(j.get("content", "")), published_at=_iso(j.get("first_published") or j.get("updated_at")),
            location=loc, state=_state(loc), domain=company.get("domain")))
    return docs

def fetch_lever(f, company):
    slug = company["lever"]
    data = f.get(f"https://api.lever.co/v0/postings/{slug}", params={"mode": "json"}, source="lever")
    docs = []
    for j in data or []:
        cats = j.get("categories") or {}
        loc = cats.get("location")
        parts = [j.get("descriptionPlain", "")]
        for l in j.get("lists", []):
            parts.append(l.get("text", "") + "\n" + html_to_text(l.get("content", "")))
        parts.append(j.get("additionalPlain", ""))
        docs.append(Document(
            doc_id=f"lv:{slug}:{j['id']}", source="lever", source_type="job_posting",
            company=company["name"], title=j.get("text", ""), url=j.get("hostedUrl", ""),
            text="\n".join(parts), published_at=_iso(j.get("createdAt")), location=loc,
            state=_state(loc), domain=company.get("domain")))
    return docs

def fetch_ashby(f, company):
    slug = company["ashby"]
    data = f.get(f"https://api.ashbyhq.com/posting-api/job-board/{slug}", source="ashby")
    docs = []
    for j in (data or {}).get("jobs", []):
        loc = j.get("location")
        docs.append(Document(
            doc_id=f"ab:{slug}:{j['id']}", source="ashby", source_type="job_posting",
            company=company["name"], title=j.get("title", ""), url=j.get("jobUrl", ""),
            text=j.get("descriptionPlain") or html_to_text(j.get("descriptionHtml", "")),
            published_at=_iso(j.get("publishedAt")), location=loc, state=_state(loc), domain=company.get("domain")))
    return docs

FETCHERS = {"greenhouse": fetch_greenhouse, "lever": fetch_lever, "ashby": fetch_ashby}
