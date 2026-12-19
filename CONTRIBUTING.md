# Suggest a change

Corrections are welcome, especially a broken file that the report accepts without a warning.

Open an issue with:

1. What you expected and what happened instead
2. A small **made-up** CSV that shows it

**Never post real exports, clinic names, amounts or patient data.**

If you change the code:

- Python 3.10+ standard library only.
- Read files only. Never change or delete them.
- Never print text from an export in an error message. Give the file, line and column.
- If a check can't run, say so in the report.
- Add a test that fails without your change, then run `python3 -m unittest discover -s tests`.
