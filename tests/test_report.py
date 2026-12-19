"""Run with: python3 -m unittest discover -s tests

Most tests write a small set of files, run the real program and read what it prints.
Expected numbers are worked out by hand, with the sum in a comment.
"""
import contextlib, io, itertools, json, shutil, sys, tempfile, unittest
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "reporting"))
import load, report  # noqa: E402

COLUMNS = dict(practice="Practice Name", month="Month", export_date="Export Date", service_line="Service", visits="Visits",
               new_patients="New Patients", no_shows="No Shows", scheduled="Scheduled", charges="Charges",
               collections="Collections", provider_days="Provider Days", ending_ar="Ending AR")
HEAD = ",".join(COLUMNS.values())
DEFS = {k: {"name": f"{k}_a", "meaning": f"the usual meaning of {k}"} for k in load.DEFINED}
DEFS["charges"]["basis"] = DEFS["ending_ar"]["basis"] = "gross"
NEXT = {"2026-01": "2026-02-05", "2026-02": "2026-03-05", "2026-03": "2026-04-05"}
# One month: General 100 visits + Skin 60 = 160, and so on down to the TOTAL row.
GENERAL, SKIN, TOTAL = "General,100,20,15,130,10000,8000,10,9000", "Skin,60,30,12,85,6000,4000,6,5000", "TOTAL,160,50,27,215,16000,12000,16,14000"


def rows(name, month, *lines, day=None, head=HEAD):
    return "\n".join([head] + [f"{name},{month},{day or NEXT[month]},{x}" for x in lines]) + "\n"


def plain(name, month, **kw):
    return rows(name, month, GENERAL, SKIN, TOTAL, **kw)


def mapping(pid, name, **changes):
    return {"practice_id": pid, "practice_name": name, "aliases": [], "currency": "USD",
            "date_format": "YYYY-MM-DD", "service_lines": ["General", "Skin"],
            "columns": COLUMNS, "ignored_columns": {}, "definitions": DEFS} | changes


def defs(**changes):
    return DEFS | changes


class Case(unittest.TestCase):
    def run_it(self, files, practices=None, end="2026-01", config=None, owned=None, args=()):
        practices = practices or [mapping("a", "Alpha")]
        with tempfile.TemporaryDirectory() as tmp:
            for sub in ("mappings", "exports"):
                (Path(tmp) / sub).mkdir()
            setup = {"report_start": "2026-01", "report_end": end, "due_day": 10, "closed_months": {},
                     "practices": [{"practice_id": p["practice_id"], "first_month_owned": (owned or {}).get(p["practice_id"])} for p in practices]}
            (Path(tmp) / "config.json").write_text(json.dumps(setup | (config or {})))
            for p in practices:
                (Path(tmp) / "mappings" / f"{p['practice_id']}.json").write_text(json.dumps(p))
            for name, content in files.items():
                (Path(tmp) / "exports" / name).write_bytes(content if isinstance(content, bytes) else content.encode())
            return self.call("--data-dir", tmp, *args)

    def call(self, *args):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = report.main(list(args))
        self.text = out.getvalue()
        return code

    def has(self, *lines):
        for line in lines:
            self.assertIn("\n" + line + "\n", "\n" + self.text)

    def lacks(self, *texts):
        for text in texts:
            self.assertNotIn(text, self.text)

    def stopped(self, code, *texts):
        self.assertEqual(code, 2, self.text)
        self.assertTrue(self.text.startswith("STOPPED. No numbers were printed.\n"), self.text)
        self.lacks("Visits =", "$")
        for text in texts:
            self.assertIn(text, self.text)

    def unused(self, reason, files, name="a_2026-01.csv", **kw):
        """The file is refused with this reason, and its month is reported as missing."""
        code = self.run_it({"a_2026-02.csv": plain("Alpha", "2026-02")} | files, end="2026-02", **kw)
        self.assertEqual(code, 0, self.text)
        self.has("  - Alpha: 2026-01")
        self.assertIn(f"  - {name}: not used. {reason}", self.text)
        self.assertIn("    Alpha                     160  [INCOMPLETE, missing: 2026-01", self.text)


class Numbers(Case):
    def test_clean_report_is_exactly_this(self):
        two = [mapping("a", "Alpha"), mapping("b", "Beta")]
        beta = rows("Beta", "2026-01", "General,200,40,30,250,20000,15000,20,22000", "Skin,40,20,11,65,4000,3000,4,2000", "TOTAL,240,60,41,315,24000,18000,24,24000")
        closed = {"2026-01": {"a": dict(zip(load.COUNTS + ("charges", "collections", "provider_days", "ending_ar"), (160, 50, 27, 215, "16000", "12000", "16", "14000")))}}
        self.assertEqual(self.run_it({"a_2026-01.csv": plain("Alpha", "2026-01"), "b_2026-01.csv": beta}, two, config={"closed_months": closed}), 0)
        # Visits 160 + 240 = 400. New 50 + 60 = 110. No-shows 27/215 = 12.56%, 41/315 = 13.02%, together 68/530 = 12.83%.
        # Collections 12,000 + 18,000 = 30,000. Per visit 12,000/160 = 75, 18,000/240 = 75, 30,000/400 = 75.
        # Per provider day 12,000/16 = 750, 18,000/24 = 750, 30,000/40 = 750.
        # Days: 14,000/(16,000/31) = 27.125. 24,000/(24,000/31) = 31. Together 38,000/(40,000/31) = 29.45.
        self.assertEqual(self.text, """Practice report, 2026-01 to 2026-01
Files in exports/: 2. Used: 2. Not used: 0.

Practices that count differently are listed apart and never added together.

Visits
  Visits = the usual meaning of visits (visits_a)
    Alpha                     160
    Beta                      240
    These 2 together          400

New patients
  New patients = the usual meaning of new_patients (new_patients_a)
    Alpha                     50
    Beta                      60
    These 2 together          110

No-show rate
  No-shows = the usual meaning of no_shows (no_shows_a)
  Scheduled = the usual meaning of scheduled (scheduled_a)
    Alpha                     12.6%  (27 of 215)
    Beta                      13.0%  (41 of 315)
    These 2 together          12.8%  (68 of 530)

Collections
  Collections = the usual meaning of collections (collections_a)
    Alpha                     $12,000.00
    Beta                      $18,000.00
    These 2 together          $30,000.00

Collections per visit
  Collections = the usual meaning of collections (collections_a)
  Visits = the usual meaning of visits (visits_a)
    Alpha                     $75.00
    Beta                      $75.00
    These 2 together          $75.00

Collections per provider day
  Collections = the usual meaning of collections (collections_a)
  Provider days = the usual meaning of provider_days (provider_days_a)
    Alpha                     $750.00
    Beta                      $750.00
    These 2 together          $750.00

Days to collect
  Ending A/R = the usual meaning of ending_ar (ending_ar_a)
  Charges = the usual meaning of charges (charges_a)
    Alpha                     27.1 days
    Beta                      31.0 days
    These 2 together          29.5 days

Service lines
  Each practice uses its own definitions. Don't compare rows between practices.
  Alpha
                                      Visits    New  No-shows  Scheduled    Collections
    General                              100     20        15        130      $8,000.00
    Skin                                  60     30        12         85      $4,000.00
  Beta
                                      Visits    New  No-shows  Scheduled    Collections
    General                              200     40        30        250     $15,000.00
    Skin                                  40     20        11         65      $3,000.00
""")

    def test_different_definitions_are_never_added(self):
        other = mapping("b", "Beta", definitions=defs(visits={"name": "in_person", "meaning": "visits in person only here"}))
        self.run_it({"a_2026-01.csv": plain("Alpha", "2026-01"), "b_2026-01.csv": plain("Beta", "2026-01").replace(",100,", ",101,").replace(",160,", ",161,")}, [mapping("a", "Alpha"), other])
        visits, per_visit = self.text.split("\nVisits\n")[1].split("\n\n")[0], self.text.split("\nCollections per visit\n")[1].split("\n\n")[0]
        self.assertNotIn("together", visits + per_visit)
        self.assertIn("Visits = visits in person only here (in_person)\n    Beta                      161", visits)
        self.has("    These 2 together          $24,000.00")  # collections still share a definition: 12,000 + 12,000

    def test_rates_need_the_same_definition_for_every_part(self):
        files = {"a_2026-01.csv": plain("Alpha", "2026-01"), "b_2026-01.csv": plain("Beta", "2026-01").replace(",8000,", ",8001,").replace(",12000,", ",12001,")}
        for part, titles in {"scheduled": ["No-show rate"], "no_shows": ["No-show rate"], "visits": ["Visits", "Collections per visit"],
                             "collections": ["Collections", "Collections per visit", "Collections per provider day"],
                             "provider_days": ["Collections per provider day"], "charges": ["Days to collect"], "ending_ar": ["Days to collect"],
                             "new_patients": ["New patients"]}.items():
            other = DEFS[part] | {"name": "other", "meaning": "something else is counted here"}
            self.run_it(files, [mapping("a", "Alpha"), mapping("b", "Beta", definitions=defs(**{part: other}))])
            apart = [b.split("\n")[0] for b in self.text.split("\n\n") if " = " in b and "together" not in b]
            self.assertEqual(apart, titles, part)
            self.assertEqual(self.text.count("= something else is counted here (other)"), len(titles))

    def test_month_with_money_but_no_counts(self):
        # 24,000 in collections over 160 visits looks like 150 a visit. With February's visits it would be 75.
        empty = rows("Alpha", "2026-02", "General,0,0,0,0,10000,8000,10,9100", "Skin,0,0,0,0,6000,4000,6,5000", "TOTAL,0,0,0,0,16000,12000,16,14100")
        few = empty.replace("General,0,0,0,0", "General,9,1,1,9").replace("TOTAL,0,0,0,0", "TOTAL,9,1,1,9")
        for february in (empty, few):
            self.run_it({"a_2026-01.csv": plain("Alpha", "2026-01"), "a_2026-02.csv": february}, end="2026-02")
            self.assertRegex(self.text, r"Alpha +\$14\d\.\d\d|Alpha +\$150\.00")
            for block in self.text.split("\n\n"):
                if block.split("\n")[0] in ("Visits", "New patients", "Collections per visit"):
                    self.assertIn("  [fewer than 11 visits but money sent: 2026-02]", block)
                if block.startswith("No-show rate"):
                    self.assertIn("  [fewer than 11 scheduled but money sent: 2026-02]", block)
                if block.startswith("Collections per provider day"):
                    self.assertNotIn("fewer", block)
            self.has("  - Alpha 2026-02: money was sent, but fewer than 11 visits. Is the count missing?")
        self.run_it({"a_2026-01.csv": plain("Alpha", "2026-01")})
        self.lacks("fewer")

    def test_more_new_patients_than_visits(self):
        self.run_it({"a_2026-01.csv": rows("Alpha", "2026-01", GENERAL.replace("100,20", "100,200"), SKIN)})
        self.has("  - Alpha 2026-01: more new patients than visits. Does one of them count something else?")
        self.assertIn("    Alpha                     230  [no TOTAL to check: 2026-01; more new patients than visits: 2026-01]", self.text)

    def test_missing_month_changes_no_rate_and_is_marked_everywhere(self):
        two = [mapping("a", "Alpha"), mapping("b", "Beta")]
        files = {f"{p}_{m}.csv": plain(n, m) for p, n in (("a", "Alpha"), ("b", "Beta")) for m in NEXT if (p, m) != ("a", "2026-02")}
        self.assertEqual(self.run_it(files, two, end="2026-03"), 0)
        self.has("Missing months", "  - Alpha: 2026-02")
        for title in ("Visits", "New patients", "No-show rate", "Collections", "Collections per visit", "Collections per provider day", "Days to collect"):
            block = self.text.split(f"\n{title}\n")[1].split("\n\n")[0].splitlines()
            alpha, group = (next(x for x in block if x.startswith(f"    {who}")) for who in ("Alpha", "These 2 together"))
            self.assertIn("[INCOMPLETE, missing: 2026-02", alpha)
            self.assertIn("[INCOMPLETE: Alpha", group)
        # Alpha has 2 months: 24,000 / 32 days = 750. A/R can't be trusted with a gap, so there are no days to collect.
        self.assertIn("    Alpha                     $750.00  [INCOMPLETE", self.text)
        self.assertIn("    Alpha                     not calculated (needs every month)", self.text)
        self.assertIn("    These 2 together          not calculated  [INCOMPLETE", self.text)
        self.assertIn("\n  Alpha  [INCOMPLETE, missing: 2026-02", self.text.split("\nService lines\n")[1])

    def test_practice_without_files(self):
        self.assertEqual(self.run_it({"a_2026-01.csv": plain("Alpha", "2026-01")}, [mapping("a", "Alpha"), mapping("b", "Beta")]), 0)
        self.has("  - Beta: 2026-01 (no files used at all)", "    Beta                      no data  [INCOMPLETE, missing: 2026-01]", "    These 2 together          160  [INCOMPLETE: Beta]")

    def test_nothing_usable(self):
        self.assertEqual(self.run_it({}), 1)
        self.has("No file could be used, so there are no numbers.", "  - Alpha: 2026-01 (no files used at all)")
        self.lacks("Visits =")

    def test_practice_bought_mid_year(self):
        files = {f"{p}_{m}.csv": plain(n, m) for p, n in (("a", "Alpha"), ("b", "Beta")) for m in NEXT}
        self.run_it(files, [mapping("a", "Alpha"), mapping("b", "Beta")], end="2026-03", owned={"b": "2026-03"})
        # Alpha 3 x 160 = 480. Beta only March = 160. Together 640.
        self.assertIn("    Beta                      160  [counted only from: 2026-03", self.text)
        self.assertRegex(self.text, r"    These 2 together          640  \[.*part of the period only: Beta\]")
        self.has("  - b_2026-02.csv: not used. It's from before the practice was bought")
        self.lacks("Missing months", "INCOMPLETE")
        self.run_it(files, [mapping("a", "Alpha"), mapping("b", "Beta")], end="2026-03", owned={"b": "2026-01"})
        self.lacks("part of the period", "counted only")  # owned for the whole report
        self.run_it(files, [mapping("a", "Alpha"), mapping("b", "Beta")], end="2026-02", owned={"b": "2026-03"})
        self.has("    Beta                      not owned in this period", "  - b_2026-03.csv: not used. It's outside the report period")
        self.lacks("together ")

    def test_days_to_collect_needs_matching_fresh_data(self):
        net = mapping("a", "Alpha", definitions=defs(ending_ar=DEFS["ending_ar"] | {"basis": "net"}))
        self.run_it({"a_2026-01.csv": plain("Alpha", "2026-01")}, [net])
        self.has("    Alpha                     not calculated (net A/R doesn't fit gross charges)")
        without = mapping("a", "Alpha", definitions=defs(ending_ar=None), columns=COLUMNS | {"ending_ar": None})
        self.run_it({"a_2026-01.csv": "\n".join(x.rsplit(",", 1)[0] for x in plain("Alpha", "2026-01").splitlines())}, [without])
        self.has("    Alpha                     not calculated (this practice doesn't send ending A/R)", "    Alpha                     160")
        self.run_it({"a_2026-01.csv": plain("Alpha", "2026-01"), "a_2026-02.csv": plain("Alpha", "2026-02").replace("100,20", "110,20").replace("160,50", "170,50")}, end="2026-02")
        # A/R 14,000 both times. 14,000 / (32,000 / 59 days) = 25.8.
        self.has("    Alpha                     25.8 days  [A/R same as the month before: 2026-02]")
        self.run_it({"a_2026-01.csv": rows("Alpha", "2026-01", GENERAL.replace("9000", "-9000"), SKIN.replace("5000", "1000"))})
        self.assertIn("not calculated (charges or A/R are zero or less)", self.text)

    def test_zero_is_kept_and_marked(self):
        self.run_it({"a_2026-01.csv": rows("Alpha", "2026-01", GENERAL.replace(",10,", ",0,"), SKIN.replace(",6,", ",0,"))})
        self.assertIn("    Alpha                     not calculated (no provider days)  [no TOTAL to check: 2026-01; 0 provider days: 2026-01]", self.text)


class Files(Case):
    def test_total_that_does_not_match(self):
        bad = plain("Alpha", "2026-01").replace("16000,12000", "16000,12500").replace("TOTAL,160", "TOTAL,163")
        self.run_it({"a_2026-01.csv": bad, "b_2026-01.csv": plain("Beta", "2026-01").replace(",8000,", ",8001,").replace(",12000,", ",12001,")}, [mapping("a", "Alpha"), mapping("b", "Beta")])
        note = "  [doesn't match its own TOTAL: "
        self.has("  - Alpha 2026-01: service lines and the practice's own TOTAL row disagree on collections ($12,000.00 against $12,500.00). The report uses the service lines",
                 "  - Alpha 2026-01: service lines and the practice's own TOTAL row disagree on visits. The report uses the service lines",
                 f"    Alpha                     160{note}2026-01]", f"    Alpha                     $12,000.00{note}2026-01]", f"    Alpha                     $75.00{note}2026-01]",
                 f"    Alpha                     $750.00{note}2026-01]", f"    These 2 together          $24,001.00{note}Alpha]", f"  Alpha{note}2026-01]",
                 "    Alpha                     50", "    Beta                      $12,001.00")  # new patients agree, and so does Beta

    def test_total_row_that_is_too_low(self):
        self.run_it({"a_2026-01.csv": plain("Alpha", "2026-01").replace("16000,12000", "16000,11500")})
        self.has("  - Alpha 2026-01: service lines and the practice's own TOTAL row disagree on collections ($12,000.00 against $11,500.00). The report uses the service lines",
                 "    Alpha                     $12,000.00  [doesn't match its own TOTAL: 2026-01]")

    def test_dates_the_way_excel_writes_them(self):
        good = plain("Alpha", "2026-01")
        for month in ("Jan-26", "JAN-2026", "January 2026", "1/2026", "01/2026", "2026-01"):
            self.run_it({"a_2026-01.csv": good.replace("Alpha,2026-01", "Alpha," + month)})
            self.has("    Alpha                     160")
        for text in ("26-Jan", "1/26", "1/1/2026", "Janu-26", "13/2026", "2026-13", "May-", "2026"):
            self.assertRaises(load.Unusable, load.read_month, text)
        self.assertEqual([load.read_date("3/2/2026", x).isoformat() for x in ("M/D/YYYY", "D/M/YYYY")], ["2026-03-02", "2026-02-03"])
        self.assertEqual(load.read_date("2026-03-02", "D/M/YYYY").isoformat(), "2026-03-02")
        for text, style in (("3/2/2026", "YYYY-MM-DD"), ("13/2/2026", "M/D/YYYY"), ("3/2/26", "M/D/YYYY"), ("3.2.2026", "D/M/YYYY")):
            self.assertRaises(load.Unusable, load.read_date, text, style)
        # 2/20/2026 is 10 days late in February. Read the other way round it wouldn't exist.
        self.run_it({"a_2026-01.csv": good.replace("2026-02-05", "2/20/2026")}, [mapping("a", "Alpha", date_format="M/D/YYYY")])
        self.has("  - Alpha 2026-01: arrived late, exported 2026-02-20, 10 day(s) after the due date")

    def test_missing_total_row(self):
        self.run_it({"a_2026-01.csv": rows("Alpha", "2026-01", GENERAL, SKIN)})
        self.has("  - Alpha 2026-01: no TOTAL row, so nothing confirms the file is whole", "    Alpha                     160  [no TOTAL to check: 2026-01]")

    def test_missing_service_line(self):
        self.run_it({"a_2026-01.csv": rows("Alpha", "2026-01", GENERAL, GENERAL.replace("General", "TOTAL"))})
        self.has("  - Alpha 2026-01: no row for Skin. A line with nothing to report should be sent as 0", "    Alpha                     100  [a service line has no row: 2026-01]")

    def test_restated_closed_month(self):
        newer = rows("Alpha", "2026-01", GENERAL.replace("8000", "8500").replace("100,", "103,"), SKIN, TOTAL.replace("12000", "12500").replace("160,", "163,"), day="2026-02-20")
        locked = dict(visits=160, new_patients=50, no_shows=27, scheduled=215, charges="16000", collections="12000", provider_days="16.0", ending_ar="14000.00")
        for closed in ({"2026-01": {"a": locked}, "2025-12": {"a": locked}}, {}):
            self.run_it({"a_2026-01.csv": plain("Alpha", "2026-01"), "a_2026-01_restated.csv": newer}, config={"closed_months": closed})
            self.has("  - a_2026-01.csv: replaced by the newer a_2026-01_restated.csv", "Files in exports/: 2. Used: 1. Not used: 1.",
                     "  - Alpha 2026-01: restated on 2026-02-20. Changed: visits, collections from $12,000.00 to $12,500.00")
            if closed:
                self.has("  - Alpha 2026-01: closed month changed. Changed: visits, collections from $12,000.00 to $12,500.00",
                         "    Alpha                     $12,500.00  [closed month changed: 2026-01]", "    Alpha                     50",
                         "  - Alpha 2025-12: closed month, but no file was used to compare it with")
            else:
                self.has("  - No closed months are listed in config.json, so a changed old month can't be noticed", "    Alpha                     $12,500.00")

    def test_exact_copy_counts_once(self):
        copy = plain("Alpha", "2026-01").splitlines()
        copy = "\n".join([copy[0], copy[2].replace("4000", '"$4,000.00"'), copy[1], copy[3]])  # other order, other number format
        self.run_it({"a_2026-01.csv": plain("Alpha", "2026-01"), "a_2026-01_copy.csv": copy})
        self.has("  - a_2026-01_copy.csv: exact copy of a_2026-01.csv, counted once", "    Alpha                     160")
        # An old version sent again later is the newest version.
        changed = plain("Alpha", "2026-01", day="2026-02-06").replace(",100,", ",105,").replace(",160,", ",165,")
        self.run_it({"a_2026-01.csv": plain("Alpha", "2026-01"), "a_2026-01_2.csv": changed, "a_2026-01_3.csv": plain("Alpha", "2026-01", day="2026-02-07")})
        self.has("    Alpha                     160")

    def test_same_date_different_numbers(self):
        self.unused("Files for Alpha 2026-01 have the same export date but different numbers",
                    {"a_2026-01.csv": plain("Alpha", "2026-01"), "a_2026-01_v2.csv": plain("Alpha", "2026-01").replace("8000", "8001")})

    def test_unreadable_correction_removes_the_month(self):
        for name in ("a_2026-01_restated.csv", "A_2026-01_restated.xlsx"):
            self.unused("Another file for the same month couldn't be used, and it may be the correction", {"a_2026-01.csv": plain("Alpha", "2026-01"), name: b"PK\x03\x04\xff"})

    def test_late_is_after_the_due_day(self):
        self.run_it({"a_2026-01.csv": plain("Alpha", "2026-01", day="2026-02-11")})
        self.has("  - Alpha 2026-01: arrived late, exported 2026-02-11, 1 day(s) after the due date")
        self.run_it({"a_2026-01.csv": plain("Alpha", "2026-01", day="2026-02-10")})
        self.lacks("late")
        # A correction after the due day doesn't make the month late. The first file was on time.
        self.run_it({"a_2026-01.csv": plain("Alpha", "2026-01"), "a_2026-01_restated.csv": plain("Alpha", "2026-01", day="2026-03-01").replace("8000", "8001").replace("12000", "12001")})
        self.has("  - a_2026-01.csv: replaced by the newer a_2026-01_restated.csv")
        self.lacks("late")

    def test_repeated_numbers(self):
        self.run_it({"a_2026-01.csv": plain("Alpha", "2026-01"), "a_2026-02.csv": plain("Alpha", "2026-02").replace("9000", "9100").replace("14000", "14100")}, end="2026-02")
        self.has("  - Alpha 2026-02: exactly the same numbers as Alpha 2026-01. One of them may be the wrong file", "    Alpha                     320  [repeated numbers: 2026-01, 2026-02]")

    def test_year_to_date_files_are_questioned(self):
        def month(m, n):  # n months added up in one file
            return rows("Alpha", m, f"General,{100 * n},{20 * n},{15 * n},{130 * n},{10000 * n},{8000 * n},{10 * n},9000", f"Skin,{60 * n},{30 * n},{12 * n},{85 * n},{6000 * n},{4000 * n},{6 * n},500{n}")
        question = "  - Alpha 2026: every number is higher each month. Are these year-to-date totals instead of one month?"
        self.run_it({f"a_{m}.csv": month(m, n) for n, m in enumerate(NEXT, 1)}, end="2026-03")
        self.has(question)
        for title in report.METRICS:
            block = self.text.split(f"\n{title[0]}\n")[1].split("\n\n")[0]
            self.assertRegex(block, r"    Alpha .*may be year-to-date totals: 2026")
        self.run_it({f"a_{m}.csv": month(m, n) for n, m in zip((1, 3, 2), NEXT)}, end="2026-03")
        self.lacks("year-to-date")
        steady = {f"a_{m}.csv": month(m, n).replace(f",{10 * n},9000", ",10,9000").replace(f",{6 * n},500", ",6,500") for n, m in enumerate(NEXT, 1)}
        self.run_it(steady, end="2026-03")  # more visits on the same provider days is just growth
        self.lacks("year-to-date")

    def test_folders_and_links_are_not_read(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder, link, p = Path(tmp) / "a_2026-01.csv", Path(tmp) / "link.csv", None
            folder.mkdir()
            (Path(tmp) / "real.csv").write_text(plain("Alpha", "2026-01"))
            link.symlink_to(Path(tmp) / "real.csv")
            for path in (folder, link):
                with self.assertRaisesRegex(load.Unusable, "plain .csv file"):
                    load.read_export(path, p, "2026-01", [], [])

    def test_refund_month(self):
        refund = rows("Alpha", "2026-01", GENERAL.replace("8000", '"($5,000.50)"'), SKIN, TOTAL.replace("12000", "-1000.50"))
        self.run_it({"a_2026-01.csv": refund})
        self.has("  - Alpha 2026-01: collections are below zero (-$1,000.50). Counted as sent", "    Alpha                     -$1,000.50")  # 4,000 - 5,000.50

    def test_files_that_are_refused(self):
        good = plain("Alpha", "2026-01")
        for reason, text in {
            "Line 2: visits is blank": good.replace(",100,", ",,"),
            "Line 2: the export date isn't written the way date_format says (YYYY-MM-DD)": good.replace("2026-02-05", "02/05/2026"),
            "Line 2: the month isn't written like 2026-06 or Jun-26": good.replace("Alpha,2026-01,", "Alpha,26-Jan,"),
            "Line 2: the export date doesn't exist": good.replace("2026-02-05", "2026-02-30"),
            "Line 4: the export date isn't": good.replace("2026-02-05,TOTAL", ",TOTAL"),
            "It mixes rows with different export dates": good.replace("2026-02-05,Skin", "2026-02-06,Skin"),
            "It was exported before the month was over": good.replace("2026-02-05", "2026-01-31"),
            "Its export date is in the future": good.replace("2026-02-05", "2199-02-05"),
            "Line 3: the same service line appears twice": good.replace("Skin", "GENERAL"),
            "Line 3: the service line isn't in this practice's list": good.replace("Skin", "Jane Sample"),
            "Line 2: the practice name isn't one of this practice's names": good.replace("Alpha", "Jane Sample"),
            "Line 3: the month isn't the month in the file name": good.replace("2026-01,2026-02-05,Skin", "Feb-26,2026-02-05,Skin"),
            "Line 4: there is a second TOTAL row": good.replace("Skin", "Total"),
            "Line 2: there are more no-shows than scheduled": good.replace(",15,130", ",131,130"),
            "It has a TOTAL row but no service lines": rows("Alpha", "2026-01", TOTAL),
            "Line 2: the number of cells doesn't match": good.replace(",9000", ",9000,1"),
            "It isn't valid CSV (often a quote": good.replace("Alpha,2026-01,2026-02-05,Skin", 'Alpha,2026-01,2026-02-05,"Skin'),
            "It can't be read as UTF-8": ("\ufeff" + good).encode("utf-16-le"),
            "It can't be read as UTF-8 ": good.replace("Skin", "Pr\u00e9").encode("cp1252"),
            "It isn't valid CSV": good.replace("Skin", "Sk\0in"),
            "It has only one column": good.replace(",", ";"),
            "It has no rows": HEAD,
            "No column for ending ar": good.replace(",Ending AR", "").replace(",9000", "").replace(",5000", "").replace(",14000", ""),
            "A column appears twice": "\n".join(x + "," + x.split(",")[4] for x in good.splitlines()),
        }.items():
            with self.subTest(reason):
                self.unused(reason.strip(), {"a_2026-01.csv": text})
                self.lacks("Jane", "Sample")
        with self.subTest("another practice"):
            self.unused("Line 2: the row belongs to Beta", {"a_2026-01.csv": plain("Beta", "2026-01"), "b_2026-01.csv": plain("Beta", "2026-01").replace("8000", "8001")}, practices=[mapping("a", "Alpha"), mapping("b", "Beta")])

    def test_number_formats(self):
        for text, value in {"1,234.50": "1234.50", "$1,234": "1234", "(12.5)": "-12.50", "-$3": "-3", "$-3": "-3", " 7 ": "7", "(0)": "0", "$ 1,200.00 ": "1200", "$(5.00)": "-5"}.items():
            self.assertEqual(str(load.number(text, "collections")), str(load.Decimal(value).quantize(load.Decimal("0.01"))))
        for text in ("1.234", "1.234,50", "12,34", "1234,50", "\u20ac5", "\u00a35", "5 USD", "1e5", "(5", "5)", "(-5)", "--5", "N/A", "-", "", "nan", "\u0661"):
            self.assertRaises(load.Unusable, load.number, text, "collections")
        for text in ("-1", "(1)", "$1", "1.0", "100000"):
            self.assertRaises(load.Unusable, load.number, text, "visits")
        self.assertRaises(load.Unusable, load.number, "-1", "provider_days")
        self.assertEqual(load.number("1,200", "visits"), 1200)


class Stops(Case):
    def test_patient_columns_stop_the_run(self):
        for header in ("pt_dob", "mr_num", "pat_fname", "acct", "PatientDOB", "Pt. Name", "MRN#", "Member ID", "Date of Birth", "E-mail", "Patient", "Phone", "Acct No", "ICD10", "Last Name", "Name", "Claim ID",
                       "Practice Patient Name", "Phone", "Visit ID"):
            with self.subTest(header):
                lines = plain("Alpha", "2026-01").splitlines()
                file = "\n".join([lines[0] + "," + header] + [x + ",Jane Sample 4482913" for x in lines[1:]])
                # In a file before or after a good one, and also when the rest of the file is broken.
                self.stopped(self.run_it({"a_2026-01.csv": plain("Alpha", "2026-01"), "a_2026-02.csv": file + '\n"'}, end="2026-02"), "a_2026-02.csv: column M looks like patient data")
                self.lacks("Jane", "4482913", header)
                self.stopped(self.run_it({}, [mapping("a", "Alpha", ignored_columns={header: "we don't need it"})]), "a.json: ignored_columns: '", "looks like patient data")
                self.stopped(self.run_it({}, [mapping("a", "Alpha", columns=COLUMNS | {"visits": header})]), "a.json: columns.visits: '", "looks like patient data")
        for header in list(COLUMNS.values()) + ["Clinic_ID", "Total_Patient_Encounters", "New_Pt_36m", "Accounts Receivable", "Patients", "Net_AR", "MD_Days", "Image Reads",
                                                "Department Name", "Service Line Name", "Provider Name", "Phone Visits", "Claims"]:
            self.assertFalse(load.looks_like_patient_column(header), header)

    def test_unknown_columns_stop_the_run(self):
        for header in ("Copays", "Capitation", "Refunds", "Jane Sample", ""):
            lines = plain("Alpha", "2026-01").splitlines()
            file = "\n".join([lines[0] + "," + header] + [x + ",250" for x in lines[1:]])
            self.stopped(self.run_it({"a_2026-01.csv": file}), "a_2026-01.csv: column M isn't in the mapping" if header else
                         "a_2026-01.csv: column M has no name. If it's empty, delete the column")
            self.lacks("Jane", "Copays")
        refunds = [mapping("a", "Alpha", ignored_columns={"Refunds": "already taken off collections"})]
        self.assertEqual(self.run_it({"a_2026-01.csv": file.replace("Ending AR,", "Ending AR,REFUNDS")}, refunds), 0)
        self.has("  - Alpha: the column 'Refunds' is ignored by its mapping (already taken off collections)")

    def test_patient_column_in_a_file_with_semicolons(self):
        file = plain("Alpha", "2026-01").replace("Ending AR", "Ending AR,pt_dob").replace(",", ";")
        self.stopped(self.run_it({"a_2026-01.csv": file}), "a_2026-01.csv: column A")

    def test_title_line_above_the_column_names(self):
        self.stopped(self.run_it({"a_2026-01.csv": "Report for Jane" + "," * 11 + "\n" + plain("Alpha", "2026-01")}),
                     "a_2026-01.csv: the first line doesn't hold the column names")
        self.lacks("Jane")

    def test_percentage_is_not_a_count(self):
        self.stopped(self.run_it({"a_2026-01.csv": plain("Alpha", "2026-01").replace("No Shows", "No Shows %")}), "column G isn't in the mapping")
        for header in ("No Shows %", "No Show Rate", "NoShowPct", "No-show percent"):
            self.stopped(self.run_it({}, [mapping("a", "Alpha", columns=COLUMNS | {"no_shows": header})]), "columns.no_shows: '", "looks like a percentage")

    def test_every_problem_is_listed_and_no_odd_file_name_is_printed(self):
        files = {"a_2026-01.csv": plain("Alpha", "2026-01").replace("Visits", "Seen"), "Jane Sample.csv": "x", "a_2026-13.csv": "x", "c_2026-01.csv": plain("Alpha", "2026-01"), "a_2026-02.csv": b"\xff"}
        self.stopped(self.run_it(files, end="2026-02"), "exports/ item 1", "exports/ item 4", "exports/ item 5", "a_2026-01.csv: column E isn't in the mapping", "a_2026-02.csv: not used.")
        self.lacks("Jane")

    def test_setup_mistakes(self):
        two = lambda **kw: [mapping("a", "Alpha"), mapping("b", "Beta", **kw)]
        for reason, kw in {
            "a and b use the definition name 'visits_a' for different things": dict(practices=two(definitions=defs(visits={"name": "visits_a", "meaning": "something else is counted here"}))),
            "use the definition name 'visits_a' for different": dict(practices=two(definitions=defs(new_patients=DEFS["visits"]))),
            "use the definition name 'charges_a' for different": dict(practices=two(definitions=defs(charges=DEFS["charges"] | {"basis": "net"}))),
            "date_format must be one of": dict(practices=two(date_format="MM-DD")),
            "the visits definition needs meaning, name": dict(practices=two(definitions=defs(visits={"name": "visits_a"}))),
            "the visits definition needs meaning": dict(practices=two(definitions=defs(visits={"name": "visits_a", "meaning": " "}))),
            "too short to compare": dict(practices=two(definitions=defs(visits={"name": "visits_b", "meaning": "to be decided"}))),
            "definitions must list exactly": dict(practices=two(definitions={"visits": DEFS["visits"]})),
            "basis must be gross or net": dict(practices=two(definitions=defs(charges=DEFS["charges"] | {"basis": "mixed"}))),
            "every column needs a name": dict(practices=two(columns=COLUMNS | {"visits": None})),
            "the same column is used twice": dict(practices=two(columns=COLUMNS | {"visits": "scheduled"})),
            "ending_ar has a definition but no column": dict(practices=two(columns=COLUMNS | {"ending_ar": None})),
            "currency must be USD": dict(practices=two(currency="GBP")),
            "a total or subtotal can't be a service line": dict(practices=two(service_lines=["General", "Subtotal"])),
            "a and b share a name or alias": dict(practices=two(aliases=["ALPHA"])),
            "needs a reason for each column": dict(practices=two(ignored_columns={"Refunds": ""})),
            "unknown setting closed_month": dict(config={"closed_month": {}}),
            "due_day must be": dict(config={"due_day": 31}),
            "must be months like 2026-01, in order": dict(end="2025-12"),
            "first_month_owned must be a month": dict(owned={"a": "April"}),
            "closed month 2026-01 a must list exactly": dict(config={"closed_months": {"2026-01": {"a": {"visits": 1}}}}),
            "names a practice that isn't listed": dict(config={"closed_months": {"2026-01": {"z": {}}}}),
            "mappings/ has b.json, but config.json doesn't list": dict(practices=two(), config={"practices": [{"practice_id": "a", "first_month_owned": None}]}),
        }.items():
            with self.subTest(reason):
                self.stopped(self.run_it({"a_2026-01.csv": plain("Alpha", "2026-01")}, **kw), reason)

    def test_no_folder_and_surprises(self):
        self.stopped(self.call("--data-dir", "/no/such/folder"), "config.json: file not found")
        real, load.pick = load.pick, lambda *a: {}["Jane Sample"]
        try:
            self.assertEqual(self.run_it({"a_2026-01.csv": plain("Alpha", "2026-01")}), 2)
        finally:
            load.pick = real
        self.assertEqual(self.text, "STOPPED by an unexpected problem (KeyError). No numbers were printed.\n")


class SmallCounts(Case):
    def test_small_line_is_joined_in_the_table(self):
        files = {"a_2026-01.csv": rows("Alpha", "2026-01", GENERAL, SKIN.replace(",12,", ",4,"), TOTAL.replace(",27,", ",19,"))}
        self.run_it(files)
        self.has("    General + Skin                       160     50        19        215     $12,000.00",
                 "  Shown as one row, or a count under 11 could be seen (our cautious default, not a legal rule):", "    Alpha: General + Skin")
        self.lacks("    Skin ", "    General  ")
        self.run_it(files, args=["--show-small-counts"])
        self.has("    Skin                                  60     30         4         85      $4,000.00", "  Small counts are NOT hidden, because --show-small-counts was used.")

    def test_small_practice_total_is_hidden_everywhere(self):
        tiny = rows("Alpha", "2026-01", "General,4,2,1,9,400,300,2,100", "Skin,5,1,1,8,500,360,1,100", "TOTAL,10,4,2,18,900,700,3,200")
        two = [mapping("a", "Alpha"), mapping("b", "Beta")]
        self.run_it({"a_2026-01.csv": tiny, "b_2026-01.csv": plain("Beta", "2026-01")}, two)
        for title in ("Visits", "New patients", "No-show rate", "Collections per visit"):
            block = self.text.split(f"\n{title}\n")[1].split("\n\n")[0]
            self.assertIn("    Alpha                     not shown (it would reveal a count under 11)", block)
            self.assertIn("    These 2 together          not shown (it would reveal a count under 11)", block)
        self.has("  - Alpha 2026-01: service lines and the practice's own TOTAL row disagree on visits. The report uses the service lines",
                 "    Not shown: it would reveal a count under 11 for the whole practice")

    def test_limit_is_eleven_and_covers_what_subtraction_shows(self):
        self.assertEqual([report.small(n) for n in (0, 10, 11)], [True, True, False])
        fine = dict(visits=200, new_patients=40, no_shows=20, scheduled=250)  # 230 kept, so 30 cancelled
        for change, new, rate in (({}, False, False),
                                  (dict(no_shows=240, visits=100), False, True),      # 10 kept appointments
                                  (dict(new_patients=195), True, False),              # 5 returning visits
                                  (dict(new_patients=203), True, False),              # 3 new patients without a visit
                                  (dict(visits=233), False, True),                    # 3 walk-ins
                                  (dict(visits=227), False, True),                    # 3 cancellations
                                  (dict(visits=230), False, False),                   # exactly 0 walk-ins: nobody
                                  (dict(visits=245), False, False),                   # 15 walk-ins. 250 - 245 counts nobody
                                  (dict(new_patients=225), False, True)):             # 5 returning kept appointments
            t = fine | change
            self.assertEqual((report.risky_new(t), report.risky_rate(t)), (new, rate), change)

    def test_walk_ins_cannot_be_subtracted(self):
        # Kept: General 130 - 15 = 115, Skin 85 - 12 = 73. Visits 118 and 91, so 3 and 18 walk-ins.
        files = {"a_2026-01.csv": rows("Alpha", "2026-01", GENERAL.replace("General,100", "General,118"), SKIN.replace("Skin,60", "Skin,91"))}
        self.run_it(files)
        self.has("    General + Skin                       209     50        27        215     $12,000.00", "    Alpha                     209  [no TOTAL to check: 2026-01]")
        # With 77 visits in Skin there are 3 + 4 = 7 walk-ins in the whole practice.
        self.run_it({"a_2026-01.csv": files["a_2026-01.csv"].replace("Skin,91", "Skin,77")})
        self.has("    Alpha                     195  [no TOTAL to check: 2026-01]", "    Not shown: it would reveal a count under 11 for the whole practice")
        self.assertIn("    Alpha                     not shown (it would reveal a count under 11)", self.text.split("\nNo-show rate\n")[1].split("\n\n")[0])
        self.lacks("27 of", " 215 ")

    def test_line_where_every_appointment_was_missed(self):
        self.run_it({"a_2026-01.csv": rows("Alpha", "2026-01", GENERAL, "Skin,0,0,20,20,0,0,1,0")})
        self.has("    General + Skin                       100     20        35        150      $8,000.00")
        self.lacks("    Skin ")

    def test_table_does_not_reveal_a_hidden_total(self):
        # 120 visits and 115 new patients leave 5 returning visits, so new patients are hidden. The table would give them away.
        self.run_it({"a_2026-01.csv": rows("Alpha", "2026-01", "General,100,20,15,130,10000,8000,10,9000", "Skin,20,95,12,85,6000,4000,6,5000")})
        self.has("    Not shown: it would reveal a count under 11 for the whole practice")
        self.lacks("General", "Skin", "115")

    def possible_values(self, make, count):
        """Try every set of counts from 0 to 24 on three lines. For each joined row the report can show,
        collect the values each line could have. Returns the smallest number of possible values."""
        names, possible = ("x", "y", "z"), defaultdict(lambda: defaultdict(set))
        p = load.Practice("a", "A", set(), dict(zip(names, names)), {}, {}, {}, "", None, ["2026-01"])
        for counts in itertools.product(range(25), repeat=3):
            lines = {n: make(c) | {"collections": 0} for n, c in zip(names, counts)}
            p.months = {"2026-01": load.Month("f", None, lines, None)}
            shown = report.bundles(p, False)
            self.assertIn(sorted(sum(shown, [])), ([], list(names)))
            printed = tuple((tuple(row), sum(count(lines[n]) for n in row)) for row in shown)
            for row, total in printed:
                self.assertFalse(1 <= total < 11)
                if len(row) > 1 and total <= 24:  # above 24 the test itself would cut off possible values
                    for n in row:
                        possible[printed][n].add(count(lines[n]))
        self.assertGreater(len(possible), 50)
        return min(len(v) for lines in possible.values() for v in lines.values())

    def test_joined_lines_cannot_be_worked_out(self):
        new = self.possible_values(lambda c: dict(visits=500, new_patients=c, no_shows=50, scheduled=600), lambda t: t["new_patients"])
        self.assertGreaterEqual(new, 11)
        # Walk-ins: visits minus the 400 - 50 = 350 kept appointments. 0 may be shown, 1 to 10 may not.
        walk_ins = self.possible_values(lambda c: dict(visits=350 + c, new_patients=100, no_shows=50, scheduled=400),
                                        lambda t: t["visits"] - t["scheduled"] + t["no_shows"])
        self.assertGreaterEqual(walk_ins, 10)


class Demo(Case):
    def test_demo_lines(self):
        self.assertEqual(self.call(), 0)
        self.assertTrue(self.text.startswith("DEMO DATA: made-up practices"))
        self.has(
            "Files in exports/: 22. Used: 19. Not used: 3.",
            # Family 530+560+590+570+610+620 = 3,480. Summit 450+430+470+485+495 = 2,330.
            "    Demo Family Clinic        3,480",
            "    These 2 together          5,810  [INCOMPLETE: Demo Summit Partners; no TOTAL to check: Demo Summit Partners]",
            # Family 84,800+96,850+94,400+93,200+99,000+100,000 = 568,250. Harbor 78,000+75,000+83,000+81,000+86,000 = 403,000.
            # Summit 91,200+86,800+95,600+98,600+100,800 = 473,000. Together 1,444,250.
            "    Demo Family Clinic        $568,250.00  [closed month changed: 2026-02]",
            "    These 3 together          $1,444,250.00  [INCOMPLETE: Demo Harbor Medical, Demo Summit Partners; closed month changed: Demo Family Clinic; no TOTAL to check: Demo Summit Partners]",
            # Creek visits 294+314+327 = 935, less 870-56 = 814 kept, leaves 121 walk-ins. Collections: 40,800+42,500+44,400 = 127,700. Its own May TOTAL says 44,900.
            "    Demo Creek Clinic         935  [counted only from: 2026-04]",
            "    Demo Creek Clinic         $127,700.00  [counted only from: 2026-04; doesn't match its own TOTAL: 2026-05]",
            # (568,250+473,000) / (40+36+42+40+41+41 = 240, 34+32+34+36+36 = 172) = 1,041,250 / 412 = 2,527.31
            "    These 2 together          $2,527.31  [INCOMPLETE: Demo Summit Partners; closed month changed: Demo Family Clinic; no TOTAL to check: Demo Summit Partners]",
            # 106+112+118+114+122+124 = 696 thousand in charges over 181 days. 140,000 / (696,000 / 181) = 36.4
            "    Demo Family Clinic        36.4 days",
            # Walk-In 95+104+111 = 310, Minor Procedures 3+3+3 = 9 visits. Together 319.
            "    Walk-In + Minor Procedures           319     62        23        242     $30,800.00")
        self.lacks("    Minor Procedures ")

    def test_readme_shows_real_output(self):
        blocks = [x.split("```")[0] for x in (ROOT / "README.md").read_text(encoding="utf-8").split("```text\n")[1:]]
        self.call()
        lines = [x for x in blocks[0].splitlines() if x and x != "(...)"]
        self.assertGreater(len(lines), 20)
        self.has(*lines)
        with tempfile.TemporaryDirectory() as tmp:
            shutil.copytree(ROOT / "demo", Path(tmp) / "demo")
            file = Path(tmp) / "demo/exports/demo_family_2026-06.csv"
            head, *rest = file.read_text().splitlines()
            file.write_text("\n".join([head + ",pt_dob"] + [x + ",1970-01-01" for x in rest]))
            self.assertEqual(self.call("--data-dir", tmp + "/demo"), 2)
        self.assertEqual(self.text, blocks[1])


if __name__ == "__main__":
    unittest.main()
