import unittest
from datetime import timedelta
from unittest.mock import patch, Mock
import discover as d
import statpicks

A = "Arsenal Barcelona Chelsea Dortmund Everton Fulham Genoa Hamburg Inter Juventus Lazio Monaco Napoli Osasuna Porto Roma Sevilla".split()
B = "Ajax Brest Celtic Dynamo Empoli Feyenoord Girona Hibernian Ipswich Kortrijk Lille Malmo Nantes Olympiacos Parma Rennes Sochaux".split()

def card(n=17, home=A, away=B):
    return [d.fixture(h, a) for h, a in zip(home[:n], away[:n])]

def page(n):
    rows = "".join(f"<tr><td>{i+1}</td><td>{h} vs {a}</td><td>Saturday 17:00</td></tr>" for i, (h, a) in enumerate(zip(A[:n], B[:n])))
    return Mock(text=f"<table>{rows}</table>")

class Tests(unittest.TestCase):
    def test_page_needs_exact_count_and_keeps_order(self):
        for n, ok in ((17, True), (13, True), (14, False), (12, False)):
            with patch.object(d, "get", return_value=page(n)):
                items = d.from_page("x")
            self.assertEqual(bool(items), ok)
            if ok:
                self.assertEqual([f["home"] for f in items], A[:n])

    def test_official_feed(self):
        data = {"events": [{"competitorHome": h, "competitorAway": a} for h, a in zip(A[:13], B[:13])]}
        with patch.object(d, "get", return_value=Mock(json=lambda: data)):
            self.assertEqual(next(d.official())["type"], "midweek")

    def test_editions_never_mix(self):
        db = {"editions": []}
        d.upsert(db, d.edition(card(), "https://a.com", "search"))
        d.upsert(db, d.edition(card(), "https://b.com", "search"))
        d.upsert(db, d.edition(card(home=B, away=A), "https://a.com", "search"))
        self.assertEqual(len(db["editions"]), 2)
        self.assertEqual(len(db["editions"][0]["sources"]), 2)

    def test_similar_names_differ(self):
        self.assertFalse(d.same("Manchester United", "Manchester City"))
        self.assertTrue(d.same("West Ham", "West Ham United FC"))

    def test_result_uses_90_minutes(self):
        ed = d.edition(card(13), "x", "manual")
        ed["fixtures"][0]["kickoff"] = (d.now() - timedelta(days=1)).isoformat()
        api = [{"teams": {"home": {"name": A[0]}, "away": {"name": B[0]}}, "league": {"name": "L"},
                "fixture": {"date": ed["fixtures"][0]["kickoff"], "status": {"short": "AET"}},
                "score": {"fulltime": {"home": 1, "away": 1}}}]
        with patch.object(d, "provider", return_value=api):
            d.verify(ed)
        self.assertEqual(ed["fixtures"][0]["result"], "X")

    def test_no_prediction_after_kickoff(self):
        ed = d.edition(card(13), "x", "manual")
        for f in ed["fixtures"]:
            f["kickoff"] = "2020-01-01T15:00:00+03:00"
        d.predict(ed)
        self.assertIsNone(ed["predictions"])

class Prices(unittest.TestCase):
    def test_pick_follows_price_and_keeps_first(self):
        games = [{"h": "a", "a": "b", "odds": [2.0, 3.4, 3.5], "tips": {}, "pick": "1"}]
        with patch.object(statpicks, "model_probs", return_value=[0.42, 0.2, 0.38]):
            statpicks.update(games, "t1")
            self.assertEqual(games[0]["pick"], "1")
            games[0]["odds"] = [2.6, 3.4, 2.6]
            statpicks.update(games, "t2")
            statpicks.update(games, "t3")
        g = games[0]
        self.assertEqual((g["first"], g["pick"], g["open"]), ("1", "2", [2.0, 3.4, 3.5]))
        self.assertEqual(len(g["log"]), 2)

unittest.main()
