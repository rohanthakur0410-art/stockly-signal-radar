from dataclasses import dataclass, field, asdict
from typing import Optional

@dataclass
class Document:
    doc_id: str
    source: str            # greenhouse | lever | ashby | sec_edgar
    source_type: str       # job_posting | sec_filing
    company: str
    title: str
    url: str
    text: str
    published_at: Optional[str] = None   # ISO date
    location: Optional[str] = None
    state: Optional[str] = None
    domain: Optional[str] = None
    sic: Optional[str] = None
    naics_hint: Optional[str] = None
    employees: Optional[int] = None
    meta: dict = field(default_factory=dict)

@dataclass
class Match:
    signal_id: str
    match_type: str        # direct | indirect
    evidence_quote: str
    confidence: float
    reason: str
    method: str            # keyword | pattern | llm | posting_pattern
    doc_id: str = ""
    company: str = ""
    source: str = ""
    source_type: str = ""
    source_url: str = ""
    published_at: Optional[str] = None

    def to_dict(self):
        return asdict(self)
