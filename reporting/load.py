"""Read the setup and the monthly exports. Decide which files can be trusted.

Two kinds of trouble:
  Stop      The whole run ends and no numbers are printed (setup mistakes, patient-looking or
            unknown columns, files nobody can place).
  Unusable  One file can't be used. Its month counts as missing, even if another file exists.

No message repeats text found in an export: a misplaced patient name would end up on screen.
Messages give the file, line and column instead.
"""
import calendar, csv, io, json, re
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date
from decimal import ROUND_HALF_UP, Decimal

COUNTS = ("visits", "new_patients", "no_shows", "scheduled")
MONEY = ("charges", "collections", "ending_ar")
FIELDS = COUNTS + ("provider_days",) + MONEY
KEYS = ("practice", "month", "export_date", "service_line")
DEFINED = ("visits", "new_patients", "no_shows", "scheduled", "charges", "collections", "provider_days",
           "ending_ar")
LABEL = {"visits": "visits", "new_patients": "new patients", "no_shows": "no-shows", "scheduled": "scheduled",
         "provider_days": "provider days", "charges": "charges", "collections": "collections",
         "ending_ar": "ending A/R"}
TOTALS = {"total", "totals", "practicetotal", "grandtotal", "monthlytotal"}
SYSTEM_FILES = {".DS_Store", ".gitkeep", "Thumbs.db", "desktop.ini"}
MONTH = re.compile(r"[0-9]{4}-(0[1-9]|1[0-2])")
PATIENT = re.compile(r"(patient|pat|pt|member|mbr|first|last|middle|full|sur|f|l|m)?"
                     r"(name|nm|id|acct|account|chart|dob|birth|birthdate|birthday|born|mrn|mr|ssn|social|email|phone|"
                     r"mobile|address|street|zip|zipcode|postal|gender|sex|age|diagnosis|diag|dx|icd[0-9]*|cpt|claim|"
                     r"policy|subscriber|guarantor)(s|no|num|nbr|number|id)?")
PERSON_WORDS = {"patient", "patients", "pat", "pt", "member", "mbr", "first", "last", "full", "middle"}
OTHER_NAMES = {"practice", "clinic", "location", "site", "office", "facility", "department", "dept", "division",
               "service", "specialty", "provider", "doctor", "physician", "report"}
DATE_FORMATS = {"YYYY-MM-DD": None, "M/D/YYYY": (1, 2), "D/M/YYYY": (2, 1)}  # where month and day stand


class Stop(Exception):
    def __init__(self, problems):
        self.problems = [problems] if isinstance(problems, str) else problems


class Unusable(Exception):
    pass


@dataclass
class Month:
    file: str
    exported: date
    lines: dict                      # service line -> {field: number}
    total: dict | None               # the practice's own TOTAL row
    sums: dict = field(default_factory=dict)
    untied: set = field(default_factory=set)
    closed_changed: set = field(default_factory=set)
    repeated: bool = False
    too_few: set = field(default_factory=set)      # counts under 11 although money was sent


@dataclass
class Practice:
    id: str
    name: str
    names: set
    service_lines: dict              # key -> as written
    columns: dict
    ignored: dict
    definitions: dict
    date_format: str
    owned_from: str | None           # None if owned for the whole period
    expected: list
    months: dict = field(default_factory=dict)
    rising: list = field(default_factory=list)     # years that look like year-to-date totals


@dataclass
class Data:
    demo: bool
    window: list
    practices: list
    unused: list = field(default_factory=list)
    checks: list = field(default_factory=list)
    unchecked: list = field(default_factory=list)
    files: int = 0


def key(text):
    """Compare names without capitals, spaces or punctuation. "No Shows %" is not "No Shows"."""
    return re.sub(r"[^a-z0-9]", "", text.lower().replace("%", "percent"))


def words_in(header):
    return set(re.split(r"[^a-z0-9%]+", re.sub(r"(?<=[a-z0-9])(?=[A-Z])", "_", header).lower()))


def looks_like_patient_column(header):
    words = words_in(header) | {key(header)}
    if not words & PERSON_WORDS:
        if words & OTHER_NAMES:
            words -= {"name", "id"}
        if words & {"visit", "visits", "calls"}:
            words -= {"phone"}
        if "receivable" in words:
            words -= {"account", "accounts", "acct", "accts"}
        words -= {"claims"}
    return key(header) in ("patient", "pt") or any(map(PATIENT.fullmatch, words))


def read_month(text):
    """2026-06, and the ways Excel rewrites it that can only mean one month: Jun-26, June 2026, 6/2026."""
    text = text.strip().lower()
    if MONTH.fullmatch(text):
        return text
    if found := re.fullmatch(r"([a-z]{3,9})[- ]([0-9]{4}|[0-9]{2})", text):
        names = [i for i, name in enumerate(calendar.month_name) if i and found[1] in (name.lower(), name[:3].lower())]
        if names:
            return f"{found[2] if len(found[2]) == 4 else '20' + found[2]}-{names[0]:02d}"
    if found := re.fullmatch(r"(0?[1-9]|1[0-2])/([0-9]{4})", text):
        return f"{found[2]}-{int(found[1]):02d}"
    raise Unusable("the month isn't written like 2026-06 or Jun-26")


def read_date(text, style):
    """2026-07-05 is always clear. With slashes, only the mapping can say which part is the month."""
    found = re.fullmatch(r"([0-9]{4})-([0-9]{2})-([0-9]{2})", text.strip())
    if found:
        year, month, day = map(int, found.groups())
    elif (found := re.fullmatch(r"([0-9]{1,2})/([0-9]{1,2})/([0-9]{4})", text.strip())) and DATE_FORMATS[style]:
        month, day = (int(found[i]) for i in DATE_FORMATS[style])
        year = int(found[3])
    else:
        raise Unusable(f"the export date isn't written the way date_format says ({style})")
    try:
        return date(year, month, day)
    except ValueError:
        raise Unusable("the export date doesn't exist")


def number(text, name):
    """US number formats only. A blank is not a zero, and 1.234 is too unclear to guess."""
    text = re.sub(r"\$\s+", "$", text.strip()).replace("$(", "($")  # Excel's accounting style: $ 1,200.00 and $(50.00)
    if not text:
        raise Unusable(f"{LABEL[name]} is blank (a blank is not a zero)")
    found = re.fullmatch(r"(\()?(-?)(\$?)(-?)([0-9]{1,3}(?:,[0-9]{3})+|[0-9]+)(\.[0-9]{1,2})?(\))?", text)
    if not found or bool(found[1]) != bool(found[7]) or len(found[1] or "") + len(found[2] + found[4]) > 1:
        raise Unusable(f"{LABEL[name]} is not a number this program accepts")
    negative = bool(found[1] or found[2] or found[4])
    value = Decimal(found[5].replace(",", "") + (found[6] or "")).quantize(Decimal("0.01"))
    if name not in MONEY and (negative or found[3]):
        raise Unusable(f"{LABEL[name]} can't be negative or an amount of money")
    if name in COUNTS:
        if found[6] or value > 99999:
            raise Unusable(f"{LABEL[name]} must be a whole number under 100,000")
        return int(value)
    return 0 - value if negative else value


def month_range(start, end):
    out, (year, month) = [], map(int, start.split("-"))
    while (text := f"{year:04d}-{month:02d}") <= end:
        out.append(text)
        year, month = (year + 1, 1) if month == 12 else (year, month + 1)
    return out


def month_end(month):
    year, number_ = map(int, month.split("-"))
    return date(year, number_, calendar.monthrange(year, number_)[1])


# ---------- setup ----------

def need(ok, message):
    if not ok:
        raise Stop(message)


def read_json(path, required, optional=()):
    def no_repeats(pairs):
        need(len(dict(pairs)) == len(pairs), f"{path.name}: the same key is listed twice")
        return dict(pairs)
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"), object_pairs_hook=no_repeats)
    except FileNotFoundError:
        raise Stop(f"{path.name}: file not found")
    except (OSError, ValueError):
        raise Stop(f"{path.name}: can't be read as UTF-8 JSON")
    need(isinstance(data, dict), f"{path.name}: must be a JSON object")
    missing, extra = set(required) - set(data), set(data) - set(required) - set(optional)
    need(not missing, f"{path.name}: missing {', '.join(sorted(missing))}")
    need(not extra, f"{path.name}: unknown setting {', '.join(sorted(extra))}")
    return data


def is_text(value):
    return isinstance(value, str) and bool(value.strip()) and value.isprintable()


def is_month(value):
    return isinstance(value, str) and bool(MONTH.fullmatch(value))


def load_practice(path, owned_from, window):
    where = path.name
    data = read_json(path, ("practice_id", "practice_name", "aliases", "currency", "date_format", "service_lines",
                            "columns", "ignored_columns", "definitions"))
    need(data["practice_id"] == path.stem, f"{where}: practice_id doesn't match the file name")
    need(is_text(data["practice_name"]), f"{where}: practice_name is empty")
    need(data["currency"] == "USD", f"{where}: currency must be USD. This program doesn't convert or mix currencies")
    need(data["date_format"] in DATE_FORMATS, f"{where}: date_format must be one of: {', '.join(DATE_FORMATS)}")
    for k in ("aliases", "service_lines"):
        need(isinstance(data[k], list) and all(map(is_text, data[k])), f"{where}: {k} must be a list of names")
    lines = {key(x): x for x in data["service_lines"]}
    need(lines and "" not in lines and len(lines) == len(data["service_lines"]),
         f"{where}: service_lines is empty or repeats a line")
    need(not any("total" in x for x in lines), f"{where}: a total or subtotal can't be a service line")
    columns, definitions, ignored = data["columns"], data["definitions"], data["ignored_columns"]
    need(isinstance(columns, dict) and set(columns) == set(KEYS + FIELDS),
         f"{where}: columns must list exactly: {', '.join(KEYS + FIELDS)}")
    need(all(is_text(v) or (k == "ending_ar" and v is None) for k, v in columns.items()),
         f"{where}: every column needs a name (only ending_ar may be null)")
    need(isinstance(ignored, dict) and all(is_text(k) and is_text(v) for k, v in ignored.items()),
         f"{where}: ignored_columns needs a reason for each column")
    used = [key(v) for v in columns.values() if v] + [key(x) for x in ignored]
    need(len(set(used)) == len(used), f"{where}: the same column is used twice")
    listed = [(f"columns.{k}", v) for k, v in columns.items() if v] + [("ignored_columns", k) for k in ignored]
    for place, header in listed:
        need(not looks_like_patient_column(header), f"{where}: {place}: '{header}' looks like patient data")
    for k in FIELDS:
        need(not columns[k] or not (words_in(columns[k]) & {"%", "percent", "pct", "rate"} or "%" in columns[k]),
             f"{where}: columns.{k}: '{columns[k]}' looks like a percentage, not a count or an amount")
    need(isinstance(definitions, dict) and set(definitions) == set(DEFINED),
         f"{where}: definitions must list exactly: {', '.join(DEFINED)}")
    for k, entry in definitions.items():
        if k == "ending_ar" and columns["ending_ar"] is None:
            need(entry is None, f"{where}: ending_ar has a definition but no column")
            continue
        keys = {"name", "meaning"} | ({"basis"} if k in ("charges", "ending_ar") else set())
        need(isinstance(entry, dict) and set(entry) == keys and all(map(is_text, entry.values())),
             f"{where}: the {k} definition needs {', '.join(sorted(keys))}")
        need(len(entry["meaning"].split()) >= 4,
             f"{where}: the {k} definition is too short to compare. Write what is counted")
        need(entry.get("basis", "net") in ("gross", "net"), f"{where}: {k} basis must be gross or net")
    names = {key(x) for x in data["aliases"] + [data["practice_name"], data["practice_id"]]}
    need("" not in names, f"{where}: a name or alias has no letters or digits")
    return Practice(data["practice_id"], data["practice_name"], names, lines,
                    {k: key(v) for k, v in columns.items() if v},
                    {key(k): (k, v) for k, v in ignored.items()}, definitions, data["date_format"],
                    owned_from if owned_from and owned_from > window[0] else None,
                    [m for m in window if not owned_from or m >= owned_from])


def load_setup(folder):
    config = read_json(folder / "config.json",
                       ("report_start", "report_end", "due_day", "practices", "closed_months"), ("demo",))
    start, end, due = config["report_start"], config["report_end"], config["due_day"]
    need(is_month(start) and is_month(end) and start <= end,
         "config.json: report_start and report_end must be months like 2026-01, in order")
    need(type(due) is int and 1 <= due <= 28, "config.json: due_day must be a whole number from 1 to 28")
    need(isinstance(config["practices"], list) and config["practices"], "config.json: no practices listed")
    window, practices, words = month_range(start, end), [], {}
    for entry in config["practices"]:
        need(isinstance(entry, dict) and set(entry) == {"practice_id", "first_month_owned"},
             "config.json: each practice needs practice_id and first_month_owned (a month or null)")
        pid, owned = entry["practice_id"], entry["first_month_owned"]
        need(isinstance(pid, str) and re.fullmatch(r"[a-z0-9_]+", pid),
             "config.json: a practice_id may only use a-z, 0-9 and _")
        need(owned is None or is_month(owned),
             f"config.json: {pid}: first_month_owned must be a month like 2026-04, or null")
        new = load_practice(folder / "mappings" / f"{pid}.json", owned, window)
        for old in practices:
            need(old.id != new.id and not old.names & new.names,
                 f"{old.id} and {new.id} share a name or alias, so a file could be counted for the wrong practice")
        practices.append(new)
        for k, entry in new.definitions.items():
            if entry:
                said = (k, " ".join(entry["meaning"].lower().split()), entry.get("basis"))
                first = words.setdefault(entry["name"], (said, pid))
                need(first[0] == said, f"{first[1]} and {pid} use the definition name '{entry['name']}' "
                                       "for different things. Give one of them another name")
    listed = {f"{p.id}.json" for p in practices}
    extra = [x.name for x in (folder / "mappings").glob("*.json") if x.name not in listed]
    need(not extra, f"mappings/ has {', '.join(sorted(extra))}, but config.json doesn't list that practice")
    closed, by_id = config["closed_months"], {p.id: p for p in practices}
    need(isinstance(closed, dict), "config.json: closed_months must be an object (use {} for none)")
    for month, entries in closed.items():
        need(is_month(month) and isinstance(entries, dict),
             "config.json: closed_months must be listed by month, then practice")
        for pid, values in entries.items():
            need(pid in by_id, f"config.json: closed month {month} names a practice that isn't listed")
            want = {f for f in FIELDS if f in by_id[pid].columns}
            need(isinstance(values, dict) and set(values) == want,
                 f"config.json: closed month {month} {pid} must list exactly: {', '.join(sorted(want))}")
            try:
                entries[pid] = {k: number(str(v), k) for k, v in values.items()}
            except Unusable as err:
                raise Stop(f"config.json: closed month {month} {pid}: {err}")
    return Data(config.get("demo") is True, window, practices), due, closed


# ---------- exports ----------

def check_headers(name, headers, practice):
    """Anything the mapping doesn't know stops the run. The header text itself is never printed."""
    known, out = set(practice.columns.values()) | set(practice.ignored), []
    if sum(not key(h) for h in headers) > len(headers) / 2:
        return [f"{name}: the first line doesn't hold the column names. Delete any title lines above them"]
    for i, header in enumerate(headers):
        letter = (chr(64 + i // 26) if i >= 26 else "") + chr(65 + i % 26) if i < 702 else "?"
        if not key(header):
            out.append(f"{name}: column {letter} has no name. "
                       "If it's empty, delete the column and save the file again")
        elif looks_like_patient_column(header):
            out.append(f"{name}: column {letter} looks like patient data")
        elif key(header) not in known:
            out.append(f"{name}: column {letter} isn't in the mapping. "
                       "Map it, or list it under ignored_columns with a reason")
    return out


def read_export(path, practice, month, others, stops):
    if path.is_symlink() or not path.is_file() or path.suffix.lower() != ".csv":
        raise Unusable("it isn't a plain .csv file")
    try:
        text = path.read_bytes().decode("utf-8-sig")
    except (OSError, UnicodeDecodeError):
        raise Unusable("it can't be read as UTF-8 text. Save it again as 'CSV UTF-8'")
    reader, rows, broken = csv.reader(io.StringIO(text, newline=""), strict=True), [], "\0" in text
    try:
        for row in reader if not broken else ():
            if any(cell.strip() for cell in row):
                rows.append((reader.line_num, row))
    except csv.Error:
        broken = True
    headers = rows[0][1] if rows else []
    if len(headers) == 1 and not any(map(looks_like_patient_column, re.split(r"[;\t|]", headers[0]))):
        raise Unusable("it has only one column. Is it separated by commas?")
    found = check_headers(path.name, headers, practice)
    if found:
        stops.extend(found)
        raise Unusable("see the stop list")
    if broken:
        raise Unusable("it isn't valid CSV (often a quote that is never closed)")
    heads = [key(h) for h in headers]
    missing = [k.replace("_", " ") for k, v in practice.columns.items() if v not in heads]
    if missing or len(set(heads)) != len(heads):
        raise Unusable(f"no column for {', '.join(missing)}" if missing else "a column appears twice")
    if len(rows) < 2:
        raise Unusable("it has no rows")

    place, lines, total, dates = {k: heads.index(v) for k, v in practice.columns.items()}, {}, None, set()
    for line_no, row in rows[1:]:
        try:
            if len(row) != len(heads):
                raise Unusable("the number of cells doesn't match the header")
            cell = {k: row[i].strip() for k, i in place.items()}
            if key(cell["practice"]) not in practice.names:
                owner = next((p.name for p in others if key(cell["practice"]) in p.names), None)
                raise Unusable(f"the row belongs to {owner}" if owner else
                               "the practice name isn't one of this practice's names")
            if read_month(cell["month"]) != month:
                raise Unusable("the month isn't the month in the file name")
            dates.add(read_date(cell["export_date"], practice.date_format))
            values = {f: number(cell[f], f) for f in FIELDS if f in place}
            if values["no_shows"] > values["scheduled"]:
                raise Unusable("there are more no-shows than scheduled appointments")
            service = key(cell["service_line"])
            if service in TOTALS:
                if total:
                    raise Unusable("there is a second TOTAL row")
                total = values
            elif service not in practice.service_lines:
                raise Unusable("the service line isn't in this practice's list")
            elif service in lines:
                raise Unusable("the same service line appears twice")
            else:
                lines[service] = values
        except Unusable as err:
            raise Unusable(f"line {line_no}: {err}")
    if not lines:
        raise Unusable("it has a TOTAL row but no service lines")
    if len(dates) != 1:
        raise Unusable("it mixes rows with different export dates")
    exported = dates.pop()
    if exported <= month_end(month):
        raise Unusable("it was exported before the month was over")
    if exported > date.today():
        raise Unusable("its export date is in the future")
    sums = {f: sum(v[f] for v in lines.values()) for f in values}
    return Month(path.name, exported, lines, total, sums, {f for f in sums if total and total[f] != sums[f]})


def money(value):
    value = value.quantize(Decimal("0.01"), ROUND_HALF_UP)
    return f"{'-' if value < 0 else ''}${abs(value):,.2f}"


def show(name, value):
    return money(value) if name in MONEY else f"{value:,.2f}".rstrip("0").rstrip(".")


def changes(before, after):
    """Money and provider days with amounts. Patient counts by name only: one month's count can be small."""
    out = [LABEL[f] if f in COUNTS else f"{LABEL[f]} from {show(f, before[f])} to {show(f, after[f])}"
           for f in after if before[f] != after[f]]
    return ", ".join(out) or "only the split between service lines, or the TOTAL row"


def pick(files, label, data):
    """Choose one file for a month, or None if two different files can't be put in order."""
    by_content = defaultdict(list)
    for m in sorted(files, key=lambda m: (m.exported, -len(m.file), m.file)):
        by_content[repr((sorted((k, sorted(v.items())) for k, v in m.lines.items()), m.total))].append(m)
    versions = sorted((copies[-1] for copies in by_content.values()), key=lambda m: m.exported)
    newest = versions[-1]
    if len(versions) > 1 and versions[-2].exported == newest.exported:
        data.unused += [f"{m.file}: not used. Files for {label} have the same export date but different numbers"
                        for m in files]
        return None
    for copies in by_content.values():
        data.unused += [f"{m.file}: exact copy of {copies[-1].file}, counted once" for m in copies[:-1]]
    if len(versions) > 1:
        data.unused += [f"{m.file}: replaced by the newer {newest.file}" for m in versions[:-1]]
        data.checks.append(f"{label}: restated on {newest.exported}. "
                           f"Changed: {changes(versions[-2].sums, newest.sums)}")
    return newest


def load(folder):
    data, due, closed = load_setup(folder)
    need((folder / "exports").is_dir(), "there is no exports/ folder")
    by_id, stops, good, bad = {p.id: p for p in data.practices}, [], defaultdict(list), set()
    entries = sorted(p for p in (folder / "exports").iterdir() if p.name not in SYSTEM_FILES)
    data.files = len(entries)
    for i, path in enumerate(entries, 1):
        found = re.fullmatch(r"([a-z0-9_]+)_([0-9]{4}-[0-9]{2})(_(restated|copy|v?[0-9]{1,2}))?\.[a-z]{3,4}",
                             path.name.lower())
        if not found or found[1] not in by_id or not MONTH.fullmatch(found[2]):
            stops.append(f"exports/ item {i} in name order: the name isn't practice_id_YYYY-MM.csv, "
                         "so nobody can tell what it belongs to")
            continue
        practice, month = by_id[found[1]], found[2]
        try:
            good[practice.id, month].append(read_export(path, practice, month, data.practices, stops))
        except Unusable as err:
            bad.add((practice.id, month))
            data.unused.append(f"{path.name}: not used. {str(err)[0].upper()}{str(err)[1:]}")
    if stops:
        raise Stop(stops + [x for x in data.unused if not x.endswith("stop list")])

    for (pid, month), files in sorted(good.items()):
        practice, label = by_id[pid], f"{by_id[pid].name} {month}"
        if month not in practice.expected:
            why = "from before the practice was bought" if month in data.window else "outside the report period"
            data.unused += [f"{m.file}: not used. It's {why}" for m in files]
            continue
        if (pid, month) in bad:
            data.unused += [f"{m.file}: not used. Another file for the same month couldn't be used, "
                            "and it may be the correction" for m in files]
            continue
        chosen = pick(files, label, data)
        if not chosen:
            continue
        practice.months[month] = chosen
        first, limit = min(m.exported for m in files), month_end(month).toordinal() + due
        if first.toordinal() > limit:
            data.checks.append(f"{label}: arrived late, exported {first}, "
                               f"{first.toordinal() - limit} day(s) after the due date")
        for f in sorted(chosen.untied):
            amounts = "" if f in COUNTS else f" ({show(f, chosen.sums[f])} against {show(f, chosen.total[f])})"
            data.checks.append(f"{label}: service lines and the practice's own TOTAL row disagree on "
                               f"{LABEL[f]}{amounts}. The report uses the service lines")
        if chosen.total is None:
            data.unchecked.append(f"{label}: no TOTAL row, so nothing confirms the file is whole")
        for line in sorted(practice.service_lines.keys() - chosen.lines.keys()):
            data.checks.append(f"{label}: no row for {practice.service_lines[line]}. "
                               "A line with nothing to report should be sent as 0")
        if chosen.sums["charges"] or chosen.sums["collections"]:
            # "Fewer than 11" and not "none": the exact count for one month stays protected.
            chosen.too_few = {f for f in ("visits", "scheduled") if chosen.sums[f] < 11}
        for f in sorted(chosen.too_few):
            data.checks.append(f"{label}: money was sent, but fewer than 11 {LABEL[f]}. Is the count missing?")
        if chosen.sums["new_patients"] > chosen.sums["visits"]:
            data.checks.append(f"{label}: more new patients than visits. Does one of them count something else?")
        for f in MONEY:
            if chosen.sums.get(f, 0) < 0:
                data.checks.append(f"{label}: {LABEL[f]} are below zero ({show(f, chosen.sums[f])}). Counted as sent")

    for p in data.practices:
        data.unchecked += [f"{p.name}: the column '{name}' is ignored by its mapping ({why})"
                           for name, why in p.ignored.values()]
    seen = {}
    for p in data.practices:
        for month, m in sorted(p.months.items()):
            numbers = repr(sorted(sorted((f, x) for f, x in v.items() if f != "ending_ar") for v in m.lines.values()))
            if numbers in seen:
                twin, where = seen[numbers]
                m.repeated = twin.repeated = True
                data.checks.append(f"{p.name} {month}: exactly the same numbers as {where}. "
                                   "One of them may be the wrong file")
            seen.setdefault(numbers, (m, f"{p.name} {month}"))
    rising = ("visits", "scheduled", "provider_days", "charges", "collections")
    for p in data.practices:
        for year in sorted({m[:4] for m in p.months}):
            run = [p.months[m].sums for m in sorted(p.months) if m.startswith(year)]
            if len(run) > 2 and all(b[f] > a[f] for a, b in zip(run, run[1:]) for f in rising):
                p.rising.append(year)
                data.checks.append(f"{p.name} {year}: every number is higher each month. "
                                   "Are these year-to-date totals instead of one month?")
    for month, entries in sorted(closed.items()):
        for pid, locked in sorted(entries.items()):
            m = by_id[pid].months.get(month)
            if not m:
                data.unchecked.append(f"{by_id[pid].name} {month}: closed month, "
                                      "but no file was used to compare it with")
                continue
            m.closed_changed = {f for f in m.sums if m.sums[f] != locked[f]}
            if m.closed_changed:
                data.checks.append(f"{by_id[pid].name} {month}: closed month changed. "
                                   f"Changed: {changes(locked, m.sums)}")
    if not any(closed.values()):
        data.unchecked.append("No closed months are listed in config.json, so a changed old month can't be noticed")
    return data
