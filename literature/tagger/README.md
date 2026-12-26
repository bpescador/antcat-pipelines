# Treatment tagger: first trial, 26 Dec 2026

Cuts each species treatment out of the Mac library's page texts (start = the name ledger's page, end = the next
treatment) and finds its etymology and type passages. Run from `~/antcat`; reads only. Not yet a tool: `trial_*` are
the measurements behind the plan (AntCat project document `claude/PDF_TO_ANTCAT_PIPELINE_PLAN.md`).

- `trial_sections.py`: etymology and type passages against AntCat's own fields. From 2000 on, 1,159 of the 1,232
  etymologies present in the cut treatment are tagged; type passages work from 1950 on and not before.
- `trial_etymologies.py`: headed etymologies where AntCat's field is empty (2,341).
- `trial_designations.py`: lectotype and neotype designations: 1,694 of the 1,763 AntCat records (96%) are found
  beside the name in the cited paper.
