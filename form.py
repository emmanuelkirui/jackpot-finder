"""Team form, head-to-head and jackpot scoring from football-data.co.uk results."""
import csv, io, json
from datetime import date, datetime
from difflib import SequenceMatcher
from functools import lru_cache
from pathlib import Path
import requests
from discover import norm

DIV = {"Premier League": "E0", "Championship": "E1", "League One": "E2", "League Two": "E3",
       "Scottish Premiership": "SC0", "Scottish League One": "SC2", "Scottish League Two": "SC3",
       "La Liga": "SP1", "Segunda División": "SP2", "Ligue 1": "F1", "Ligue 2": "F2", "Primeira Liga": "P1",
       "premier-league": "E0", "la-liga": "SP1", "serie-a": "I1", "bundesliga": "D1", "ligue-1": "F1"}
ALIAS = {"manchester city": "Man City", "manchester united": "Man United", "nottingham": "Nott'm Forest",
         "wolverhampton": "Wolves", "bristol rovers": "Bristol Rvs", "queen of the south": "Queen of Sth",
         "peterborough": "Peterboro", "athletic club": "Ath Bilbao", "atletico": "Ath Madrid", "espanyol": "Espanol",
         "internazionale": "Inter", "paris saint germain": "Paris SG", "lyonnais": "Lyon", "brestois": "Brest",
         "rennais": "Rennes", "monchengladbach": "M'gladbach", "academico": "Academico Viseu"}

@lru_cache(maxsize=None)
def load(div):
    games = []
    for season in ("2526", "2627"):
        try:
            r = requests.get(f"https://www.football-data.co.uk/mmz4281/{season}/{div}.csv",
                             headers={"User-Agent": "JackpotFinder/1.0"}, timeout=30)
            r.raise_for_status()
        except requests.RequestException as error:
            print(div, season, error)
            continue
        for x in csv.DictReader(io.StringIO(r.content.decode("utf-8-sig", "replace"))):
            try:
                games.append((datetime.strptime(x["Date"], "%d/%m/%Y").date(), x["HomeTeam"], x["AwayTeam"],
                              int(x["FTHG"]), int(x["FTAG"])))
            except (KeyError, ValueError, TypeError):
                pass
    return sorted(games)

def find(name, teams):
    n = norm(name)
    for key, value in ALIAS.items():
        if key in n and value in teams:
            return value
    hits = [t for t in teams if f" {norm(t)} " in f" {n} " or f" {n} " in f" {norm(t)} "]
    if hits:
        return max(hits, key=len)
    score = lambda t: SequenceMatcher(None, n, norm(t)).ratio()
    best = max(teams, key=score, default=None)
    return best if best and score(best) >= 0.8 else None

def pair(home, away, league):
    games = load(DIV[league]) if league in DIV else []
    teams = {t for g in games for t in g[1:3]}
    h, a = find(home, teams), find(away, teams)
    return (games, h, a) if h and a and h != a else (games, None, None)

def recent(games, team):
    out = []
    for d, h, a, hg, ag in reversed(games):
        if team in (h, a) and len(out) < 5:
            us, them = (hg, ag) if team == h else (ag, hg)
            out.append({"r": "W" if us > them else "L" if them > us else "D", "s": f"{us}-{them}",
                        "v": a if team == h else h, "at": "H" if team == h else "A", "d": f"{d:%d %b}"})
    return out

def read(name, default):
    path = Path(f"data/{name}.json")
    return json.loads(path.read_text()) if path.exists() else default

def league_for(home, away):
    """Name the league when both teams play in it this season."""
    for name in list(DIV)[:12]:
        teams = {t for g in load(DIV[name]) if g[0] >= date(2026, 7, 1) for t in g[1:3]}
        h, a = find(home, teams), find(away, teams)
        if h and a and h != a:
            return name

def main():
    for n in ("slip", "mega"):
        card = read(n, None)
        if card and any("league" not in g for g in card["games"]):
            for g in card["games"]:
                g["league"] = g.get("league") or league_for(g["h"], g["a"])
            Path(f"data/{n}.json").write_text(json.dumps(card, ensure_ascii=False))
    cards = [g for n in ("slip", "mega") for g in read(n, {"games": []})["games"]]
    rows = [(g["h"], g["a"], g.get("league")) for g in cards]
    league_of = {(h, a): lg for h, a, lg in rows}
    out, missing = {}, []
    for i, (home, away, league) in enumerate(rows + [(m["home"], m["away"], m["league"]) for m in read("matches", {"matches": []})["matches"]]):
        games, h, a = pair(home, away, league)
        if h:
            h2h = [f"{d:%d %b %Y}: {x} {hg}-{ag} {y}" for d, x, y, hg, ag in reversed(games) if {x, y} == {h, a}][:3]
            out[f"{home}|{away}"] = {"h": recent(games, h), "a": recent(games, a), "h2h": h2h}
        elif i < len(rows):
            missing.append(f"{home} v {away}")
    Path("data/form.json").write_text(json.dumps({"updated": str(date.today()), "games": out, "missing": missing}, ensure_ascii=False))
    db = read("jackpots", {"editions": []})
    for ed in db["editions"]:  # score saved picks once results are in (90-minute score)
        for f in ed["fixtures"]:
            league = f.get("league") or league_of.get((f["home"], f["away"]))
            if league:
                f["league"] = league
            if f["result"] or not f["kickoff"]:
                continue
            games, h, a = pair(f["home"], f["away"], league)
            day = datetime.fromisoformat(f["kickoff"].replace("Z", "+00:00")).date()
            for d, x, y, hg, ag in games:
                if (x, y) == (h, a) and abs((d - day).days) <= 2:
                    f.update(score=f"{hg}-{ag}", result="1" if hg > ag else "2" if ag > hg else "X")
    Path("data/jackpots.json").write_text(json.dumps(db, indent=1, ensure_ascii=False))
    print(len(out), "matches with form; jackpot matches without:", missing)

if __name__ == "__main__":
    main()
