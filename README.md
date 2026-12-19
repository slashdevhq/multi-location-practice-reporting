<a href="https://slashdev.io/healthcare"><img src="assets/banner.jpg" alt="One report when every practice counts differently. Add up only what means the same thing, and mark every gap next to its number. Four made-up practices: Family Clinic counts video visits, Harbor Medical counts in person only, Creek Clinic counts walk-ins, and Summit Partners is missing March. By Slashdev" width="100%"></a>

# Multi-location practice reporting: one report when every practice counts differently

**Write down what each practice means by each number, add up only the practices that mean the same thing, and show the rest apart. Then mark every gap right next to the number it affects.** Nobody has to change software first. Most practices will need to prepare a file for this.

This repo has a small program, demo files from four made-up practices, and three templates. It's for group owners, operators and investors, and for the people who build their reports.

Getting the files out of each system is a separate job. We cover that in [connecting eClinicalWorks, athenahealth and NextGen](https://slashdev.io/healthcare/ehr-integration-ecw-athenahealth-nextgen).

**On this page:** [Same word, different meaning](#same-word-different-meaning) · [Run the demo](#run-the-demo) · [What it checks](#what-it-checks) · [Patient data](#counts-only-never-patient-data) · [Use your own files](#use-your-own-files) · [Templates](#templates) · [Questions](#common-questions) · [What it can't tell you](#what-it-cant-tell-you)

> General information, not legal or medical advice.

---

## Same word, different meaning

<img src="assets/same-word.jpg" alt="Made-up demo practices: four files say visits, but only two can be added up. Family has 3,480 and Summit 2,330, both in person and video, with March missing for Summit. Harbor has 1,850, in person only. Creek has 935, kept plus walk-ins. Family and Summit together: 5,810, marked INCOMPLETE. No total for all four" width="100%">

Four practices each send a column called "visits". Add them up and you get a number nobody can defend, because each practice counted something else. Our four made-up practices show how that happens:

| | Family Clinic | Summit Partners | Harbor Medical | Creek Clinic |
|---|---|---|---|---|
| **Visits** | In person and video | In person and video | In person only | Kept plus walk-ins |
| **New patients** | Never seen before | No visit in 36 months | Never seen before | No visit in 36 months |
| **No-shows** | Missed | Missed | Missed or cancelled late | Missed |
| **Scheduled** (divides no-shows) | All booked | All booked | All booked | Kept plus missed |
| **Collections** | After refunds, by deposit date | After refunds, by deposit date | After refunds, by deposit date | Before refunds, by visit date |
| **Provider days** | Doctors, NPs, PAs | Doctors, NPs, PAs | Doctors only | Days planned |

Two things follow:

- **Practices match on some numbers and not on others.** Family and Summit can share a visits total. For new patients, Family belongs with Harbor instead.
- **A rate needs both halves to match.** Creek counts no-shows the way Family does, but divides them by something else. So their no-show rates can't be compared.

---

## Run the demo

You need Python 3.10 or newer. There's nothing to install and nothing leaves your computer.

```bash
git clone https://github.com/slashdevhq/multi-location-practice-reporting.git
cd multi-location-practice-reporting
python3 reporting/report.py
```

The practices and numbers are made up, with problems on purpose. They aren't benchmarks. This is the real output, shortened. `(...)` marks where we cut lines: five problems, four of the seven numbers, and some practices.

```text
DEMO DATA: made-up practices, written to contain problems. Not a benchmark.
Practice report, 2026-01 to 2026-06
Files in exports/: 22. Used: 19. Not used: 3.

Missing months
  - Demo Harbor Medical: 2026-03
  - Demo Summit Partners: 2026-03

Files not used
  - demo_summit_2026-03.csv: not used. Line 2: the row belongs to Demo Family Clinic
(...)

Check these
(...)
  - Demo Family Clinic 2026-02: closed month changed. Changed: collections from $94,200.00 to $96,850.00

Couldn't check
  - Demo Summit Partners 2026-05: no TOTAL row, so nothing confirms the file is whole

Practices that count differently are listed apart and never added together.

Visits
  Visits = completed visits, in person and by video (completed_all)
    Demo Family Clinic        3,480
    Demo Summit Partners      2,330  [INCOMPLETE, missing: 2026-03; no TOTAL to check: 2026-05]
    These 2 together          5,810  [INCOMPLETE: Demo Summit Partners; no TOTAL to check: Demo Summit Partners]
  Visits = completed visits, in person only (completed_in_person)
    Demo Harbor Medical       1,850  [INCOMPLETE, missing: 2026-03]
  Visits = kept appointments plus walk-ins (kept_plus_walk_in)
    Demo Creek Clinic         935  [counted only from: 2026-04]
(...)
Collections
  Collections = payments before refunds, by visit date (gross_by_visit)
    Demo Creek Clinic         $127,700.00  [counted only from: 2026-04; doesn't match its own TOTAL: 2026-05]
(...)
Days to collect
  Ending A/R = everything owed by patients and insurers, before discounts (gross_ar)
  Charges = full billed charges before adjustments (gross_charges)
    Demo Family Clinic        36.4 days
    Demo Summit Partners      not calculated (needs every month)  [INCOMPLETE, missing: 2026-03; no TOTAL to check: 2026-05]
(...)

Service lines
  Each practice uses its own definitions. Don't compare rows between practices.
  Demo Creek Clinic  [counted only from: 2026-04; doesn't match its own TOTAL: 2026-05]
                                      Visits    New  No-shows  Scheduled    Collections
    Family Medicine                      616     77        33        628     $96,900.00
    Walk-In + Minor Procedures           319     62        23        242     $30,800.00
(...)
  Shown as one row, or a count under 11 could be seen (our cautious default, not a legal rule):
    Demo Creek Clinic: Walk-In + Minor Procedures
```

**How to read it:**

- **The definition comes first,** then the practices that use it. "These 2 together" only appears under a shared definition. Practices are in alphabetical order, so the list isn't a ranking.
- **Brackets belong to the number on their left.** No bracket means the checks below found nothing to mark there. It isn't proof that the number is right.
- **`INCOMPLETE` means a month is missing.** The number is too low, or the rate covers fewer months. Nothing is estimated or filled in.

---

## What it checks

<img src="assets/checks.jpg" alt="What happens to each file, in four steps. Columns: a patient-looking or unknown column stops the whole run. Right file: wrong practice, wrong month or blank cells are not used. Adds up: compared with its own TOTAL row and with months you closed. Report: gaps and mismatches are marked next to the number" width="100%">

| Problem | What the report does |
|---|---|
| **A missing month** | Marks the practice's numbers and every total that includes them |
| **A practice with no files** | Still lists it, with `no data` |
| **A file that can't be trusted** | Leaves out the whole month and tells you the line and the reason. If a second file for that month can't be used, the first one is left out too, because the second may be the correction |
| **The wrong practice in a file** | Refuses the file |
| **The same file twice** | Counts it once |
| **A restated month** | Uses the file with the newer export date and shows what changed. If two different files have the same date, it uses neither |
| **A closed month that changed** | Compares it with the numbers you locked in `config.json`, and marks the number |
| **A total that doesn't match** | Adds up the service lines, shows both amounts, and marks every number that uses them |
| **No TOTAL row, or a service line missing** | Counts the file, and marks the numbers |
| **A late file** | Lists how many days late |
| **A practice bought mid-year** | Counts only from the first month you own, and says so |
| **The same numbers twice** | Asks whether one of the files is the wrong one |
| **Every number rises each month** | Marks them as possible year-to-date totals. It needs at least three months to notice |
| **Money but hardly any visits** | Marks the numbers. A month with collections and no visit count makes collections per visit look too high |
| **More new patients than visits** | Marks new patients and asks whether the two count different things |

**A blank is not a zero.** A file with a blank number is refused. So is one that was exported before the month ended, mixes export dates, lists a service line twice or uses a number format that isn't clear, like `1.234,50`. Refunds can make collections negative. Those are counted as sent and listed.

**Days to collect is strict.** The formula is ending A/R (the money still owed at the end) divided by average charges per calendar day in the period. The report skips it if a month is missing, or if one half is before insurer discounts and the other is after. An A/R that hasn't changed since the month before is marked.

**Some problems stop the whole run,** because a report would be misleading:

- a column that looks like patient data
- a column without a name, or one the mapping doesn't know, such as refunds nobody told you about
- a file name that doesn't say which practice and month it's for
- two practices that use the same definition name with different meanings, or any other mistake in your settings

| Exit code | Meaning |
|---|---|
| `0` | A report was printed. It can still be incomplete, so read the notes |
| `1` | No file could be used, so there are no numbers |
| `2` | Stopped. No numbers were printed, and the reasons are listed |

---

## Counts only, never patient data

You don't need names, birth dates or record numbers for any number in this report. So the program treats them as a mistake. This is what you get after adding a `pt_dob` column to one demo file (the second line is a problem the demo already had):

```text
STOPPED. No numbers were printed.
  - demo_family_2026-06.csv: column M looks like patient data
  - demo_summit_2026-03.csv: not used. Line 2: the row belongs to Demo Family Clinic
```

It never prints text from inside a file, not even in an error. Practice names and service lines must be on your own list, months and dates must be real dates, and everything else must be a number. A patient name typed into one of those cells gets the file refused.

**If a practice sends patient data anyway, stopping the report doesn't undo that.** The file is still on your computer. Don't forward it, and ask your privacy adviser what to do.

### Small counts

A count can point to a person too. "One new patient in March at the smallest clinic" may be enough for someone who knows the town. So by default:

- **In the service line table,** a line that would reveal a count under 11 is joined with its neighbours in your list until the row doesn't. The row says which lines it holds.
- **If a whole practice would reveal one,** that number is not shown. Neither is a total that would give it away.
- **Subtraction counts too.** We check four results: kept appointments (scheduled minus no-shows), returning visits (visits minus new patients), returning kept appointments, and the gap between visits and kept appointments, which shows walk-ins or cancellations. A gap of exactly 0 is allowed, because it points to nobody.
- **Problem lists name the patient counts that changed** but not the amounts.

We join lines instead of printing "under 11" in a cell, because a hidden cell can often be worked out from the total. Those four are the combinations we thought of and tested. We can't promise there are no others.

**Under 11 is our cautious default, not a legal rule.** Ask your privacy adviser what applies to you. It also can't protect against everything:

- **Comparing two reports.** A report to May and one to June reveal June by subtraction. So do reports from before and after a correction.
- **What people already know** about who came in.
- **Money.** Dollar amounts aren't hidden, apart from collections per visit when the visits are.

For internal use, `--show-small-counts` turns this off, and the report says so.

---

## Use your own files

1. **Ask.** Send each practice the [request email](templates/data-request-email.md) and the [definitions sheet](templates/definitions-sheet.md). Expect most practices to prepare a file. A standard export may not have this shape.
2. **Make a folder** with the same layout as [`demo/`](demo): `config.json`, `mappings/` and `exports/`.
3. **Describe each practice** in its own file in `mappings/`:
   - `aliases`: other ways its name is written in the files, such as `"DHM"`.
   - `currency`: always `"USD"`. The program refuses anything else.
   - `date_format`: how the export date is written: `YYYY-MM-DD`, `M/D/YYYY` or `D/M/YYYY`. 7/5/2026 can be July 5 or May 7, so ask.
   - `service_lines` and `columns`: the names in its files.
   - `definitions`: a short name and a sentence for each number. Use the same name for two practices only if you'd accept their numbers added together.
   - `basis`, for charges and A/R: `"gross"` if it's the full price, `"net"` if agreed insurer discounts are already taken off.
4. **Fill in `config.json`:** the period, the day files are due, the practices, the first full month you owned each one (or `null` if you owned it all along), and the numbers of closed months. Leave `demo` out.
5. **Save the exports** as `practice_id_2026-06.csv`. Add `_restated` to a correction, and keep the old file.
6. **Run it:**

```bash
python3 reporting/report.py --data-dir path/to/your/folder
```

**Excel changes dates.** It may turn `2026-06` into `Jun-26`. The program understands that. It reads `7/5/2026` only the way `date_format` says.

**Columns you don't need** go under `ignored_columns` with a reason, such as `"Refunds": "already taken off collections"`. The report repeats the reason. It doesn't look inside those columns.

**Before you trust it,** compare one month per practice with a report that practice already uses.

The program only reads your files. Keep real files out of GitHub. This repo ignores new CSV, Excel, `config.json` and mapping files to help prevent accidents.

**What it isn't:** a finished reporting system. It has no logins, charts, schedule or connection to your software. It works in US dollars only, and every practice has to send every number except A/R.

---

## Templates

| Template | Use it to |
|---|---|
| [Data request email](templates/data-request-email.md) | Tell a practice what to send, when, and what to leave out |
| [Definitions sheet](templates/definitions-sheet.md) | Write down what each practice counts, in its own words |
| [Questions before combining](templates/questions-before-combining.md) | Settle 16 decisions about meaning, timing, trust and privacy |

---

## Common questions

**Can we get one headline number for the whole group?**
Yes, for the numbers every practice counts the same way. For the rest, change how the practices count, or report two numbers. You can still compare each practice with its own past.

**Should every practice change to the same definitions?**
For the few numbers you make decisions on, probably. When a practice changes how it counts, give the new definition a new name and start a new period, so old and new months aren't mixed.

**Why leave out a whole month for one bad cell?**
Because a half-read file gives a number that looks finished. A missing month is easy to see and quick to fix.

**Is it enough to remove names for HIPAA?**
No. Dates, addresses and record numbers can identify someone too. To count as de-identified, data has to meet one of [HIPAA's two methods](https://www.ecfr.gov/current/title-45/section-164.514). Ask your privacy adviser whether your files do.

---

## What it can't tell you

- **Whether a practice counts the way it says.** Two practices can give the same definition and still count differently. The program only compares what you wrote down.
- **Whether a file that adds up is right.** Wrong numbers with a matching TOTAL pass. So does a TOTAL that somebody calculated from the rows above it.
- **Whether a wrong mapping is wrong.** Swap two columns, or call gross charges net, and it may not notice.
- **Year-to-date files or amounts in thousands** if the pattern isn't obvious. One or two year-to-date months get no warning. Neither does a wrong `date_format` if the date still makes sense.
- **Patient data in a place that looks normal.** A record number of five digits or fewer in a visits cell looks like a count, and a longer one in a money or provider days cell gets through too. The contents of ignored columns aren't checked. Column names are checked against a word list, which won't know every abbreviation. An unknown name stops the run anyway.
- **Zeros that mean "we don't track this".** A month with normal visits and 0 no-shows or 0 new patients isn't marked, because it can be true. If it isn't, the total or rate is too low.
- **People counted twice.** A patient who is new at two of your practices counts as two new patients in the total.
- **A practice you forgot to list.** Without a file or a mapping, nothing points to it.

## How we tested this

- **44 automated tests pass** on Python 3.10, 3.12 and 3.14. You can run them yourself. One compares a whole report, line by line, with numbers worked out by hand. Others check that broken files and settings are refused for the right reason.
- **While writing them, we broke the code on purpose** many times, for example by printing a total without its `INCOMPLETE` mark, and added tests for what slipped through. We also damaged the demo files at random. That's how we worked, not proof that nothing is left.
- **For small counts,** one test tries every set of 0 to 24 new patients on three service lines, and the same for walk-ins. Each line inside a joined row still has at least 10 possible values. It covers one count in one report, not what a reader may already know.
- **A second AI reviewer** found problems in an earlier version, such as walk-ins that could be worked out by subtraction. We fixed those.
- **All of it used made-up files.** We haven't run it on an export from a real practice or a real system, and no accountant or privacy lawyer has reviewed it.

```bash
python3 -m unittest discover -s tests
```

**Found a mistake?** [Open an issue](CONTRIBUTING.md) with made-up data.

---

## Who makes this

**[Slashdev](https://slashdev.io) is an AI-first software development company.**

| If you need | Start here |
|---|---|
| Numbers out of eClinicalWorks, athenahealth or NextGen | [EHR connections](https://slashdev.io/healthcare/ehr-integration-ecw-athenahealth-nextgen) |
| To know which marketing brings in patients, across several practices | [Patient value by marketing source](https://slashdev.io/healthcare/patient-ltv-attribution-physician-groups) |
| A budget for your own reporting software | [What custom healthcare software costs](https://slashdev.io/healthcare/custom-healthcare-software-cost) |
| To talk about your own setup | [Book a call](https://slashdev.io/book) |

---

## License

The guide and templates are under [CC BY 4.0](LICENSE): use them anywhere, with credit and a link to Slashdev. The code, tests and demo files in `reporting/`, `tests/` and `demo/` are under the [MIT License](LICENSE-CODE).
