# Data request email to a practice

Copy this and change the parts in brackets. General information, not legal or medical advice. Ask your privacy adviser before anyone shares health-related files, even if they only contain counts.

---

**Subject:** Monthly numbers for [Practice name]: counts only, no patient data

Hi [Name],

We're making one monthly report for all our practices. You don't need to change how you count anything. We only need to know what each number means, so we never add up two different things.

**Please send counts and totals only.** No patient names, birth dates, record or account numbers, contact details, diagnosis codes or lists of visits. If a file contains any of those, please don't send it. Tell me instead, and we'll sort it out together.

**One CSV file per month**

- **Name:** `[practice_id]_2026-06.csv`. Save it from Excel as "CSV UTF-8".
- **When:** after the month is over, and by the 10th of the next month.
- **Rows:** one per service line, plus a `TOTAL` row from your own system. Please don't calculate the TOTAL yourself. It's how we check that nothing is missing.
- **This month only.** Not year to date.
- **Zero is a number, blank is not.** If nothing happened, write 0, not a dash. If you don't know, tell me.

**Columns,** with your own names for them:

1. Practice name
2. Month, such as 2026-06
3. Export date, such as 2026-07-05
4. Service line
5. Visits
6. New patients
7. No-shows
8. Scheduled appointments (the number you divide no-shows by)
9. Charges
10. Collections
11. Provider days
12. Money still owed to you at month end (ending A/R), if you have it

**If you use Excel:** it likes to rewrite dates. Before you type anything, select the month and export date columns and set their format to Text. Save as CSV, and don't open the CSV in Excel again before sending it. If your dates still look like 7/5/2026, tell me whether that's July 5 or May 7. Delete empty columns at the end.

**Once:** please fill in the attached definitions sheet.

**If an old month changes later,** send the whole month again with the new export date and `_restated` in the name: `[practice_id]_2026-04_restated.csv`. Please don't replace the old file. And tell me what changed.

Thanks,
[Your name]
[ops@example.com, 555-0142]
