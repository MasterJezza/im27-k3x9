import datetime as dt
import json
import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import veckoutfall as v  # noqa: E402
import halsa  # noqa: E402

PLAN = json.loads((ROOT / "plan" / "vecka.json").read_text(encoding="utf-8"))
AKT = [a for a in (v.normalisera(x) for x in json.loads((ROOT / "tests" / "aktiviteter_v50.json").read_text())) if a]
MON = dt.date(2026, 12, 7)


class Veckoutfall(unittest.TestCase):
    def test_utfall_och_flyttat_pass(self):
        block, rubrik, info = v.rendera_vecka(PLAN, MON, dt.date(2026, 12, 14), AKT)
        self.assertEqual(info["genomforda"], 6)  # promenaden räknas inte
        self.assertIn("flyttad från ons", block)
        self.assertIn("Simning 15,8 min · genomförd", block)
        self.assertIn("ej registrerad", block)  # torsdagens sim och intervaller saknas
        self.assertIn("7–13 december", rubrik)

    def test_ny_vecka_fran_mall(self):
        block, rubrik, info = v.rendera_vecka(PLAN, dt.date(2026, 12, 14), dt.date(2026, 12, 14), AKT)
        self.assertEqual(info["vecka"], "2026-W51")
        self.assertIn("Långlöpning 12 km", block)
        self.assertIn('data-date="2026-12-19"', block)
        self.assertNotIn("· genomförd</b>", block)

    def test_index_har_markorer(self):
        text = (ROOT / "index.html").read_text(encoding="utf-8")
        for m in (*v.MARK_VECKA, *v.MARK_RUBRIK):
            self.assertEqual(text.count(m), 1, m)
        ny = v.flytta_now(text, "2026-W52")
        self.assertIn('<tr class="now" data-week="2026-W52"', ny)
        self.assertEqual(len(re.findall(r'<tr class="now" data-week=', ny)), 1)

    def test_veckospann_over_manadsskifte(self):
        self.assertEqual(v.veckospann(dt.date(2026, 12, 28)), "28 december–3 januari")


    def test_halsa_veckosnitt(self):
        data = halsa.las(ROOT / "tests" / "halsa_export.json")
        rad = halsa.rendera(data, MON, dt.date(2026, 12, 8))
        self.assertIn("vilopuls 53 (förra veckan 54)", rad)
        self.assertIn("HRV 100 ms (förra veckan 96)", rad)
        self.assertIn("sömn 6,8 h", rad)  # 7,1 och 6,4 (core+deep+rem när asleep saknas)
        self.assertIn("vikt 73,4 kg (6 dec)", rad)

    def test_halsa_tom_mapp_avbryter(self):
        import tempfile
        with tempfile.TemporaryDirectory() as d, self.assertRaises(SystemExit):
            halsa.las(d)

    def test_halsa_utan_data(self):
        self.assertIn("ingen data", halsa.rendera({}, MON, dt.date(2026, 12, 8)))


if __name__ == "__main__":
    unittest.main()
