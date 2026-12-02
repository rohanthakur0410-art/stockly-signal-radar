import hashlib, json, re, time, html, threading
from urllib.parse import urlparse
from urllib import robotparser
import requests
from ..config import CACHE_DIR

TAG_BREAKS = re.compile(r"(?i)</(p|div|li|ul|ol|h[1-6]|tr)>|<br\s*/?>|<li[^>]*>")
TAG = re.compile(r"<[^>]+>")

def html_to_text(raw: str) -> str:
    """HTML (possibly entity-escaped) -> plain text with line breaks kept between blocks."""
    s = html.unescape(raw or "")
    s = TAG_BREAKS.sub("\n", s)
    s = TAG.sub(" ", s)
    s = html.unescape(s)
    s = re.sub(r"[ \t\r\f\v\u00a0]+", " ", s)
    s = re.sub(r"\n\s*\n+", "\n", s)
    return s.strip()

class Fetcher:
    """HTTP with on-disk cache (so a run can be reproduced), retries and logging. Public endpoints only."""
    def __init__(self, runlog, user_agent="SignalRadar/1.0", use_cache=True, min_interval=0.0):
        self.log = runlog
        self.ua = user_agent
        self.use_cache = use_cache
        self.min_interval = min_interval
        self._last = {}
        self._robots = {}
        self._lock = threading.Lock()

    def _robots_for(self, url):
        """robots.txt per host. Disallowed paths are skipped. A missing robots.txt (404/401) means no rules published."""
        host = urlparse(url).scheme + "://" + urlparse(url).netloc
        if host not in self._robots:
            rp = robotparser.RobotFileParser()
            try:
                r = requests.get(host + "/robots.txt", headers={"User-Agent": self.ua}, timeout=15)
                rp.parse(r.text.splitlines() if r.status_code == 200 and "<html" not in r.text[:200].lower() else [])
            except Exception:
                rp.parse([])
            self._robots[host] = rp
            delay = rp.crawl_delay(self.ua)
            self.log.info(f"robots.txt checked for {host}" + (f" (crawl-delay {delay}s)" if delay else ""))
        return self._robots[host]

    def _path(self, key):
        return CACHE_DIR / (hashlib.sha1(key.encode()).hexdigest() + ".json")

    def get(self, url, params=None, as_text=False, retries=3, source="http"):
        key = url + "?" + json.dumps(params, sort_keys=True) if params else url
        p = self._path(key)
        if self.use_cache and p.exists():
            self.log.count(f"{source}.cache_hits")
            blob = json.loads(p.read_text())
            return blob["body"]
        rp = self._robots_for(url)
        if not rp.can_fetch(self.ua, url):
            self.log.warn(f"{source}: blocked by robots.txt, skipped", url=url)
            self.log.count(f"{source}.robots_skipped")
            return None
        host = urlparse(url).netloc
        gap = max(self.min_interval, rp.crawl_delay(self.ua) or 0)
        for attempt in range(1, retries + 1):
            with self._lock:
                wait = gap - (time.time() - self._last.get(host, 0))
                self._last[host] = time.time() + max(wait, 0)
            if wait > 0: time.sleep(wait)
            try:
                r = requests.get(url, params=params, headers={"User-Agent": self.ua, "Accept": "*/*"}, timeout=30)
                self.log.count(f"{source}.requests")
                if r.status_code in (403, 404):
                    self.log.warn(f"{source} HTTP {r.status_code}, not retrying", url=url)
                    return None
                if r.status_code in (429, 500, 502, 503, 504):
                    raise requests.HTTPError(f"status {r.status_code}")
                r.raise_for_status()
                body = r.text if as_text else r.json()
                p.write_text(json.dumps({"url": key, "fetched_at": time.time(), "body": body}))
                return body
            except Exception as e:
                self.log.warn(f"{source} request failed (attempt {attempt}/{retries}): {type(e).__name__}", url=url)
                self.log.count(f"{source}.retries")
                time.sleep(1.5 * attempt)
        self.log.error(f"{source} gave up", url=url)
        return None
