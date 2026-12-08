"""Tests for pest_book. Run: python -m unittest -v

Every date is explicit; nothing here reads the local clock or timezone.
"""

import argparse
import datetime
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

import pest_book as pb

HERE = os.path.dirname(os.path.abspath(__file__))
CLI = os.path.join(HERE, "pest_book.py")
SITE = "Flat 4B Powai"


def slurp(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


class Base(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="pest-book-test-")
        self.addCleanup(shutil.rmtree, self.dir, ignore_errors=True)
        self.store = os.path.join(self.dir, "book.json")

    def run_cli(self, *argv):
        return subprocess.run(
            [sys.executable, CLI, "--store", self.store] + list(argv),
            capture_output=True, text=True)

    def ok(self, *argv):
        r = self.run_cli(*argv)
        self.assertEqual(r.returncode, 0, r.stderr)
        return r.stdout

    def fail(self, *argv):
        r = self.run_cli(*argv)
        self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
        self.assertEqual(r.stdout, "")
        return r.stderr

    def treat(self, on="2026-06-10", pest="cockroach", days="90", site=SITE, cost="2,800"):
        args = ["treat", site, "--on", on, "--pest", pest, "--company", "CleanShield",
                "--cost", cost]
        if days is not None:
            args += ["--promised-days", days]
        return self.ok(*args)

    def sight(self, on, pest="cockroach", site=SITE, where=None):
        args = ["sighting", site, "--on", on, "--pest", pest]
        if where:
            args += ["--where", where]
        return self.ok(*args)

    def data(self):
        with open(self.store, encoding="utf-8") as f:
            return json.load(f)


class ParseTests(unittest.TestCase):
    def test_date(self):
        self.assertEqual(pb.parse_date("2026-12-08"), datetime.date(2026, 12, 8))
        for bad in ("08-12-2026", "2026-13-01", "", "2026-02-30"):
            with self.assertRaises(argparse.ArgumentTypeError):
                pb.parse_date(bad)

    def test_paise(self):
        self.assertEqual(pb.parse_paise("2,800"), 280000)
        self.assertEqual(pb.parse_paise("99.5"), 9950)
        self.assertEqual(pb.parse_paise("0"), 0)
        for bad in ("-1", "1.234", "abc", "", "1e3"):
            with self.assertRaises(argparse.ArgumentTypeError):
                pb.parse_paise(bad)

    def test_days(self):
        self.assertEqual(pb.parse_days("0"), 0)
        self.assertEqual(pb.parse_days("90"), 90)
        for bad in ("-5", "1.5", "ninety", ""):
            with self.assertRaises(argparse.ArgumentTypeError):
                pb.parse_days(bad)

    def test_nonblank_collapses_spaces(self):
        self.assertEqual(pb.parse_nonblank("  Flat   4B  "), "Flat 4B")
        with self.assertRaises(argparse.ArgumentTypeError):
            pb.parse_nonblank("   ")

    def test_fmt(self):
        self.assertEqual(pb.fmt(280000), "Rs 2800.00")
        self.assertEqual(pb.fmt(5), "Rs 0.05")

    def test_norm(self):
        self.assertEqual(pb.norm("  Flat   4B Powai "), pb.norm("flat 4b powai"))


class StoreTests(Base):
    def test_init_and_double_init(self):
        self.assertIn("created pest-book store", self.ok("init"))
        self.assertIn("already exists", self.fail("init"))

    def test_missing_store(self):
        self.assertIn("run init first", self.fail("list"))

    def test_corrupt_store(self):
        with open(self.store, "w") as f:
            f.write("{not json")
        self.assertIn("cannot read store", self.fail("list"))

    def test_wrong_kind_of_store(self):
        with open(self.store, "w") as f:
            json.dump({"version": 1, "quotes": []}, f)
        self.assertIn("not a pest-book store", self.fail("list"))

    def test_atomic_replace_keeps_old_store(self):
        self.ok("init")
        before = slurp(self.store)
        data = pb.load(self.store)
        data["treatments"].append({"id": 99})
        with mock.patch("pest_book.os.replace", side_effect=OSError("disk gone")):
            with self.assertRaises(OSError):
                pb.save(self.store, data)
        self.assertEqual(slurp(self.store), before)
        self.assertEqual([n for n in os.listdir(self.dir) if n.endswith(".tmp")], [])

    def test_save_leaves_no_temp_file(self):
        self.ok("init")
        self.treat()
        self.assertEqual(os.listdir(self.dir), ["book.json"])


class TreatTests(Base):
    def test_treat_output_with_period(self):
        self.ok("init")
        out = self.treat()
        self.assertIn("treatment #1: cockroach at Flat 4B Powai on 2026-06-10", out)
        self.assertIn("Rs 2800.00", out)
        self.assertIn("promised protection 90 days, through 2026-09-08", out)

    def test_treat_without_period(self):
        self.ok("init")
        out = self.treat(days=None)
        self.assertIn("no protection period recorded", out)

    def test_ids_increase(self):
        self.ok("init")
        self.treat()
        out = self.treat(on="2026-10-01")
        self.assertIn("treatment #2", out)

    def test_bad_inputs_exit_2_and_change_nothing(self):
        self.ok("init")
        before = slurp(self.store)
        for argv in (
            ["treat", SITE, "--on", "2026-13-01", "--pest", "ant", "--company", "X", "--cost", "1"],
            ["treat", SITE, "--on", "2026-06-10", "--pest", "ant", "--company", "X", "--cost", "-1"],
            ["treat", SITE, "--on", "2026-06-10", "--pest", " ", "--company", "X", "--cost", "1"],
            ["treat", SITE, "--on", "2026-06-10", "--pest", "ant", "--company", "X", "--cost", "1",
             "--promised-days", "-3"],
        ):
            r = self.run_cli(*argv)
            self.assertEqual(r.returncode, 2, argv)
        self.assertEqual(slurp(self.store), before)


class SightingTests(Base):
    def setUp(self):
        super().setUp()
        self.ok("init")
        self.treat()

    def test_inside_on_day_zero(self):
        self.assertIn("day 0 after treatment #1 (INSIDE", self.sight("2026-06-10"))

    def test_inside_on_last_day(self):
        self.assertIn("day 90 after treatment #1 (INSIDE the promised 90 days)",
                      self.sight("2026-09-08"))

    def test_after_on_next_day(self):
        self.assertIn("day 91 after treatment #1 (after the promised 90 days)",
                      self.sight("2026-09-09"))

    def test_case_and_spacing_ignored(self):
        out = self.sight("2026-07-01", pest="  COCKROACH ", site="flat   4b POWAI")
        self.assertIn("day 21 after treatment #1", out)

    def test_other_pest_has_no_treatment(self):
        out = self.sight("2026-07-01", pest="termite")
        self.assertIn("no earlier treatment for this pest at this site", out)

    def test_other_site_has_no_treatment(self):
        out = self.sight("2026-07-01", site="Shop 2")
        self.assertIn("no earlier treatment", out)

    def test_sighting_before_treatment_is_unmatched(self):
        out = self.sight("2026-06-09")
        self.assertIn("no earlier treatment", out)

    def test_no_period_recorded(self):
        self.treat(on="2026-11-01", pest="ant", days=None)
        out = self.sight("2026-11-05", pest="ant")
        self.assertIn("no protection period recorded", out)
        self.assertNotIn("INSIDE", out)

    def test_zero_days_is_no_period(self):
        self.treat(on="2026-11-01", pest="ant", days="0")
        out = self.sight("2026-11-01", pest="ant")
        self.assertIn("no protection period recorded", out)

    def test_retreatment_takes_over_later_sightings(self):
        self.treat(on="2026-08-01", days="30")
        first = self.sight("2026-07-20")
        second = self.sight("2026-08-10")
        self.assertIn("treatment #1", first)
        self.assertIn("day 9 after treatment #2 (INSIDE the promised 30 days)", second)

    def test_same_day_two_treatments_latest_id_wins(self):
        self.treat(on="2026-08-01", days="10")
        self.treat(on="2026-08-01", days="20")
        out = self.sight("2026-08-02")
        self.assertIn("treatment #3", out)


class CheckTests(Base):
    def setUp(self):
        super().setUp()
        self.ok("init")
        self.treat()
        self.sight("2026-07-02", where="kitchen sink")
        self.sight("2026-09-20", where="under fridge")

    def test_counts_and_period_ended(self):
        out = self.ok("check", SITE, "--as-of", "2026-09-25")
        self.assertIn("ended 17 day(s) ago", out)
        self.assertIn("sightings since: 2 (inside promised period: 1)", out)
        self.assertIn("2026-07-02 day 22 kitchen sink (inside)", out)
        self.assertIn("2026-09-20 day 102 under fridge (after)", out)

    def test_period_still_running(self):
        out = self.ok("check", SITE, "--as-of", "2026-07-10")
        self.assertIn("day 30, 60 day(s) left", out)
        self.assertIn("sightings since: 1 (inside promised period: 1)", out)

    def test_last_day_has_zero_left(self):
        out = self.ok("check", SITE, "--as-of", "2026-09-08")
        self.assertIn("0 day(s) left", out)

    def test_later_sightings_hidden_by_as_of(self):
        out = self.ok("check", SITE, "--as-of", "2026-07-02")
        self.assertIn("sightings since: 1", out)
        self.assertNotIn("under fridge", out)

    def test_treatment_after_as_of_skipped(self):
        out = self.ok("check", SITE, "--as-of", "2026-06-01")
        self.assertIn("dated after the as-of date, skipped", out)

    def test_unmatched_sightings_listed(self):
        self.sight("2026-08-01", pest="termite")
        out = self.ok("check", SITE, "--as-of", "2026-09-25")
        self.assertIn("sightings with no earlier treatment for that pest: 1", out)
        self.assertIn("2026-08-01 termite", out)

    def test_unknown_site(self):
        self.assertIn("no treatments recorded for site", self.fail("check", "Nowhere", "--as-of", "2026-09-25"))

    def test_as_of_is_required(self):
        r = self.run_cli("check", SITE)
        self.assertEqual(r.returncode, 2)


class FollowupTests(Base):
    def setUp(self):
        super().setUp()
        self.ok("init")
        self.treat()

    def test_overdue_after_due_date(self):
        self.ok("followup", "1", "--due", "2026-07-10")
        out = self.ok("check", SITE, "--as-of", "2026-07-11")
        self.assertIn("follow-up 1 was due 2026-07-10, no visit recorded", out)

    def test_not_overdue_on_due_date(self):
        self.ok("followup", "1", "--due", "2026-07-10")
        out = self.ok("check", SITE, "--as-of", "2026-07-10")
        self.assertNotIn("no visit recorded", out)

    def test_visited_clears_overdue(self):
        self.ok("followup", "1", "--due", "2026-07-10")
        self.ok("visited", "1", "1", "--on", "2026-07-20")
        out = self.ok("check", SITE, "--as-of", "2026-08-01")
        self.assertNotIn("no visit recorded", out)

    def test_visited_twice_rejected(self):
        self.ok("followup", "1", "--due", "2026-07-10")
        self.ok("visited", "1", "1", "--on", "2026-07-20")
        self.assertIn("already visited", self.fail("visited", "1", "1", "--on", "2026-07-21"))

    def test_followup_before_treatment_rejected(self):
        self.assertIn("before the treatment date", self.fail("followup", "1", "--due", "2026-06-09"))

    def test_visit_before_treatment_rejected(self):
        self.ok("followup", "1", "--due", "2026-07-10")
        self.assertIn("before the treatment date", self.fail("visited", "1", "1", "--on", "2026-06-09"))

    def test_unknown_treatment_and_followup(self):
        self.assertIn("no treatment #7", self.fail("followup", "7", "--due", "2026-07-10"))
        self.assertIn("has no follow-up 3", self.fail("visited", "1", "3", "--on", "2026-07-10"))


class SheetTests(Base):
    def setUp(self):
        super().setUp()
        self.ok("init")
        self.ok("treat", SITE, "--on", "2026-06-10", "--pest", "cockroach", "--company",
                "CleanShield", "--cost", "2800", "--promised-days", "90",
                "--method", "gel baiting", "--promise", "no roaches for 3 months")
        self.ok("followup", "1", "--due", "2026-07-10")
        self.sight("2026-07-02", where="kitchen sink")

    def test_sheet_contents(self):
        out = self.ok("sheet", "1", "--as-of", "2026-09-25")
        for line in ("Company: CleanShield", "Method: gel baiting", "Charged: Rs 2800.00",
                     "Protection promised: 90 days, through 2026-09-08",
                     "As promised (my note): no roaches for 3 months",
                     "- 2026-07-02, day 22, kitchen sink",
                     "- due 2026-07-10, no visit recorded",
                     "These are my own dated notes."):
            self.assertIn(line, out)

    def test_sheet_without_sightings(self):
        out = self.ok("sheet", "1", "--as-of", "2026-06-20")
        self.assertIn("- none recorded", out)

    def test_sheet_before_treatment_rejected(self):
        self.assertIn("after the as-of date", self.fail("sheet", "1", "--as-of", "2026-06-01"))

    def test_list(self):
        out = self.ok("list")
        self.assertIn("#1 2026-06-10 | Flat 4B Powai | cockroach | CleanShield | Rs 2800.00 | 1 sighting(s)", out)

    def test_list_empty(self):
        os.remove(self.store)
        self.ok("init")
        self.assertEqual(self.ok("list"), "no treatments\n")


class MainTests(unittest.TestCase):
    def test_main_returns_zero_and_writes(self):
        d = tempfile.mkdtemp(prefix="pest-book-main-")
        self.addCleanup(shutil.rmtree, d, ignore_errors=True)
        buf = io.StringIO()
        rc = pb.main(["--store", os.path.join(d, "s.json"), "init"], out=buf)
        self.assertEqual(rc, 0)
        self.assertIn("created pest-book store", buf.getvalue())


if __name__ == "__main__":
    unittest.main()
