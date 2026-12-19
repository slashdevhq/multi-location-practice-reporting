"""One report for several medical practices that count things differently.

    python3 reporting/report.py
    python3 reporting/report.py --data-dir path/to/folder

Exit codes: 0 a report was printed (read its notes, it can still be incomplete),
            1 no file could be used, so there are no numbers,
            2 stopped: setup mistake, patient-looking or unknown column, or a file nobody can place.
"""
import argparse, sys
from collections import defaultdict
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

from load import COUNTS, FIELDS, LABEL, Stop, load, money, month_end

DEMO = Path(__file__).resolve().parent.parent / "demo"
SMALL = 11  # our cautious default, not a legal rule
HIDDEN = "not shown (it would reveal a count under 11)"


def small(*counts):
    return any(0 <= n < SMALL for n in counts)


def risky_new(t):
    """New patients, and the returning visits you get by subtracting them from visits."""
    return small(t["new_patients"], abs(t["visits"] - t["new_patients"]))


def risky_rate(t):
    """Every small count a reader gets from no-shows and scheduled together with the other printed counts.

    Visits minus kept appointments gives walk-ins, or cancellations if it's below zero. Exactly 0 is fine
    there: it points to nobody, and it's always 0 where a visit simply means a kept appointment.
    """
    kept = t["scheduled"] - t["no_shows"]
    walk_ins = abs(t["visits"] - kept)
    return small(t["no_shows"], t["scheduled"], kept, abs(kept - t["new_patients"])) or 0 < walk_ins < SMALL


def ratio(top, bottom, what):
    return money(Decimal(top) / bottom) if bottom else f"not calculated (no {what})"


def no_show_rate(t):
    if not t["scheduled"]:
        return "not calculated (nothing scheduled)"
    rate = (Decimal(100) * t["no_shows"] / t["scheduled"]).quantize(Decimal("0.1"), ROUND_HALF_UP)
    return f"{rate}%  ({t['no_shows']:,} of {t['scheduled']:,})"


# title, definitions it depends on, fields it uses, how to print it, would it give away a small count
METRICS = [
    ("Visits", ("visits",), ("visits",), lambda t: f"{t['visits']:,}", lambda t: small(t["visits"])),
    ("New patients", ("new_patients",), ("new_patients",), lambda t: f"{t['new_patients']:,}", risky_new),
    ("No-show rate", ("no_shows", "scheduled"), ("no_shows", "scheduled"), no_show_rate, risky_rate),
    ("Collections", ("collections",), ("collections",), lambda t: money(t["collections"]), lambda t: False),
    ("Collections per visit", ("collections", "visits"), ("collections", "visits"),
     lambda t: ratio(t["collections"], t["visits"], "visits"), lambda t: small(t["visits"])),
    ("Collections per provider day", ("collections", "provider_days"), ("collections", "provider_days"),
     lambda t: ratio(t["collections"], t["provider_days"], "provider days"), lambda t: False),
    ("Days to collect", ("ending_ar", "charges"), ("ending_ar", "charges"),
     lambda t: f"{(t['ending_ar'] / t['daily_charges']).quantize(Decimal('0.1'), ROUND_HALF_UP)} days",
     lambda t: False),
]


def add_up(practice):
    """The sum of the months that were used. Ending A/R is a balance, so it is the last month's, never a sum."""
    months = [practice.months[m] for m in sorted(practice.months)]
    t = {f: sum(m.sums[f] for m in months) for f in FIELDS if f in practice.columns and f != "ending_ar"}
    if months and "ending_ar" in practice.columns:
        t["ending_ar"] = months[-1].sums["ending_ar"]
        t["daily_charges"] = t["charges"] / sum(month_end(m).day for m in practice.months)
    return t


def missing(practice):
    return [m for m in practice.expected if m not in practice.months]


def why_no_days(practice):
    ar, charges = practice.definitions["ending_ar"], practice.definitions["charges"]
    if not ar:
        return "this practice doesn't send ending A/R"
    if ar["basis"] != charges["basis"]:
        return f"{ar['basis']} A/R doesn't fit {charges['basis']} charges"
    if missing(practice):
        return "needs every month"
    t = add_up(practice)
    return "charges or A/R are zero or less" if t["charges"] <= 0 or t["ending_ar"] <= 0 else None


def notes(practice, fields):
    """What a reader must know about these numbers: {note: months}."""
    found = defaultdict(list)
    if missing(practice):
        found["INCOMPLETE, missing"] = missing(practice)
    if practice.rising:
        found["may be year-to-date totals"] = practice.rising
    if practice.owned_from and practice.expected:
        found["counted only from"] = [practice.owned_from]
    for month, m in sorted(practice.months.items()):
        if m.untied & set(fields):
            found["doesn't match its own TOTAL"].append(month)
        if m.total is None:
            found["no TOTAL to check"].append(month)
        if m.closed_changed & set(fields):
            found["closed month changed"].append(month)
        if m.repeated:
            found["repeated numbers"].append(month)
        if practice.service_lines.keys() - m.lines.keys():
            found["a service line has no row"].append(month)
        # A month without a visit count probably lacks new patients too.
        for f in sorted(m.too_few & (set(fields) | ({"visits"} if "new_patients" in fields else set()))):
            found[f"fewer than 11 {LABEL[f]} but money sent"].append(month)
        if "new_patients" in fields and m.sums["new_patients"] > m.sums["visits"]:
            found["more new patients than visits"].append(month)
        for f in ("provider_days", "charges", "collections"):
            if f in fields and m.sums[f] == 0:
                found[f"0 {LABEL[f]}"].append(month)
    if "ending_ar" in fields and len(practice.months) > 1 and practice.columns.get("ending_ar"):
        last, before = [practice.months[m].sums["ending_ar"] for m in sorted(practice.months)][:-3:-1]
        if last == before:
            found["A/R same as the month before"].append(max(practice.months))
    return found


def tag(found):
    parts = [f"{note}: {', '.join(items)}" for note, items in found.items()]
    return f"  [{'; '.join(sorted(parts, key=lambda x: not x.startswith('INCOMPLETE')))}]" if parts else ""


def metric(data, title, keys, fields, value, risky, show_small):
    out, groups, left_out = ["", title], defaultdict(list), []
    for p in sorted(data.practices, key=lambda p: p.name):
        if not p.expected:
            left_out.append(f"    {p.name + ' ':<26}not owned in this period")
        elif not all(p.definitions[k] for k in keys):
            left_out.append(f"    {p.name + ' ':<26}not calculated ({why_no_days(p)})")
        else:
            groups[tuple(p.definitions[k]["name"] for k in keys)].append(p)
    for names, members in sorted(groups.items()):
        out += [f"  {LABEL[k][0].upper()}{LABEL[k][1:]} = {members[0].definitions[k]['meaning']} ({n})"
                for k, n in zip(keys, names)]
        sums, hidden, no_days = [], False, False
        for p in members:
            reason = why_no_days(p) if title == "Days to collect" and p.months else None
            t = add_up(p)
            if not p.months:
                text = "no data"
            elif reason:
                text, no_days = f"not calculated ({reason})", True
            elif risky(t) and not show_small:
                text, hidden = HIDDEN, True
            else:
                text = value(t)
                sums.append(t)
            out.append(f"    {p.name + ' ':<26}{text}{tag(notes(p, fields))}")
        if len(members) > 1:
            if hidden:
                text = HIDDEN
            elif no_days or not sums:
                text = "not calculated"
            else:
                text = value({k: sum(t[k] for t in sums) for k in sums[0] if all(k in t for t in sums)})
            together = defaultdict(list)
            for p in members:
                for note in notes(p, fields):
                    note = note.replace(", missing", "").replace("counted only from", "part of the period only")
                    together[note].append(p.name)
            out.append(f"    {f'These {len(members)} together':<26}{text}{tag(together)}")
    return out + left_out


def line_sums(practice, keys):
    return {f: sum(m.lines[k][f] for m in practice.months.values() for k in keys if k in m.lines)
            for f in COUNTS + ("collections",)}


def bundles(practice, show_small):
    """Join service lines, in the order of the mapping, until no row gives away a count under 11.

    The order never depends on the numbers, so which lines were joined says little about their size.
    The rows add up to the practice total.
    """
    def risky(keys):
        return any(check(line_sums(practice, keys)) for *_, check in METRICS)
    if show_small:
        return [[line] for line in practice.service_lines]
    if risky(practice.service_lines):
        return []
    done, open_ = [], []
    for line in practice.service_lines:
        open_.append(line)
        if not risky(open_):
            done.append(open_)
            open_ = []
    if open_:
        done.append(open_)
    while len(done) > 1 and risky(done[-1]):
        done[-2:] = [done[-2] + done[-1]]
    return done


def service_lines(data, show_small):
    out = ["", "Service lines", "  Each practice uses its own definitions. Don't compare rows between practices."]
    joined = []
    for p in sorted(data.practices, key=lambda p: p.name):
        if not p.months:
            continue
        out.append(f"  {p.name}{tag(notes(p, COUNTS + ('collections',)))}")
        rows = bundles(p, show_small)
        if not rows:
            out.append("    Not shown: it would reveal a count under 11 for the whole practice")
            continue
        out.append(f"    {'':<32}{'Visits':>8}{'New':>7}{'No-shows':>10}{'Scheduled':>11}{'Collections':>15}")
        for keys in rows:
            t = line_sums(p, keys)
            name = " + ".join(p.service_lines[k] for k in keys)
            out.append(f"    {name + ' ':<32}{t['visits']:>8,}{t['new_patients']:>7,}{t['no_shows']:>10,}"
                       f"{t['scheduled']:>11,}{money(t['collections']):>15}")
            if len(keys) > 1:
                joined.append(f"{p.name}: {name}")
    if show_small:
        out.append("  Small counts are NOT hidden, because --show-small-counts was used.")
    elif joined:
        out.append("  Shown as one row, or a count under 11 could be seen (our cautious default, not a legal rule):")
        out += [f"    {x}" for x in joined]
    return out


def build(data, show_small=False):
    used = sum(len(p.months) for p in data.practices)
    out = ["DEMO DATA: made-up practices, written to contain problems. Not a benchmark."] if data.demo else []
    out += [f"Practice report, {data.window[0]} to {data.window[-1]}",
            f"Files in exports/: {data.files}. Used: {used}. Not used: {data.files - used}."]
    gaps = []
    for p in sorted(data.practices, key=lambda p: p.name):
        if missing(p):
            gaps.append(f"{p.name}: {', '.join(missing(p))}" + ("" if p.months else " (no files used at all)"))
    for title, items in (("Missing months", gaps), ("Files not used", data.unused),
                         ("Check these", data.checks), ("Couldn't check", data.unchecked)):
        if items:
            out += ["", title] + [f"  - {x}" for x in items]
    if not used:
        return out + ["", "No file could be used, so there are no numbers."], 1
    out += ["", "Practices that count differently are listed apart and never added together."]
    for title, keys, fields, value, risky in METRICS:
        out += metric(data, title, keys, fields, value, risky, show_small)
    return out + service_lines(data, show_small), 0


def main(argv=None):
    parser = argparse.ArgumentParser(description="One report for practices that count things differently.")
    parser.add_argument("--data-dir", type=Path, default=DEMO, help="folder with config.json, mappings/ and exports/")
    parser.add_argument("--show-small-counts", action="store_true", help="show counts under 11 instead of hiding them")
    args = parser.parse_args(argv)
    try:
        out, code = build(load(args.data_dir), args.show_small_counts)
    except Stop as stop:
        out, code = ["STOPPED. No numbers were printed."] + [f"  - {x}" for x in stop.problems], 2
    except Exception as err:  # the message could quote a cell, so only the kind of error is shown
        out, code = [f"STOPPED by an unexpected problem ({type(err).__name__}). No numbers were printed."], 2
    print("\n".join(out))
    return code


if __name__ == "__main__":
    sys.stdout.reconfigure(errors="replace")
    sys.exit(main())
