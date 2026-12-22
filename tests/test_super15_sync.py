import unittest
from datetime import datetime, timedelta

from scripts.super15_sync import parse_live_draw_tables


def make_table(day, prefix, first_score="—"):
    rows = []
    for order in range(1, 16):
        score = first_score if order == 1 else "—"
        rows.append(
            "<tr>"
            f"<td>{order}</td><td>{day} 19:00</td><td>Футбол. Тестовая лига</td>"
            f"<td>{prefix} хозяева {order} — {prefix} гости {order}</td>"
            f"<td>{score}</td><td>40</td><td>30</td><td>30</td>"
            "<td>42</td><td>28</td><td>30</td></tr>"
        )
    return "<table>" + "".join(rows) + "</table>"


class LiveDrawParserTests(unittest.TestCase):
    def test_current_and_upcoming_draws_are_read_from_homepage(self):
        today = datetime.now().date()
        tomorrow = today + timedelta(days=1)
        html = (
            "<html><body><button>Текущий тираж №74</button>"
            "<button>Будущий тираж №75</button>"
            + make_table(today.strftime("%d.%m"), "Текущий", "1:0")
            + make_table(tomorrow.strftime("%d.%m"), "Будущий")
            + "</body></html>"
        )

        draws = parse_live_draw_tables(html)

        self.assertEqual([draw["number"] for draw in draws], [74, 75])
        self.assertEqual([draw["status"] for draw in draws], ["ongoing", "upcoming"])
        self.assertEqual([draw["date"] for draw in draws], [today.isoformat(), tomorrow.isoformat()])
        self.assertEqual([len(draw["matches"]) for draw in draws], [15, 15])
        self.assertIsNone(draws[0]["matches"][0]["result"])
        self.assertEqual(draws[0]["matches"][0]["liveScore"], "1:0")
        self.assertIsNone(draws[1]["matches"][0]["result"])


if __name__ == "__main__":
    unittest.main()
