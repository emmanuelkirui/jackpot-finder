"""1/X/2 predictions from recent league results (Poisson model).
python predictor.py                    -> next 8 days, saved to data/matches.json
python predictor.py "Arsenal" "Fulham" -> one match
python predictor.py backtest           -> honest accuracy on this season"""
import csv, io, json, math, sys
from datetime import date, timedelta
from functools import lru_cache
from pathlib import Path
import requests
from discover import norm

STATS = "https://raw.githubusercontent.com/datasets/football-datasets/main/datasets/{}/season-{}.csv"
SCHEDULE = "https://raw.githubusercontent.com/openfootball/football.json/master/2026-27/{}.json"
LEAGUES = {"premier-league": "en.1", "la-liga": "es.1", "serie-a": "it.1", "bundesliga": "de.1", "ligue-1": "fr.1"}
SEASONS = ("2526", "2627")  # update every August, with SCHEDULE
ALIAS = {"manchester city": "Man City", "manchester united": "Man United", "nottingham": "Nott'm Forest",
         "wolverhampton": "Wolves", "athletic club": "Ath Bilbao", "atletico": "Ath Madrid", "espanyol": "Espanol",
         "internazionale": "Inter", "paris saint germain": "Paris SG", "lyonnais": "Lyon", "brestois": "Brest", "rennais": "Rennes"}

@lru_cache(maxsize=None)
def results(league):
    if league not in LEAGUES:
        from form import load
        return tuple(load(league))
    games = []
    for season in SEASONS:
        r = requests.get(STATS.format(league, season), timeout=30)
        r.raise_for_status()
        games += [(date.fromisoformat(x["Date"]), x["HomeTeam"], x["AwayTeam"], int(x["FTHG"]), int(x["FTAG"]))
                  for x in csv.DictReader(io.StringIO(r.text)) if x["FTHG"] and x["FTAG"]]
    return tuple(sorted(games))

@lru_cache(maxsize=None)
def fit(league, on):
    games = [g for g in results(league) if g[0] < on]
    w = [0.5 ** ((on - g[0]).days / 180) for g in games]
    home, away = (sum(x * g[i] for x, g in zip(w, games)) / sum(w) for i in (3, 4))
    teams = {t for g in games for t in g[1:3]}
    attack, defence = dict.fromkeys(teams, 1.0), dict.fromkeys(teams, 1.0)
    for _ in range(15):
        # starting every total at 4 goals pulls teams with little data toward average
        gf, egf, ga, ega = (dict.fromkeys(teams, 4.0) for _ in range(4))
        for x, (_, h, a, hg, ag) in zip(w, games):
            for t, o, scored, let_in, mine, theirs in ((h, a, hg, ag, home, away), (a, h, ag, hg, away, home)):
                gf[t] += x * scored
                egf[t] += x * mine * defence[o]
                ga[t] += x * let_in
                ega[t] += x * theirs * attack[o]
        attack = {t: gf[t] / egf[t] for t in teams}
        defence = {t: ga[t] / ega[t] for t in teams}
    return home, away, attack, defence

def forecast(model, h, a):
    home, away, attack, defence = model
    goals = lambda m: [math.exp(-m) * m ** k / math.factorial(k) for k in range(11)]
    p = {"1": 0, "X": 0, "2": 0}
    over = both = 0
    for i, x in enumerate(goals(home * attack[h] * defence[a])):
        for j, y in enumerate(goals(away * attack[a] * defence[h])):
            p["1" if i > j else "2" if j > i else "X"] += x * y
            over += x * y * (i + j > 2)
            both += x * y * (i > 0 and j > 0)
    ranked = sorted(p, key=p.get, reverse=True)
    pick = ranked[0] if p[ranked[0]] / sum(p.values()) >= 0.5 else "".join(sorted(ranked[:2], key="1X2".index))
    return {"over25": round(100 * over / sum(p.values())), "btts": round(100 * both / sum(p.values())), "pick": pick, "top": ranked[0], "chance": {k: round(100 * v / sum(p.values())) for k, v in p.items()}}

def resolve(name, teams):
    n = norm(name)
    for key, value in ALIAS.items():
        if key in n:
            return value if value in teams else None
    hits = [t for t in teams if f" {norm(t)} " in f" {n} "]
    return max(hits, key=len) if hits else None

def match(home, away, on=None, only=None):
    for league in [only] if only else LEAGUES:
        model = fit(league, on or date.today())
        h, a = resolve(home, model[2]), resolve(away, model[2])
        if h and a and h != a:
            return {**forecast(model, h, a), "key": (h, a)}

def predict(fixtures):
    """Jackpot hook. An empty pick means the model has no data for that match."""
    return [(match(f["home"], f["away"]) or {}).get("pick", "") for f in fixtures]

def prices():
    """Real bookmaker odds for upcoming matches: Bet365, else the market average."""
    try:
        r = requests.get("https://www.football-data.co.uk/fixtures.csv", headers={"User-Agent": "JackpotFinder/1.0"}, timeout=30)
        r.raise_for_status()
    except requests.RequestException as error:
        return {}, f"odds unavailable: {error}"
    book, rows = {}, csv.DictReader(io.StringIO(r.content.decode("utf-8-sig", "replace")))
    for x in rows:
        def price(col):
            try:
                v = float(x.get(col) or 0)
            except ValueError:
                return None
            return v if v > 1 else None
        for who, label in (("B365", "Bet365"), ("Avg", "market average")):
            odds = [price(who + c) for c in "HDA"]
            if all(odds):
                book[(x.get("HomeTeam"), x.get("AwayTeam"))] = {"odds": odds, "over": price(who + ">2.5"), "book": label}
                break
    return book, f"{len(book)} priced fixtures" if book else f"no prices read, columns: {rows.fieldnames[:12] if rows.fieldnames else None}"

def upcoming(days=8):
    out, missed, today = [], [], date.today()
    book, status = prices()
    for league, code in LEAGUES.items():
        for m in requests.get(SCHEDULE.format(code), timeout=30).json()["matches"]:
            if today <= date.fromisoformat(m["date"]) <= today + timedelta(days) and not m.get("score"):
                p = match(m["team1"], m["team2"], only=league)
                if p:
                    price = book.get(p.pop("key"), {})
                    out.append({"date": m["date"], "league": league, "home": m["team1"], "away": m["team2"], **p, **price})
                else:
                    missed.append(f"{m['team1']} v {m['team2']}")
    return sorted(out, key=lambda x: x["date"]), missed, status

def backtest():
    n = top = covered = home = doubles = 0
    for league in LEAGUES:
        for day, h, a, hg, ag in results(league):
            if day < date(2026, 8, 1):
                continue
            model = fit(league, day)  # only earlier matches
            if h not in model[2] or a not in model[2]:
                continue
            p, real = forecast(model, h, a), "1" if hg > ag else "2" if ag > hg else "X"
            n += 1
            top += p["top"] == real
            covered += real in p["pick"]
            home += real == "1"
            doubles += len(p["pick"]) == 2
    print(f"{n} matches | top outcome {top/n:.1%} | always-home {home/n:.1%} | "
          f"final pick covered {covered/n:.1%} with {doubles/n:.0%} double chances")

if __name__ == "__main__":
    if sys.argv[1:] == ["backtest"]:
        backtest()
    elif len(sys.argv) == 3:
        print(match(*sys.argv[1:]) or "No data: both teams must be in the same supported league.")
    else:
        rows, missed, status = upcoming()
        print("odds:", status)
        Path("data").mkdir(exist_ok=True)
        Path("data/matches.json").write_text(json.dumps({"matches": rows, "odds_status": status, "checked": str(date.today())}, indent=1))
        for r in rows:
            c = r["chance"]
            print(r["date"][5:], r["home"], "v", r["away"], "|", r["pick"], f"{c['1']}/{c['X']}/{c['2']}")
        print(len(rows), "predicted; no data for:", missed)
