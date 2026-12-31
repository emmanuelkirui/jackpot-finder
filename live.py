"""Scores for jackpot matches that have kicked off (ESPN's public scoreboard)."""
import json
from datetime import datetime, timezone
from pathlib import Path
import requests
from discover import norm

URL = "https://site.api.espn.com/apis/site/v2/sports/soccer/all/scoreboard"
SKIP = {"gd", "cd", "ud", "de", "u", "club"}

def clean(name):
    return " ".join(w for w in norm(name.replace("Utd", "United")).split() if w not in SKIP)

def hit(team, name):
    n = clean(name)
    for k in ("displayName", "shortDisplayName", "name", "location"):
        t = clean(team.get(k) or "")
        if t and n and (f" {t} " in f" {n} " or f" {n} " in f" {t} "):
            return True
    return False

def events(c):
    """Goals and bookings, with minute and player."""
    names = {t["team"]["id"]: t["team"]["displayName"] for t in c["competitors"]}
    out = []
    for d in c.get("details", []):
        if d.get("scoringPlay") or d.get("yellowCard") or d.get("redCard"):
            icon = "🟥" if d.get("redCard") else "🟨" if d.get("yellowCard") else "⚽"
            who = (d.get("athletesInvolved") or [{}])[0].get("displayName", "")
            out.append(f"{d.get('clock', {}).get('displayValue', '')} {icon} {who} ({names.get(d.get('team', {}).get('id'), '')})")
    return out

def read(name, default):
    path = Path(f"data/{name}.json")
    return json.loads(path.read_text()) if path.exists() else default

def main():
    now = datetime.now(timezone.utc)
    games = [g for n in ("slip", "mega") for g in read(n, {"games": []})["games"]
             if g.get("kickoff")]
    out = read("live", {"games": {}})
    days, cors, missing = {}, None, []
    for g in games:
        kick = datetime.fromisoformat(g["kickoff"])
        day = f"{kick.astimezone(timezone.utc):%Y%m%d}"
        if day not in days:
            try:
                r = requests.get(URL, params={"dates": day, "limit": 900}, timeout=30,
                                 headers={"Origin": "https://emmanuelkirui.github.io"})
                r.raise_for_status()
                days[day], cors = r.json().get("events", []), r.headers.get("access-control-allow-origin")
            except Exception as error:
                print("scores:", error)
                days[day] = []
        for e in days[day]:
            sides = {c["homeAway"]: c for c in e["competitions"][0]["competitors"]}
            if abs((datetime.fromisoformat(e["date"].replace("Z", "+00:00")) - kick).total_seconds()) > 21600:
                continue
            if hit(sides["home"]["team"], g["h"]) and hit(sides["away"]["team"], g["a"]):
                t = e["status"]["type"]
                state = "post" if t.get("completed") else t["state"] if t["state"] in ("pre", "in") else "off"
                out["games"][f"{g['h']}|{g['a']}"] = {"state": state, "ev": events(e["competitions"][0]), "clock": t.get("shortDetail", ""),
                                                     "h": int(sides["home"].get("score") or 0), "a": int(sides["away"].get("score") or 0)}
                break
        else:
            missing.append(f"{g['h']} v {g['a']}")
    out.update(cors=cors, not_found=missing, at=now.isoformat(timespec="seconds"))
    Path("data/live.json").write_text(json.dumps(out, ensure_ascii=False))
    db = read("jackpots", {"editions": []})
    for ed in db["editions"]:
        for f in ed["fixtures"]:
            s = out["games"].get(f"{f['home']}|{f['away']}")
            if s and s["state"] == "post" and not f["result"]:
                f.update(score=f"{s['h']}-{s['a']}", result="1" if s["h"] > s["a"] else "2" if s["a"] > s["h"] else "X")
    # keep what each source said, for the scoreboard; frozen once the card starts
    for kind, name in (("midweek", "slip"), ("mega", "mega")):
        card = read(name, None)
        for ed in db["editions"]:
            if not card or ed["id"] != f"{kind}-{card['closes'][:10]}":
                continue
            early = now < datetime.fromisoformat(card["closes"])
            if early:
                ed["predictions"] = {"made": now.isoformat(timespec="seconds"), "picks": [g["pick"] for g in card["games"]]}
            if early or "tips" not in ed:
                names = dict.fromkeys(n for g in card["games"] for n in g["tips"])
                ed["tips"] = {n: [g["tips"].get(n, "") for g in card["games"]] for n in names}
                ed["tips"]["Odds favourite"] = ["" if sorted(g["odds"])[0] == sorted(g["odds"])[1] else "1X2"[g["odds"].index(min(g["odds"]))] for g in card["games"]]
                ed["tips"]["App pick"] = ed["predictions"]["picks"]
    Path("data/jackpots.json").write_text(json.dumps(db, indent=1, ensure_ascii=False))
    print("cors", cors, "| not found", missing)

if __name__ == "__main__":
    main()
