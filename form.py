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

EXTRA = {}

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
                EXTRA[games[-1][:2]] = x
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
                        "v": a if team == h else h, "at": "H" if team == h else "A", "d": f"{d:%d %b %Y}"})
    return out

def stats(games, team):
    """Last five league games: goals, cards, corners and shots on target."""
    rows = [g for g in reversed(games) if team in g[1:3]][:5]
    def mean(col):
        values = []
        for d, h, *_ in rows:
            try:
                values.append(int(EXTRA[(d, h)][("H" if team == h else "A") + col]))
            except (KeyError, ValueError, TypeError):
                pass
        return (round(sum(values) / len(values), 1), sum(values), values[0]) if values else (None, None, 0)
    goals = [(hg, ag) if team == h else (ag, hg) for _, h, _, hg, ag in rows]
    red = mean("R")
    return {"gf": round(sum(a for a, _ in goals) / len(goals), 1), "ga": round(sum(b for _, b in goals) / len(goals), 1),
            "y": mean("Y")[0], "r": red[1], "redlast": red[2] > 0, "c": mean("C")[0], "t": mean("ST")[0],
            "o": sum(a + b > 2 for a, b in goals), "b": sum(a > 0 and b > 0 for a, b in goals)}

FPL = {"manchester united": "Man Utd", "manchester city": "Man City", "tottenham": "Spurs",
       "nottingham": "Nott'm Forest", "wolverhampton": "Wolves"}

def injuries():
    """Premier League injuries, doubts and bans from the official Fantasy Premier League feed."""
    try:
        j = requests.get("https://fantasy.premierleague.com/api/bootstrap-static/",
                         headers={"User-Agent": "Mozilla/5.0 JackpotFinder"}, timeout=30).json()
        names = {t["id"]: t["name"] for t in j["teams"]}
        out = {n: [] for n in names.values()}
        for p in j["elements"]:
            if p["status"] in ("i", "d", "s"):
                out[names[p["team"]]].append({"p": p["web_name"], "s": p["status"], "n": p["news"]})
        return out
    except Exception as error:
        print("injuries:", error)
        return {}

def fpl_team(name, teams):
    for key, value in FPL.items():
        if key in norm(name) and value in teams:
            return value
    return find(name, teams) if teams else None

DERBIES = [{"Arsenal", "Tottenham"}, {"Liverpool", "Everton"}, {"Man City", "Man United"}, {"Newcastle", "Sunderland"},
           {"Barcelona", "Real Madrid"}, {"Real Madrid", "Ath Madrid"}, {"Sevilla", "Betis"}, {"Inter", "Milan"}, {"Roma", "Lazio"},
           {"Celtic", "Rangers"}, {"Hearts", "Hibernian"}, {"Granada", "Almeria"}]

def standing(games, team, before):
    """League position this season from results before a date (points deductions are not known)."""
    table = {}
    for day, h, a, hg, ag in games:
        if date(2026, 7, 1) <= day < before:
            for side, gf, ga in ((h, hg, ag), (a, ag, hg)):
                row = table.setdefault(side, [0, 0, 0])
                row[0] += 3 if gf > ga else 1 if gf == ga else 0
                row[1] += gf - ga
                row[2] += 1
    if team not in table:
        return {}
    order = sorted(table, key=lambda t: (-table[t][0], -table[t][1], t))
    pos, n = order.index(team) + 1, len(order)
    edge = max(3, round(n * 0.22))
    zone = "Near the top" if pos <= edge else "Near the bottom" if pos > n - edge else "Mid-table"
    return {"pos": pos, "of": n, "played": table[team][2], "zone": zone}

def motive(games, team):
    mine = [g for g in reversed(games) if team in g[1:3]]
    results = ["D" if hg == ag else "W" if (hg > ag) == (team == h) else "L" for _, h, _, hg, ag in mine]
    unbeaten = next((i for i, r in enumerate(results) if r == "L"), len(results))
    winless = next((i for i, r in enumerate(results) if r == "W"), len(results))
    streak = f"{unbeaten} unbeaten" if unbeaten >= 3 else f"{winless} without a win" if winless >= 3 else ""
    return {**standing(games, team, date.max), "streak": streak, "last": str(mine[0][0]) if mine else None}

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
    news = injuries()
    for i, (home, away, league) in enumerate(rows + [(m["home"], m["away"], m["league"]) for m in read("matches", {"matches": []})["matches"]]):
        games, h, a = pair(home, away, league)
        if h:
            h2h = [f"{d:%d %b %Y}: {x} {hg}-{ag} {y}" for d, x, y, hg, ag in reversed(games) if {x, y} == {h, a}][:3]
            out[f"{home}|{away}"] = {"h": recent(games, h), "a": recent(games, a), "h2h": h2h,
                                     "hs": stats(games, h), "as": stats(games, a),
                                     "m": {"h": motive(games, h), "a": motive(games, a), "derby": {h, a} in DERBIES}}
            th, ta = fpl_team(home, news), fpl_team(away, news)
            if league in ("Premier League", "premier-league") and th and ta:
                out[f"{home}|{away}"]["news"] = {"h": news[th], "a": news[ta]}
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
