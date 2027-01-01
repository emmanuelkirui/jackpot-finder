"""Test only: odds vs results model, price nudge, draw rules. Does not touch live data."""
import csv, io, math, random
from datetime import datetime
import requests
import predictor as P
from statpicks import choose, shift

K, RES = "1X2", {"H": "1", "D": "X", "A": "2"}
data = {}
for div in "E0 E1 E2 E3 SC0 SC2 SC3 SP1 SP2 I1 D1 F1 F2 P1".split():
    rows = []
    for s in ("2425", "2526", "2627"):
        r = requests.get(f"https://www.football-data.co.uk/mmz4281/{s}/{div}.csv", headers={"User-Agent": "JackpotFinder/1.0"}, timeout=60)
        r.raise_for_status()
        for x in csv.DictReader(io.StringIO(r.content.decode("utf-8-sig", "replace"))):
            try:
                rows.append((datetime.strptime(x["Date"], "%d/%m/%Y").date(), x["HomeTeam"], x["AwayTeam"], int(x["FTHG"]), int(x["FTAG"]), s, x))
            except (KeyError, ValueError, TypeError):
                pass
    data[div] = sorted(rows, key=lambda g: g[0])
P.results = lambda div: tuple(g[:5] for g in data[div])

def norm(v):
    return [x / sum(v) for x in v]

M = []
for div, rows in data.items():
    for day, h, a, _, _, s, x in rows:
        if s == "2425":
            continue
        try:
            op = [float(x[c]) for c in ("B365H", "B365D", "B365A")]
            cl = [float(x[c]) for c in ("B365CH", "B365CD", "B365CA")]
            m = P.fit(div, day)
            p = norm([sum_ for sum_ in P.forecast(m, h, a)["chance"].values()])
            M.append({"s": s, "w": day.isocalendar()[:2], "r": RES[x["FTR"]], "model": p, "nudged": shift(p, op, cl),
                      "open": norm([1 / o for o in op]), "close": norm([1 / o for o in cl])})
        except (KeyError, ValueError, ZeroDivisionError):
            pass

random.seed(1)
random.shuffle(M)
M.sort(key=lambda g: g["w"])
out = []
def line(t):
    print(t); out.append(t)

for season in ("2526", "2627", None):
    G = [g for g in M if season in (None, g["s"])]
    n = len(G)
    line(f"\n## {season or 'both seasons'}: {n} matches, {sum(g['r']=='X' for g in G)/n:.1%} draws\n")
    line("| method | right % | per 13 | X picked | X right |\n|---|---|---|---|---|")
    picks = {}
    for src in ("model", "nudged", "open", "close"):
        top = [K[max(range(3), key=g[src].__getitem__)] for g in G]
        quota = []
        for i in range(0, n, 13):
            c = choose({j: G[j][src] for j in range(i, min(i + 13, n))})
            quota += [c[j][0] for j in sorted(c)]
        for name, pk in ((src, top), (src + " + draw quota", quota)):
            picks[name] = pk
            hit = sum(a == g["r"] for a, g in zip(pk, G))
            line(f"| {name} | {hit/n:.2%} | {13*hit/n:.2f} | {pk.count('X')} | {sum(a=='X'==g['r'] for a, g in zip(pk, G))} |")
    for a, b in (("nudged", "model"), ("nudged + draw quota", "model + draw quota"), ("close + draw quota", "nudged + draw quota")):
        w = sum(x == g["r"] != y for x, y, g in zip(picks[a], picks[b], G))
        l = sum(y == g["r"] != x for x, y, g in zip(picks[a], picks[b], G))
        line(f"\n{a} vs {b}: won {w}, lost {l}, z={(w-l)/math.sqrt(w+l or 1):.1f}")
    line("\n| two-way pick | covered % |\n|---|---|")
    for src in ("model", "nudged", "close"):
        for gap in (0, .05, .10, .15, .20):
            hit = 0
            for g in G:
                p = g[src]
                two = sorted(K, key=lambda k: -p[K.index(k)])[:2]
                if abs(p[0] - p[2]) < gap and two[0] != "X":
                    two[1] = "X"
                hit += g["r"] in two
            line(f"| {src}, X second if gap < {gap:.2f} | {hit/n:.2%} |")
open("labtest.md", "w").write("\n".join(out) + "\n")
