import unittest

from depot.guard import forbidden, missing_reports


class GuardTest(unittest.TestCase):
    def test_daily_run_paths_are_allowed(self):
        paths = ["data/prices/2026-11-27.json", "decisions/2026-11-27.json", "reports/2026-11-27.md",
                 "state/portfolio.json", "research/inbox/notiz.md", "research/archiv/notiz.md",
                 "research/analysen/DE0007164600-sap.md", "research/watchlist.md", "research/termine.md", "research/signale.json", "research/radar.json", "research/ereignisse.json", "research/lektionen.json", "research/scouting.json", "data/indices/SP500.csv",
                 "data/charts/2026-11-27/DE0007164600.json"]
        self.assertEqual(forbidden(paths), [])

    def test_rules_code_and_config_are_forbidden(self):
        paths = ["CLAUDE.md", "config/limits.toml", "depot/risk.py", "tests/test_risk.py",
                 "research/council.md", "reports/ok.md", "research/watchlist.md.bak",
                 ".github/workflows/waechter.yml"]
        self.assertEqual(forbidden(paths), [".github/workflows/waechter.yml", "CLAUDE.md", "config/limits.toml",
                                            "depot/risk.py", "research/council.md", "research/watchlist.md.bak",
                                            "tests/test_risk.py"])

    def test_missing_reports_of_the_week(self):
        existing = {"2026-12-01", "2026-12-03"}
        self.assertEqual(missing_reports("2026-12-04", "2026-11-26", existing), ["2026-11-30", "2026-12-02"])

    def test_days_before_the_start_do_not_count(self):
        self.assertEqual(missing_reports("2026-11-27", "2026-11-26", {"2026-11-26"}), [])


if __name__ == "__main__":
    unittest.main()
