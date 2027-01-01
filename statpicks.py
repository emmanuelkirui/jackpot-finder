"""Jackpot picks from results (recent games counting more), nudged when prices move after the card loads.
The level of the odds is not used, only how they change, so late team news can shift a pick."""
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

def shift(base, opening, latest):
    """Scale each result chance by how its price moved: a shorter price raises it."""
    v = [p * o / n for p, o, n in zip(base, opening, latest)]
    return [x / sum(v) for x in v]

def choose(probs):
    """probs: {match index: chances}. Returns {index: [pick, second]}."""
    out = {i: sorted(K, key=lambda k: -p[K.index(k)])[:2] for i, p in probs.items()}
    # play about as many draws as the chances lead us to expect
    draw = lambda i: probs[i][1] / max(probs[i][0], probs[i][2])
    for i in sorted(probs, key=draw, reverse=True)[:round(sum(p[1] for p in probs.values()))]:
        if out[i][0] != "X":
            out[i] = ["X", out[i][0]]
    return out

def update(games, at):
    base = {}
    for i, g in enumerate(games):
        g.setdefault("open", g["odds"])
        g["tips"].pop("Our model", None)
        g["tips"].pop("Stats model", None)
        p = model_probs(g) or g.get("base")  # keep the last one if the results feed is down
        if p:
            base[i] = g["base"] = p
            g["probs"] = shift(p, g["open"], g["odds"])
            g["tips"]["Stats model"] = max(K, key=lambda k: p[K.index(k)])
    unmoved = choose(base)
    for i, (pick, second) in choose({i: games[i]["probs"] for i in base}).items():
        games[i].update(pick=pick, second=second)
    for i, g in enumerate(games):
        g.setdefault("first", unmoved[i][0] if i in unmoved else g["pick"])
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
        card["note"] = "Picks come from match results, adjusted when prices move after the card loads."
        path.write_text(json.dumps(card, ensure_ascii=False))
        print(name, " ".join(g["pick"] for g in games))

if __name__ == "__main__":
    main()
