"""Which is right more often this season: the bookmaker favourite or our model?"""
import csv, io, json
from datetime import datetime
from pathlib import Path
import requests
from predictor import fit, forecast
from form import standing

n = fav = mod = draws = fav2 = mod2 = 0
stake_n = stake_w = stake_exp = 0
for league, div in {"premier-league": "E0", "la-liga": "SP1", "serie-a": "I1", "bundesliga": "D1", "ligue-1": "F1"}.items():
    r = requests.get(f"https://www.football-data.co.uk/mmz4281/2627/{div}.csv", headers={"User-Agent": "JackpotFinder/1.0"}, timeout=30)
    rows = list(csv.DictReader(io.StringIO(r.content.decode("utf-8-sig", "replace"))))
    games = [(datetime.strptime(x["Date"], "%d/%m/%Y").date(), x["HomeTeam"], x["AwayTeam"], int(x["FTHG"]), int(x["FTAG"]))
             for x in rows if x.get("FTHG") and x.get("FTAG")]
    for x in rows:
        try:
            odds = [float(x[c]) for c in ("B365H", "B365D", "B365A")]
            day = datetime.strptime(x["Date"], "%d/%m/%Y").date()
            real = {"H": "1", "D": "X", "A": "2"}[x["FTR"]]
            p = forecast(fit(league, day), x["HomeTeam"], x["AwayTeam"])
        except (KeyError, ValueError, ZeroDivisionError):
            continue
        ranked = sorted("1X2", key=lambda k: odds["1X2".index(k)])
        n += 1
        fav += ranked[0] == real
        fav2 += real in ranked[:2]
        mod += p["top"] == real
        mod2 += real in sorted(p["chance"], key=p["chance"].get, reverse=True)[:2]
        draws += real == "X"
        # does a side with more at stake win more often than its odds suggest?
        h, a = standing(games, x["HomeTeam"], day), standing(games, x["AwayTeam"], day)
        if min(h.get("played", 0), a.get("played", 0)) >= 8 and (h["zone"] == "Mid-table") != (a["zone"] == "Mid-table"):
            side = 0 if h["zone"] != "Mid-table" else 2
            stake_n += 1
            stake_w += real == "1X2"[side]
            stake_exp += (1 / odds[side]) / sum(1 / o for o in odds)
out = {"matches": n, "favourite": fav, "model": mod, "favourite_double": fav2, "model_double": mod2, "draws": draws,
       "stake_matches": stake_n, "stake_wins": stake_w, "stake_expected_by_odds": round(stake_exp, 1)}
Path("data/backtest.json").write_text(json.dumps(out))
print(out)
