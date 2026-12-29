import unittest
from datetime import datetime, timedelta

from unittest.mock import patch

from scripts.super15_sync import current_draws, parse_active_draw_number, parse_live_draw_tables, validate_live_freshness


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

    def test_missing_live_labels_report_page_preview_for_diagnosis(self):
        html = "<html><head><title>Super15</title></head><body><h1>Архив тиражей</h1><p>Список прошлых тиражей</p></body></html>"
        with self.assertRaisesRegex(RuntimeError, "text_preview"):
            parse_live_draw_tables(html)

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



    def test_single_current_draw_is_accepted_even_when_label_repeats(self):
        today = datetime.now().date()
        html = (
            "<html><body>"
            "<button>Текущий тираж №77</button>"
            "<h2>Текущий тираж №77</h2>"
            + make_table(today.strftime("%d.%m"), "Текущий")
            + "</body></html>"
        )

        draws = parse_live_draw_tables(html)

        self.assertEqual(len(draws), 1)
        self.assertEqual(draws[0]["number"], 77)
        self.assertEqual(draws[0]["title"], "Текущий тираж")
        self.assertEqual(draws[0]["status"], "upcoming")
        self.assertEqual(len(draws[0]["matches"]), 15)

    def test_single_current_draw_without_number_marker_is_accepted(self):
        today = datetime.now().date()
        html = (
            "<html><body><button>Текущий тираж 78</button>"
            + make_table(today.strftime("%d.%m"), "Текущий")
            + "</body></html>"
        )

        draws = parse_live_draw_tables(html)

        self.assertEqual([draw["number"] for draw in draws], [78])

    def test_markdown_relay_tables_are_parsed(self):
        today = datetime.now().date()
        tomorrow = today + timedelta(days=1)

        def markdown_table(day, prefix, score="—"):
            lines = [
                "| № | Время | Турнир | Матч | Счёт | БК П1 | БК X | БК П2 | Pool П1 | Pool X | Pool П2 |",
                "|---|---|---|---|---|---:|---:|---:|---:|---:|---:|",
            ]
            for order in range(1, 16):
                result = score if order == 1 else "—"
                lines.append(
                    f"| {order} | {day} 19:00 | Футбол. Тестовая лига | "
                    f"[{prefix} хозяева {order}](https://example.test/a) — "
                    f"[{prefix} гости {order}](https://example.test/b) | "
                    f"{result} | 40 | 30 | 30 | 42 | 28 | 30 |"
                )
            return "\n".join(lines)

        markdown = (
            "Текущий тираж №74\nБудущий тираж №75\n\n"
            + markdown_table(today.strftime("%d.%m"), "Текущий", "1:0")
            + "\n\n"
            + markdown_table(tomorrow.strftime("%d.%m"), "Будущий")
        )
        draws = parse_live_draw_tables(markdown)
        self.assertEqual([draw["number"] for draw in draws], [74, 75])
        self.assertEqual([len(draw["matches"]) for draw in draws], [15, 15])
        self.assertEqual(draws[0]["matches"][0]["home"], "Текущий хозяева 1")
        self.assertEqual(draws[0]["matches"][0]["liveScore"], "1:0")
        self.assertIsNone(draws[0]["matches"][0]["result"])

    def test_markdown_relay_uses_single_unambiguous_draw_heading(self):
        today = datetime.now().date()
        lines = [
            "| № | Время | Турнир | Матч | Счёт | БК П1 | БК X | БК П2 | Pool П1 | Pool X | Pool П2 |",
            "|---|---|---|---|---|---:|---:|---:|---:|---:|---:|",
        ]
        for order in range(1, 16):
            lines.append(
                f"| {order} | {today.strftime('%d.%m')} 19:00 | Футбол. Тестовая лига | "
                f"Команда хозяева {order} — Команда гости {order} | — | "
                "40 | 30 | 30 | 42 | 28 | 30 |"
            )
        markdown = "\n".join(lines) + "\n\n## Тираж №79"
        draws = parse_live_draw_tables(markdown)
        self.assertEqual([draw["number"] for draw in draws], [79])
        self.assertEqual(draws[0]["status"], "upcoming")
        self.assertEqual(len(draws[0]["matches"]), 15)

    def test_multiple_generic_draw_headings_are_not_guessed(self):
        html = "<html><body><h2>Тираж №79</h2><h2>Тираж №80</h2></body></html>"
        with self.assertRaisesRegex(RuntimeError, "text_preview"):
            parse_live_draw_tables(html)

    def test_pockets_active_draw_number_is_parsed_only_when_unambiguous(self):
        self.assertEqual(
            parse_active_draw_number("<html><body><h2>Активный тираж №77</h2></body></html>"),
            77,
        )
        with self.assertRaisesRegex(RuntimeError, "ровно один"):
            parse_active_draw_number(
                "<html><body>Активный тираж №77 Активный тираж №78</body></html>"
            )

    def test_current_draws_uses_pockets_number_for_single_homepage_table(self):
        today = datetime.now().date()
        rows = [
            "| № | Время | Турнир | Матч | Счёт | БК П1 | БК X | БК П2 | Pool П1 | Pool X | Pool П2 |",
            "|---|---|---|---|---|---:|---:|---:|---:|---:|---:|",
        ]
        for order in range(1, 16):
            rows.append(
                f"| {order} | {today.strftime('%d.%m')} 19:00 | Футбол. Тестовая лига | "
                f"Хозяева {order} — Гости {order} | — | 40 | 30 | 30 | 42 | 28 | 30 |"
            )
        homepage = "\n".join(rows)
        pockets = "## Аналитика карманов\nАктивный тираж №77"
        with patch(
            "scripts.super15_sync.get_page",
            side_effect=[
                ("<html><body>partial shell</body></html>", False),
                (homepage, True),
                (pockets, True),
            ],
        ) as mocked:
            draws = current_draws(object())

        self.assertEqual([draw["number"] for draw in draws], [77])
        self.assertEqual(len(draws[0]["matches"]), 15)
        self.assertEqual(mocked.call_count, 3)
        self.assertTrue(mocked.call_args_list[2].kwargs["proxies_only"])
        self.assertTrue(mocked.call_args_list[2].args[1].endswith("/pockets.php"))

    def test_current_draws_retries_proxy_when_direct_html_is_incomplete(self):
        today = datetime.now().date()
        tomorrow = today + timedelta(days=1)

        def markdown_table(day, prefix):
            lines = [
                "| № | Время | Турнир | Матч | Счёт | БК П1 | БК X | БК П2 | Pool П1 | Pool X | Pool П2 |",
                "|---|---|---|---|---|---:|---:|---:|---:|---:|---:|",
            ]
            for order in range(1, 16):
                lines.append(
                    f"| {order} | {day} 19:00 | Футбол. Тестовая лига | "
                    f"{prefix} хозяева {order} — {prefix} гости {order} | — | "
                    "40 | 30 | 30 | 42 | 28 | 30 |"
                )
            return "\n".join(lines)

        markdown = (
            "Текущий тираж №76\nБудущий тираж №77\n\n"
            + markdown_table(today.strftime("%d.%m"), "Текущий")
            + "\n\n"
            + markdown_table(tomorrow.strftime("%d.%m"), "Будущий")
        )
        # Simulate the origin returning an incomplete shell; the proxy relay
        # returns the full Markdown tables that the existing parser supports.
        with patch(
            "scripts.super15_sync.get_page",
            side_effect=[
                ("<html><body><table><tr><td>placeholder</td></tr></table></body></html>", False),
                (markdown, True),
            ],
        ) as mocked:
            draws = current_draws(object())

        self.assertEqual([draw["number"] for draw in draws], [76, 77])
        self.assertEqual([len(draw["matches"]) for draw in draws], [15, 15])
        self.assertEqual(mocked.call_count, 2)
        self.assertFalse(mocked.call_args_list[0].kwargs["proxies_only"])
        self.assertTrue(mocked.call_args_list[1].kwargs["proxies_only"])


if __name__ == "__main__":
    unittest.main()


class ArchiveStatusSummaryTests(unittest.TestCase):
    def test_summary_counts_final_merged_statuses(self):
        from scripts.super15_sync import summarize_archive_status
        merged = [
            {"number": 74, "status": "completed"},
            {"number": 75, "status": "upcoming"},
            {"number": 7, "status": "partial"},
            {"number": 76, "status": "ongoing"},
        ]
        summary = summarize_archive_status(merged)
        self.assertEqual(summary["completed"], 1)
        self.assertEqual(summary["partial"], 1)
        self.assertEqual([d["number"] for d in summary["live_draws"]], [75, 76])


class LivePageSourceValidationTests(unittest.TestCase):
    def test_incomplete_homepage_shell_is_rejected(self):
        from scripts.super15_sync import looks_like_live_page
        shell = "<html><body><table><tr><td>placeholder</td></tr></table></body></html>"
        self.assertFalse(looks_like_live_page(shell))

    def test_full_markdown_live_page_is_accepted(self):
        from scripts.super15_sync import looks_like_live_page
        rows = ["Текущий тираж №77", "| № | Время | Турнир | Матч |", "|---|---|---|---|"]
        rows.extend(f"| {n} | 19:00 | Лига | Команда А — Команда Б |" for n in range(1, 16))
        self.assertTrue(looks_like_live_page("\n".join(rows)))

    def test_full_table_without_label_is_allowed_for_number_fallback(self):
        from scripts.super15_sync import looks_like_live_page
        rows = ["<tr><td>Матч</td></tr>" for _ in range(15)]
        self.assertTrue(looks_like_live_page("<table>" + "".join(rows) + "</table>"))


class LiveFreshnessGuardTests(unittest.TestCase):
    def test_current_draw_immediately_after_latest_completed_archive_is_accepted(self):
        archive = [{"number": 78}, {"number": 79}]
        live = [
            {"number": 80, "status": "ongoing"},
            {"number": 81, "status": "upcoming"},
        ]
        result = validate_live_freshness(archive, live)
        self.assertEqual(result["latest_archive"], 79)
        self.assertEqual(result["expected_live"], 80)
        self.assertEqual(result["live_numbers"], [80, 81])

    def test_stale_archive_and_live_page_are_rejected(self):
        archive = [{"number": 76}, {"number": 77}]
        live = [{"number": 77, "status": "upcoming"}]
        with self.assertRaisesRegex(RuntimeError, "Устаревший или неполный источник"):
            validate_live_freshness(archive, live)

    def test_missing_next_draw_is_rejected_even_when_live_page_parses(self):
        archive = [{"number": 78}, {"number": 79}]
        live = [{"number": 81, "status": "upcoming"}]
        with self.assertRaisesRegex(RuntimeError, "ожидается текущий/будущий №80"):
            validate_live_freshness(archive, live)

    def test_missing_archive_or_live_numbers_fail_closed(self):
        with self.assertRaisesRegex(RuntimeError, "архив не содержит"):
            validate_live_freshness([], [{"number": 80}])
        with self.assertRaisesRegex(RuntimeError, "главная страница не содержит"):
            validate_live_freshness([{"number": 79}], [])
