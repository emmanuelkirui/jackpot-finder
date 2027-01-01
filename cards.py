"""Shared pick rules, and an automatic loader for new jackpot cards (Twiga fixtures and SportPesa odds)."""
import json, re
from datetime import datetime, timedelta
from pathlib import Path
from bs4 import BeautifulSoup
from discover import get, EAT, norm
from predictor import match

K = "1X2"

def build(rows):
    """rows: (home, away, time, odds, tips). Each source is one vote; a double is split."""
    games, order = [], []
    for i, (h, a, t, odds, tips) in enumerate(rows, 1):
        try:
            model = match(h, a)
        except Exception:
            model = None
        score = dict.fromkeys(K, 0.0)
        low = sorted(odds)
        fav = K[odds.index(low[0])] if low[0] < low[1] else None
        votes = [*tips.values(), fav, model and model["top"]]
        for v in filter(None, votes):
            for k in v:
                score[k] += 1 / len(v)
        prob = {k: (1 / odds[i]) / sum(1 / o for o in odds) for i, k in enumerate(K)}
        pick, second = sorted(K, key=lambda k: (-prob[k], -score[k]))[:2]
        agree = fav == pick and all(v == pick for v in filter(None, votes))
        order.append((-(prob[pick] + prob[second]) / prob[pick], i))
        shown = dict(tips)
        if model:
            shown["Our model"] = model["top"]
        games.append({"h": h, "a": a, "t": t, "odds": odds, "tips": shown, "pick": pick, "second": second, "agree": agree})
    return games, draws(games)

def draws(games):
    """Play about as many draws as the odds lead us to expect; return the order for double chances."""
    P = [{k: (1 / g["odds"][i]) / sum(1 / o for o in g["odds"]) for i, k in enumerate(K)} for g in games]
    likely = sorted(range(len(games)), reverse=True, key=lambda i: (
        any(v == "X" for v in games[i]["tips"].values()), P[i]["X"] / max(P[i]["1"], P[i]["2"])))
    for i in likely[:round(sum(x["X"] for x in P))]:
        g = games[i]
        if g["pick"] != "X":
            g.update(pick="X", second=g["pick"], agree=False)
    return sorted(range(1, len(games) + 1), key=lambda n: -(P[n-1][games[n-1]["pick"]] + P[n-1][games[n-1]["second"]]) / P[n-1][games[n-1]["pick"]])

def card(title, prize, closes, sources, rows, note=""):
    games, order = build(rows)
    return {"title": title, "prize": prize, "closes": closes, "checked": f"{datetime.now(EAT):%d %b %Y}",
            "sources": sources, "note": note, "games": games, "doubleOrder": order}

def parse(html, size):
    """Read a numbered coupon from the page's text, whatever tags it uses."""
    soup = BeautifulSoup(html, "html.parser")
    for tag in soup(["script", "style"]):
        tag.decompose()
    x = [part for s in soup.stripped_strings for part in re.split(r"\s+(vs)\s+", s) if part]
    rows = {}
    for v in range(1, len(x) - 1):
        if x[v].lower() != "vs":
            continue
        before = x[max(v - 9, 0):v - 1]
        when = re.findall(r"(\d{1,2} [A-Z][a-z]{2})\D*?(\d\d:\d\d)", " ".join(before))
        odds = [float(t) for t in re.findall(r"\d+\.\d\d", " ".join(x[v + 2:v + 12]))][:3]
        if not when or len(odds) != 3:
            continue
        num = next((int(t.rstrip(".")) for t in reversed(before) if re.fullmatch(r"\d{1,2}\.?", t)), len(rows) + 1)
        now = datetime.now(EAT)
        d = datetime.strptime(f"{when[-1][0]} {now.year} {when[-1][1]}", "%d %b %Y %H:%M").replace(tzinfo=EAT)
        if d < now - timedelta(days=30):
            d = d.replace(year=d.year + 1)
        rows.setdefault(num, (x[v - 1], x[v + 1], d, odds))
    if any(n not in rows for n in range(1, size + 1)):
        i = next((i for i, t in enumerate(x) if t.lower() == "vs"), 0)
        raise ValueError(f"read {len(rows)} of {size}; {len(x)} text pieces; sample {x[max(i - 6, 0):i + 34]}")
    text = soup.get_text(" ", strip=True)
    prize = re.search(r"(?:KES|KSh)\.? ?[\d,]{6,}", text)
    return [rows[n] for n in range(1, size + 1)], prize[0] if prize else ""

def read(kind, size):
    url = f"https://twiga.ke/sportpesa-{kind}-jackpot-prediction/"
    rows, prize = parse(get(url).text, size)
    new = card(f"{kind.title()} Jackpot", prize, min(r[2] for r in rows).isoformat(), {"Twiga Tips (fixtures and odds)": url},
               [(h, a, f"{d:%a %H:%M}", odds, {}) for h, a, d, odds in rows],
               "Loaded automatically: SportPesa odds and our model only, no tipster comparison yet.")
    for g, r in zip(new["games"], rows):
        g["kickoff"] = r[2].isoformat()
    return new

def remember(kind, new):
    """Save the picks before kick-off so History can score them."""
    path = Path("data/jackpots.json")
    db = json.loads(path.read_text()) if path.exists() else {"editions": []}
    key, at = f"{kind}-{new['closes'][:10]}", datetime.now(EAT).isoformat(timespec="seconds")
    if any(e["id"] == key for e in db["editions"]):
        return
    fixtures = [{"home": g["h"], "away": g["a"], "kickoff": g["kickoff"], "competition": "", "verified": False,
                 "result": None, "score": None} for g in new["games"]]
    db["editions"].append({"id": key, "type": kind, "tier": "auto", "discovered": at, "updated": at, "fixtures": fixtures,
                           "sources": [{"url": u, "at": at} for u in new["sources"].values()],
                           "predictions": {"made": at, "picks": [g["pick"] for g in new["games"]]}})
    path.write_text(json.dumps(db, indent=1, ensure_ascii=False))

def refresh(old, new):
    """Same card: take the latest odds, redo the picks and keep a note of what moved."""
    words = lambda g: set(norm(g["h"] + " " + g["a"]).split())
    if len(old["games"]) != len(new["games"]) or not all(words(o) & words(n) for o, n in zip(old["games"], new["games"])):
        return None
    rows = [(o["h"], o["a"], o["t"], n["odds"], {k: v for k, v in o["tips"].items() if k != "Our model"})
            for o, n in zip(old["games"], new["games"])]
    games, order = build(rows)
    merged = [{**o, **g, "open": o.get("open", o["odds"]), "first": o.get("first", o["pick"])} for o, g in zip(old["games"], games)]
    for o, g in zip(old["games"], merged):
        if "base" in o:  # statpicks.py decides these picks
            g.update(pick=o["pick"], second=o["second"])
    moved = sum(o["odds"] != g["odds"] for o, g in zip(old["games"], merged))
    old.update(games=merged, doubleOrder=order, checked=f"{datetime.now(EAT):%d %b %Y, %H:%M} EAT")
    return moved

def main():
    status = {}
    for kind, size, name in (("midweek", 13, "slip"), ("mega", 17, "mega")):
        path = Path(f"data/{name}.json")
        try:
            new = read(kind, size)
            old = json.loads(path.read_text()) if path.exists() else None
            closes = datetime.fromisoformat(new["closes"])
            replace = closes > datetime.now(EAT) and (not old or closes > datetime.fromisoformat(old["closes"]) + timedelta(hours=24))
            if replace:
                path.write_text(json.dumps(new, ensure_ascii=False))
                remember(kind, new)
            moved = None
            if not replace and old and datetime.fromisoformat(old["closes"]) > datetime.now(EAT):
                moved = refresh(old, new)
                if moved is not None:
                    path.write_text(json.dumps(old, ensure_ascii=False))
            first, last = new["games"][0], new["games"][-1]
            status[kind] = (f"read {size}: {first['h']} v {first['a']} ... {last['h']} v {last['a']}, closes {new['closes']}; "
                            + ("NEW card loaded" if replace else "current card kept" if moved is None else f"odds refreshed, {moved} prices moved"))
        except Exception as error:
            status[kind] = f"failed: {error}"[:700]
    Path("data/auto_status.json").write_text(json.dumps(status, ensure_ascii=False))
    print(status)

if __name__ == "__main__":
    main()
