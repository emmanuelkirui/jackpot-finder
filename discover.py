"""Find SportPesa jackpot lists, verify matches, keep history. Never invents fixtures."""
import csv, hashlib, json, os, re, time, unicodedata
from datetime import datetime, timedelta, timezone
from difflib import SequenceMatcher
from pathlib import Path
from urllib.parse import urlparse
from urllib.robotparser import RobotFileParser

import requests
from bs4 import BeautifulSoup

SIZES = {17: "mega", 13: "midweek"}
EAT = timezone(timedelta(hours=3))
DB = Path("data/jackpots.json")
UA = "JackpotDiscovery/1.0"
# UNCONFIRMED guess for Kenya. Check it, or set SPORTPESA_FEED. Never use another country's feed.
OFFICIAL = os.getenv("SPORTPESA_FEED") or "https://jackpot-offer-api.ke.sportpesa.com/api/jackpots/active"
LINE = re.compile(
    r"^(?:\d{1,2}[.):]?\s+)?(.{2,35}?)\s+(?:vs?\.?)\s+(.{2,35}?)"
    r"(?=\s*(?:$|\||\(|,| - | – |\s(?:Mon|Tue|Wed|Thu|Fri|Sat|Sun)|\s\d{1,2}[/:]))", re.I)

def now():
    return datetime.now(EAT)

def stamp():
    return now().isoformat(timespec="seconds")

def when(value):
    try:
        d = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        return d.astimezone(EAT) if d.tzinfo else d.replace(tzinfo=EAT)
    except ValueError:
        return None

def allowed(url):
    p = urlparse(url)
    try:
        r = requests.get(f"{p.scheme}://{p.netloc}/robots.txt", headers={"User-Agent": UA}, timeout=15)
    except requests.RequestException:
        return False
    if r.status_code in (401, 403) or r.status_code >= 500:
        return False
    rules = RobotFileParser()
    rules.parse(r.text.splitlines() if r.ok else [])
    return rules.can_fetch(UA, url)

def get(url, check=True, headers=None, **kw):
    if check and not allowed(url):
        raise RuntimeError(f"unreachable or disallowed by robots.txt: {url}")
    for attempt in range(3):
        try:
            r = requests.get(url, headers={"User-Agent": UA, **(headers or {})}, timeout=25, **kw)
            r.raise_for_status()
            return r
        except requests.RequestException:
            if attempt == 2:
                raise
            time.sleep(3 * (attempt + 1))

def norm(name):
    s = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode().lower()
    return " ".join(w for w in re.findall(r"[a-z0-9]+", s) if w not in {"fc", "cf", "sc", "ac", "afc", "fk", "sk"})

def same(a, b):
    a, b = norm(a), norm(b)
    only_a, only_b = set(a.split()) - set(b.split()), set(b.split()) - set(a.split())
    if only_a and only_b and set(a.split()) & set(b.split()):  # e.g. Manchester City / United
        a, b = " ".join(sorted(only_a)), " ".join(sorted(only_b))
    return SequenceMatcher(None, a, b).ratio() >= 0.8 or (min(len(a), len(b)) >= 5 and (a in b or b in a))

def fixture(home, away, kickoff="", competition=""):
    return {"home": str(home or "").strip(), "away": str(away or "").strip(), "kickoff": str(kickoff or ""),
            "competition": str(competition or ""), "verified": False, "result": None, "score": None}

def valid(items):
    pairs = {(norm(f["home"]), norm(f["away"])) for f in items}
    return len(items) in SIZES and len(pairs) == len(items) and all(h and a for h, a in pairs)

def edition(items, url, tier):
    kind = SIZES[len(items)]
    key = "|".join(f"{norm(f['home'])}-{norm(f['away'])}" for f in items) + items[0]["kickoff"][:10]
    return {"id": f"{kind}-{hashlib.sha1(key.encode()).hexdigest()[:10]}", "type": kind, "tier": tier,
            "sources": [{"url": url, "at": stamp()}], "discovered": stamp(), "updated": stamp(),
            "fixtures": items, "predictions": None}

# Source 1: official feed. Field names are unconfirmed, so several are tried.
def pick(item, *keys):
    for k in keys:
        v = item.get(k)
        v = v.get("name") if isinstance(v, dict) else v
        if v:
            return v
    return ""

def fixture_lists(node):
    if isinstance(node, list) and len(node) in SIZES and all(isinstance(x, dict) for x in node):
        yield node
    for child in node.values() if isinstance(node, dict) else node if isinstance(node, list) else []:
        yield from fixture_lists(child)

def official():
    for rows in fixture_lists(get(OFFICIAL).json()):
        items = [fixture(pick(r, "competitorHome", "homeTeam", "home"), pick(r, "competitorAway", "awayTeam", "away"),
                         pick(r, "kickoffTimeUtc", "kickoffTime", "startTime", "date"),
                         pick(r, "tournamentName", "competition", "league")) for r in rows]
        if valid(items):
            yield edition(items, OFFICIAL, "official")

# Source 2: web search, then one complete list from one page.
def from_page(url):
    soup = BeautifulSoup(get(url).text, "html.parser")
    rows = [" ".join(tr.stripped_strings) for tr in soup.find_all("tr")]
    for lines in (rows, soup.get_text("\n").split("\n")):
        items = [fixture(*m.groups()) for line in lines if (m := LINE.match(line.strip()))]
        if valid(items):
            return items

def web():
    key = os.getenv("BRAVE_API_KEY")
    if not key:
        raise RuntimeError("BRAVE_API_KEY not set")
    seen = set()
    for name in ("Mega", "Midweek"):
        query = f"SportPesa Kenya {name} Jackpot fixtures {now():%d %B %Y}"
        r = get("https://api.search.brave.com/res/v1/web/search", check=False,
                params={"q": query, "count": 10, "freshness": "pw"}, headers={"X-Subscription-Token": key})
        for hit in r.json().get("web", {}).get("results", []):
            url = hit["url"]
            if url in seen:
                continue
            seen.add(url)
            try:
                if items := from_page(url):
                    yield edition(items, url, "search")
            except Exception as error:
                print("skip", url, error)

# Source 3: CSV files in import/ (columns: home,away,kickoff,competition)
def manual():
    for path in Path("import").glob("*.csv"):
        with path.open(encoding="utf-8-sig") as handle:
            items = [fixture(r.get("home"), r.get("away"), r.get("kickoff"), r.get("competition"))
                     for r in csv.DictReader(handle)]
        if valid(items):
            yield edition(items, path.as_posix(), "manual")
        else:
            print("rejected (needs 13 or 17 unique matches):", path)

# Independent check and results (API-Football)
days_cache = {}

def provider(day):
    key = os.getenv("APIFOOTBALL_KEY")
    if not key:
        return []
    if day not in days_cache:
        try:
            data = get("https://v3.football.api-sports.io/fixtures", check=False,
                       params={"date": day, "timezone": "Africa/Nairobi"}, headers={"x-apisports-key": key}).json()
            if data.get("errors"):
                print("fixture provider:", data["errors"])
            days_cache[day] = data.get("response", [])
        except Exception as error:
            print("fixture provider:", error)
            days_cache[day] = []
    return days_cache[day]

def verify(ed):
    for f in ed["fixtures"]:
        k = when(f["kickoff"])
        if f["result"] or (k and k < now() - timedelta(days=14)):
            continue
        for day in [k.date()] if k else [now().date() + timedelta(i) for i in range(8)]:
            m = next((m for m in provider(str(day)) if same(f["home"], m["teams"]["home"]["name"])
                      and same(f["away"], m["teams"]["away"]["name"])), None)
            if not m:
                continue
            f.update(verified=True, kickoff=m["fixture"]["date"], competition=f["competition"] or m["league"]["name"])
            full = m["score"]["fulltime"]  # 90-minute score, not extra time
            if m["fixture"]["status"]["short"] in ("FT", "AET", "PEN") and full["home"] is not None:
                h, a = full["home"], full["away"]
                f.update(score=f"{h}-{a}", result="1" if h > a else "2" if a > h else "X")
            break

def upsert(db, new):
    for old in db["editions"]:
        a, b = when(old["fixtures"][0]["kickoff"]), when(new["fixtures"][0]["kickoff"])
        if old["type"] != new["type"] or (a and b and abs((a - b).days) > 5):
            continue
        if all(same(x["home"], y["home"]) and same(x["away"], y["away"])
               for x, y in zip(old["fixtures"], new["fixtures"])):
            if new["sources"][0]["url"] not in [s["url"] for s in old["sources"]]:
                old["sources"] += new["sources"]
            if new["tier"] == "official":
                old["tier"] = "official"
            old["updated"] = stamp()
            return
    db["editions"].append(new)

def predict(ed):
    """Hook for your engine: predictor.predict(fixtures) -> ['1', 'X', '1X', ...]. Saved once, pre-kickoff."""
    starts = [when(f["kickoff"]) for f in ed["fixtures"]]
    if ed["predictions"] or not Path("predictor.py").exists() or not all(starts) or min(starts) <= now():
        return
    try:
        from predictor import predict as run
        picks = run(ed["fixtures"])
        if len(picks) == len(ed["fixtures"]):
            ed["predictions"] = {"made": stamp(), "picks": picks}
    except Exception as error:
        print("predictor:", error)

def main():
    db = json.loads(DB.read_text()) if DB.exists() else {"editions": []}
    log, found = [], []
    for name, source in (("Official feed", official), ("Web search", web), ("CSV import", manual)):
        try:
            items = list(source())
            found += items
            log.append(f"{name}: {len(items)} complete list(s)")
        except Exception as error:
            log.append(f"{name}: failed ({error})")
    for new in found:
        if new["tier"] == "search" and os.getenv("APIFOOTBALL_KEY"):
            verify(new)
            # No upcoming match found, or already played: likely an old or misread list
            if not any(f["verified"] for f in new["fixtures"]) or any(f["result"] for f in new["fixtures"]):
                continue
        upsert(db, new)
    for ed in db["editions"]:
        verify(ed)
        predict(ed)
    db.update(last_run=stamp(), log=log)
    if found:
        db["last_success"] = stamp()
    DB.parent.mkdir(exist_ok=True)
    DB.write_text(json.dumps(db, indent=1, ensure_ascii=False))
    print("\n".join(log))

if __name__ == "__main__":
    main()
