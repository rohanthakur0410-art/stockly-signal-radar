"""Company resolution (one record per company), staffing-agency handling and the configurable ICP filter."""
import re
from difflib import SequenceMatcher

SUFFIX = {"inc", "incorporated", "llc", "ltd", "limited", "corp", "corporation", "co", "company", "the", "holdings", "holding", "lp", "plc", "usa", "us"}
EXPAND = {"mfg": "manufacturing", "mfr": "manufacturer", "mfrs": "manufacturers", "intl": "international", "tech": "technologies", "technology": "technologies"}

def name_key(name):
    s = (name or "").lower().replace("&", " and ")
    s = re.sub(r"[^a-z0-9 ]+", " ", s)
    toks = [EXPAND.get(t, t) for t in s.split() if t not in SUFFIX]
    return " ".join(toks)

def same_company(k1, k2):
    if k1 == k2: return True
    if not k1 or not k2: return False
    if k1.split()[0] != k2.split()[0]: return False
    return SequenceMatcher(None, k1, k2).ratio() >= 0.9 or k1.startswith(k2 + " ") or k2.startswith(k1 + " ")

def is_staffing(name, regex):
    return bool(re.search(regex, name or "", re.I))

CLIENT_RE = re.compile(r"(?:on behalf of|our client,?|client:|hiring for)\s+(?:is\s+)?([A-Z][A-Za-z0-9&.\- ]{2,40}?)(?:[,.;\n]| is | has | in )")

def real_employer(text):
    m = CLIENT_RE.search(text or "")
    return m.group(1).strip() if m else None

class Resolver:
    def __init__(self, settings):
        self.s = settings
        self.companies = []   # list of dict records

    def resolve(self, name, **attrs):
        k = name_key(name)
        for c in self.companies:
            if same_company(c["key"], k):
                for a, v in attrs.items():
                    if v and not c.get(a): c[a] = v
                if name not in c["aliases"]: c["aliases"].append(name)
                return c
        c = {"key": k, "name": name, "aliases": [name], "docs": [], "matches": []}
        c.update({a: v for a, v in attrs.items() if v})
        self.companies.append(c)
        return c

    def icp_check(self, c):
        """Return (ok, reasons). Unknown size is kept and flagged when keep_unknown_size is true."""
        icp = self.s["icp"]
        reasons = []
        naics = c.get("naics")
        sic = c.get("sic")
        if naics:
            if not any(str(naics).startswith(p) for p in icp["naics_prefixes"]):
                return False, [f"NAICS {naics} outside manufacturing"]
        elif sic:
            if not any(lo <= int(sic) <= hi for lo, hi in icp["sic_ranges"]):
                return False, [f"SIC {sic} outside manufacturing"]
            if any(lo <= int(sic) <= hi for lo, hi in icp.get("sic_exclude", [])):
                return False, [f"SIC {sic} excluded by ICP (pharma/biotech)"]
        else:
            return False, ["industry unknown"]
        st = c.get("state")
        if icp["countries"] == ["US"] and st and st not in US_STATES:
            return False, [f"outside US ({st})"]
        emp = c.get("employees")
        if emp is None:
            if not icp["keep_unknown_size"]: return False, ["size unknown"]
            reasons.append("size unknown")
        elif not (icp["employees_min"] <= emp <= icp["employees_max"]):
            return False, [f"{emp} employees outside range"]
        return True, reasons

US_STATES = set("AL AK AZ AR CA CO CT DE FL GA HI ID IL IN IA KS KY LA ME MD MA MI MN MS MO MT NE NV NH NJ NM NY NC ND OH OK OR PA RI SC SD TN TX UT VT VA WA WV WI WY DC".split())
