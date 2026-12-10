import unittest

from depot import konsens
from tests.support import TempRoot


class KonsensTest(TempRoot):
    def write(self, name, text):
        p = self.root / "research" / "analysen" / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")

    def test_section_must_be_there_and_filled(self):
        self.assertTrue(konsens.has_section("# X\n## Konsens und Abweichung\nAnalysten: 20 Kaufen.\n## Risiken\n"))
        self.assertFalse(konsens.has_section("# X\n## Konsens und Abweichung\n…\n\n## Risiken\nviel\n"))
        self.assertFalse(konsens.has_section("# X\n## Risiken\nKonsens und Abweichung\n"))

    def test_missing_lists_stocks_without_section_or_analysis(self):
        self.write("DE0000000001-a.md", "# A\n## Konsens und Abweichung\nKurszielmittel über dem Kurs, wir sehen "
                                        "die Marge vorsichtiger.\n")
        self.write("DE0000000002-b.md", "# B\n## Prüfpunkte\n")
        self.assertEqual(konsens.missing(["DE0000000001", "DE0000000002", "DE0000000003"]),
                         ["DE0000000002", "DE0000000003"])


if __name__ == "__main__":
    unittest.main()
