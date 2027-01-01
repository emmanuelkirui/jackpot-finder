"""Jackpot picks follow the latest odds: the most likely outcome of each match, with no forced draws.
On 7,351 past matches this beat results-only picks. The results model is still scored beside it."""
import json
from datetime import date, datetime
from pathlib import Path
from discover import EAT
from form import DIV, find
from predictor import fit, forecast

K = "1X2"

def model_probs(g):
    div = DIV.get(g.get("league"))
    if not div:
        return None
    model = fit(div, date.today())
    h, a = find(g["h"], model[2]), find(g["a"], model[2])
    if not (h and a and h != a):
        return None
    chance = forecast(model, h, a)["chance"]
    return [chance[k] / sum(chance.values()) for k in K]

def implied(odds):
    """Chances the prices stand for, with the bookmaker's margin taken out."""
    return [(1 / o) / sum(1 / x for x in odds) for o in odds]

def ranked(p):
    return sorted(K, key=lambda k: -p[K.index(k)])[:2]

def update(games, at):
    for g in games:
        g.setdefault("open", g["odds"])
        g.pop("base", None)
        g["tips"].pop("Our model", None)
        g["tips"].pop("Stats model", None)
        p = model_probs(g)  # shown on the scoreboard only: it tested worse than the odds
        if p:
            g["tips"]["Stats model"] = ranked(p)[0]
        g["probs"] = implied(g["odds"])
        g["pick"], g["second"] = ranked(g["probs"])
        g.setdefault("first", ranked(implied(g["open"]))[0])
        g["agree"] = all(v == g["pick"] for v in g["tips"].values())
        log = g.setdefault("log", [])
        if not log or (log[-1]["odds"], log[-1]["pick"]) != (g["odds"], g["pick"]):
            log.append({"at": at, "odds": g["odds"], "pick": g["pick"]})
            del log[1:-5]  # the opening entry and the last five

def main():
    for name in ("slip", "mega"):
        path = Path(f"data/{name}.json")
        card = json.loads(path.read_text())
        if datetime.fromisoformat(card["closes"]) <= datetime.now(EAT):
            continue  # never change a card that has started
        games = card["games"]
        update(games, f"{datetime.now(EAT):%d %b %H:%M}")
        def gain(n):
            g = games[n - 1]
            p = g.get("probs")
            return (p[K.index(g["pick"])] + p[K.index(g["second"])]) / p[K.index(g["pick"])] if p else 1
        card["doubleOrder"] = sorted(range(1, len(games) + 1), key=lambda n: -gain(n))
        card["note"] = "Picks follow the latest odds. A pick changes when the favourite changes."
        path.write_text(json.dumps(card, ensure_ascii=False))
        print(name, " ".join(g["pick"] for g in games))

if __name__ == "__main__":
    main()
