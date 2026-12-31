"""Which is right more often this season: the bookmaker favourite or our model?"""
import csv, io, json
from datetime import datetime
from pathlib import Path
import requests
from predictor import fit, forecast

n = fav = mod = draws = fav2 = mod2 = 0
for league, div in {"premier-league": "E0", "la-liga": "SP1", "serie-a": "I1", "bundesliga": "D1", "ligue-1": "F1"}.items():
    r = requests.get(f"https://www.football-data.co.uk/mmz4281/2627/{div}.csv", headers={"User-Agent": "JackpotFinder/1.0"}, timeout=30)
    for x in csv.DictReader(io.StringIO(r.content.decode("utf-8-sig", "replace"))):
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
out = {"matches": n, "favourite": fav, "model": mod, "favourite_double": fav2, "model_double": mod2, "draws": draws}
Path("data/backtest.json").write_text(json.dumps(out))
print(out)
