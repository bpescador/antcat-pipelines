# type_check: AntCat's type text against the original descriptions

First used 26 Dec 2026 for the papers of 2017 to 2024 (1,243 names, 147 corrections). Data and results stay on the Mac, `~/antcat/literature/review10_<date>/`; run from that folder (paths are relative to it, page texts in `../pages`, PDFs in `../pdf`).

1. `cut.py` cuts each treatment (years are set in the script) into `names.pkl`.
2. `compare2.py names.pkl` looks up every date, number, code, place, collector, caste and depository of AntCat in the treatment (T), then in the whole paper (P), and adds up the paratypes (S). Output `cmp2.pkl`.
3. `win.py`, then `compare2.py names_w.pkl cmpw.pkl`: for treatments cut in the wrong place, the stretch of the paper that shares most words with AntCat.
4. `series.py` compares series by series: count, numbers and collector must stand near the series' own date. Finds what 2 cannot: a value that is in the paper but belongs to another series.
5. `extra.py`: no kind of primary type, caste, codes, depository of the holotype.
6. `view.py ID ...` shows AntCat and the paper side by side. Every finding is read, then its page image: `crop2.py` cuts it from `rows2.py` (data, not in git).

Not found by any step, so read for it: a count that differs while AntCat's own sum is right in papers that do not repeat a date per series. No output is written to AntCat.
