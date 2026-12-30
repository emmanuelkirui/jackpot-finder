"""Shared pick rules, and an automatic loader for new jackpot cards (Twiga fixtures and SportPesa odds)."""
import json, re
from datetime import datetime, timedelta
from pathlib import Path
from bs4 import BeautifulSoup
from discover import get, EAT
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
        pick, second = sorted(K, key=lambda k: (-score[k], odds[K.index(k)]))[:2]
        agree = fav == pick and all(v == pick for v in filter(None, votes))
        order.append((agree, score[pick] / sum(score.values()), low[1] - low[0], i))
        shown = dict(tips)
        if model:
            shown["Our model"] = model["top"]
        games.append({"h": h, "a": a, "t": t, "odds": odds, "tips": shown, "pick": pick, "second": second, "agree": agree})
    return games, [o[-1] for o in sorted(order)]

def card(title, prize, closes, sources, rows, note=""):
    games, order = build(rows)
    return {"title": title, "prize": prize, "closes": closes, "checked": f"{datetime.now(EAT):%d %b %Y}",
            "sources": sources, "note": note, "games": games, "doubleOrder": order}

def read(kind, size):
    url = f"https://twiga.ke/sportpesa-{kind}-jackpot-prediction/"
    soup = BeautifulSoup(get(url).text, "html.parser")
    rows, first = [], None
    for li in soup.find_all("li"):
        x = list(li.stripped_strings)
        if "vs" not in x:
            continue
        text, v = " ".join(x), x.index("vs")
        when = re.search(r"(\d{1,2} \w{3}) (\d\d:\d\d)", text)
        odds = [float(s) for s in x[v:] if re.fullmatch(r"\d+\.\d\d", s)][:3]
        if not when or len(odds) != 3:
            continue
        now = datetime.now(EAT)
        d = datetime.strptime(f"{when[1]} {now.year} {when[2]}", "%d %b %Y %H:%M").replace(tzinfo=EAT)
        if d < now - timedelta(days=30):
            d = d.replace(year=d.year + 1)
        first = first or d
        rows.append((x[v - 1], x[v + 1], f"{d:%a %d %b %H:%M}", odds, {}))
    prize = re.search(r"Jackpot prize (KES [\d,]+)", soup.get_text(" ", strip=True))
    if len(rows) != size:
        raise ValueError(f"read {len(rows)} of {size} matches")
    return card(f"{kind.title()} Jackpot", prize[1] if prize else "", first.isoformat(), {"Twiga Tips (fixtures and odds)": url},
                rows, "Loaded automatically: SportPesa odds and our model only, no tipster comparison yet.")

def main():
    status = {}
    for kind, size, name in (("midweek", 13, "slip"), ("mega", 17, "mega")):
        path = Path(f"data/{name}.json")
        try:
            new = read(kind, size)
            old = json.loads(path.read_text()) if path.exists() else None
            same = old and datetime.fromisoformat(old["closes"]) >= datetime.fromisoformat(new["closes"])
            if not same and datetime.fromisoformat(new["closes"]) > datetime.now(EAT):
                path.write_text(json.dumps(new, ensure_ascii=False))
            status[kind] = f"read {size} matches, " + ("same card kept" if same else "checked")
        except Exception as error:
            status[kind] = f"failed: {error}"
    Path("data/auto_status.json").write_text(json.dumps(status))
    print(status)

if __name__ == "__main__":
    main()
