# knowledge/ (not in git)

`knowledge/` holds Mesa's student roster and past pre-reads, which are personal data, so it is git-ignored.
To rebuild it on a new machine:

1. Export the *Pre Reads* tab of the C4 ToF Tracker as CSV.
2. Put the student roster workbook (`C4_ ToF - Original.xlsx`, tab *Students*) in `data/`.
3. Run `python build_knowledge.py "<Pre Reads.csv>" "data/C4_ ToF - Original.xlsx"`.
