from depot import projekt
from depot.report import footer
from tests.support import TempRoot


class ProjektTest(TempRoot):
    def test_empty_links_drop_out(self):
        self.assertEqual(projekt.links(), {"dashboard": "", "manifest": "", "repo": ""})       # template: no file
        self.assertEqual(footer([("Dashboard öffnen", ""), ("Report", "/blob/main/reports/x.md")]), "")

    def test_links_from_file(self):
        (self.root / "projekt.toml").write_text('dashboard = "https://example.org/d/"\nrepo = "http://unsicher"\n',
                                                 encoding="utf-8")
        ln = projekt.links()
        self.assertEqual((ln["dashboard"], ln["repo"]), ("https://example.org/d", ""))    # only https
        html = footer([("Dashboard öffnen", ""), ("Report", "/blob/main/reports/x.md")])
        self.assertIn('href="https://example.org/d"', html)
        self.assertNotIn("Report", html)
