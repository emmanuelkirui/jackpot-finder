"""Jackpot picks from results only (goals scored and conceded, recent games counting more). Odds are not used."""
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

def main():
    for name in ("slip", "mega"):
        path = Path(f"data/{name}.json")
        card = json.loads(path.read_text())
        if datetime.fromisoformat(card["closes"]) <= datetime.now(EAT):
            continue  # never change a card that has started
        games, known = card["games"], []
        for i, g in enumerate(games):
            for old in ("open", "first", "probs"):
                g.pop(old, None)
            g["tips"].pop("Our model", None)
            p = model_probs(g)
            if p:
                known.append(i)
                g["probs"] = p
                g["pick"], g["second"] = sorted(K, key=lambda k: -p[K.index(k)])[:2]
                g["tips"]["Stats model"] = g["pick"]
        # play about as many draws as the results model expects
        draw = lambda i: games[i]["probs"][1] / max(games[i]["probs"][0], games[i]["probs"][2])
        for i in sorted(known, key=draw, reverse=True)[:round(sum(games[i]["probs"][1] for i in known))]:
            g = games[i]
            if g["pick"] != "X":
                g.update(pick="X", second=g["pick"])
        def gain(n):
            g = games[n - 1]
            p = g.get("probs")
            return (p[K.index(g["pick"])] + p[K.index(g["second"])]) / p[K.index(g["pick"])] if p else 1
        card["doubleOrder"] = sorted(range(1, len(games) + 1), key=lambda n: -gain(n))
        for g in games:
            g["agree"] = all(v == g["pick"] for v in g["tips"].values())
        card["note"] = "Picks come from match results only. Odds are not used to choose them."
        path.write_text(json.dumps(card, ensure_ascii=False))
        print(name, len(known), "of", len(games), "from results:", " ".join(g["pick"] for g in games))

if __name__ == "__main__":
    main()
