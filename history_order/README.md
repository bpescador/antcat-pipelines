# history_order/

Canonical order of history lines on AntCat protonym pages, derived from production and accepted by Brian on 2026-11-07. Brian's project notes: `claude/HISTORY_ORDER.md`.

## Files

| File | Where it runs | Writes? | Purpose |
|---|---|---|---|
| `history_census.rb` | server | no | Counts history items by kind, and how many are convertible to structured items. |
| `history_order_check.rb` | server | no | Prints pages that already have structured items, in the order the catalog renders them. |
| `history_lines_export.rb` | server | no | Exports every history item (protonym, position, type, text start) to `tmp/history_lines.tsv`. |
| `history_order_classify.py` | Mac | no | Classifies each line into a kind. Reads `/tmp/ho/lines.tsv`, writes `/tmp/ho/rows.json`. |
| `history_order_derive.py` | Mac | no | Derives the order of kinds and its strength. Argument: `species-group`, `genus-group` or `family-group`. |
| `history_order_fixes.py` | Mac | no | Splits order violations into script-fixable pages and pages for review. |
| `reorder_history_by_kind.rb` | server | MODE=write | Reorders pages from `tmp/history_reorder_approved.tsv` with AntCat's own reorder operation. MODE=check by default; ONLY=protonym ids; REVERSE=1 rolls back with the same file. |
| `status_block_survey.rb` | server | no | Sizes the free-text status block (Status as species, Junior/Senior synonym of, Subspecies of): formats, tags, date order, merge risk. |
| `status_block_survey2.rb` | server | no | Subspecies of `{tax}` tags vs terminal taxa; year inversions vs same-year order. |
| `status_block_survey3.rb` | server | no | Same-year citation pairs and reference dates (superseded: compares dates as numbers, which misorders mixed precision). |
| `reference_dates_survey.rb` | server | no | Reference publication dates: precision, gaps, nested references, undated references cited in history. |
| `convert_status_block.rb` | server | MODE=write | Converts the status block to StatusAsSpecies, JuniorSynonymOf, SeniorSynonymOf, SubspeciesOf (one item per citation). Predicts the page and keeps a protonym only if the converted page equals the prediction. Needs AntCat #1591 and #1593. KINDS, ONLY, LIMIT. One activity per protonym. |
| `convert_forms_and_types.rb` | server | MODE=write | Same method for form descriptions (FormDescriptions) and single-citation lectotype/neotype designations (TypeSpecimenDesignation). |
| `small_kinds_survey.rb` | server | no | Sizes junior primary/secondary homonym, replacement name (both directions) and unavailable name lines; tags; the cross-page effect of Replacement name for trailers. |
| `convert_small_kinds.rb` | server | MODE=write | Converts those kinds, one item per line, in two passes: KINDS=homonyms,replaced_by,unavailable first, then KINDS=replacement_for (its trailer is generated from the replaced name's structured homonym items and must show the same names, or the same names plus their citation). {prottac P} becomes {taxac T}, T the terminal taxon. |
| `nested_in_citations.rb` | server | MODE=write | Rewrites "Author, in {ref P}: pages" as "{ref N}: pages" where exactly one nested reference under P has that author and the pages; lists the rest for an editor. |
| `history_census2.rb` | server | no | Progress census for step 2: items by type, free-text lines by kind and rank group, protonyms with only structured, both, or only free-text history. |
| `unavailable_infrasubspecific_survey.rb` | server | no | Shapes of the "As unavailable (infrasubspecific)" and "Declared as unavailable" lines. |
| `convert_unavailable_infrasubspecific.rb` | server | MODE=write | Converts them to UnavailableInfrasubspecificName and DeclaredUnavailableInfrasubspecificName (AntCat #1597), same method as the status block. |
| `remaining_kinds_survey.rb` | server | no | Shapes of the kinds with no structured type before AntCat #1598: misspelling, material referred, first available use, unidentifiable / incertae sedis, also described as new, emendation, unnecessary replacement name. |
| `convert_six_kinds.rb` | server | MODE=write | Converts six of them (AntCat #1598): MisspelledAs, AlsoDescribedAsNew, FirstAvailableUseUnavailableInfrasubspecific, MaterialReferredTo, MaterialOfUnavailableNameReferredHere, IncertaeSedisIn. KINDS=misspelled,also,first_use,material_to,material_here,incertae. {prott}/{prottac} objects become the terminal taxon if the name shown is the same. |
| `higher_names_survey.rb` | server | no | Shapes of the free-text history of genus- and family-group protonyms (subject, connector, object, citation form). |
| `convert_higher_names.rb` | server | MODE=write | Converts genus- and family-group lines (AntCat #1614): PlacementIn, PlacementIncertaeSedisIn, AsGenus, AsRankOf, AsSynonymOf. The subject must render as the protonym's terminal taxon. KINDS=placement,incertae,as_genus,as_rank,as_synonym. |
| `small_kinds2_survey.rb` | server | no | Shapes of the small species-group kinds left on 14 Nov (unresolved homonyms, nomen nudum lines, unnecessary replacement names, duplicated in, subgenus indeterminate, notes on Combination in and designations). |
| `convert_small_kinds_2.rb` | server | MODE=write | Converts them (AntCat #1618, #1619) and the Combination in / designation lines held only for a note. Holds a protonym if a changed line would differ in anything but a final full stop or citation order. |
| `history_next_survey.rb` | server | no | Sizes new free text by month, citation notes, and the species-group leftovers. |

The Python scripts use fixed paths under `/tmp/ho/`; copy the export there first (`cp history_lines_<date>.tsv /tmp/ho/lines.tsv`).

## How to run

Server scripts go in `/var/www/antcat-2/tmp/` and run as `antcat` inside the app container:

```
docker exec -u antcat -w /app -e RAILS_ENV=production [-e MODE=...] antcat-app bundle exec rails runner tmp/<script>.rb
```

Writes: dump the database first (the droplet snapshot does not cover the database volume), check mode, staging write plus REVERSE test, production canary, then the full run.

## First run (2026-11-07)

Species-group: 96.7% of pairwise observations agree with the order. 74 pages broke a strong rule: 47 reordered by script (request_uuid a7a77289-7905-4e5b-b4c0-10b172c8c5c9, canary c81fabc5-70e3-4525-8649-b189d2afcacb), 27 sent for manual review. Data stays out of git.

## Same-year order and the status block (2026-11-07 and 08)

Citations within one reference year keep the editors' order (Brian; AntCat #1593). Reference dates are often missing (1,868 of 13,043) or imprecise (YYYY, YYYYMM), so they cannot decide. Status block on production 2026-11-08: check 61cdd26e (18,165 identical, 837 full stop, 207 year order fixed, 240 held, 0 errors), canary 5697ad09, full run started 09:00. Runner notes: set `ActiveRecord::Base.logger = nil`; long runs with `setsid nohup ... &`; Ctrl-C does not stop `docker exec` without `-t` (kill the PID on the host).

## Small kinds (2026-11-08)

Production: dump `antcat-manual-pre-small-kinds-20261108-1240`; pass 1 check a2d14d21, canary 5f499882 (154759, 154924), write 146e5347: 416 converted, 779 lines. Pass 2 check 70ecaaa6, write a77cf2e1: 319 converted (267 identical, 52 trailer citation added, Brian: "allow group A"); after comparing trailers as displayed, write 45760b8e: 30 more. Items now: JuniorPrimaryHomonymOf 244, JuniorSecondaryHomonymOf 125, HomonymReplacedBy 396, ReplacementNameFor 351, UnavailableName 18. 27 pages held for Bradley (`antcat__replacement_name_mismatches_for_bradley_20261108.xlsx`).

## Six kinds (2026-11-08)

Production: AntCat #1598 deployed (45f8e86), dump `antcat-manual-pre-six-kinds-20261108-1525`; check b469ceaf (3,021 lines, 0 errors), canary 3a75fdf6 (156505), write 45dd7926: 2,601 protonyms, 3,018 lines (misspelled 1,208, first use 531, incertae sedis 393, material referred to 374, material referred here 164, also described as new 348), 742 extra items, 265 held (nothing convertible), 0 errors. Emendation and Unnecessary replacement name skipped (Brian). Structured share after the run: 95.2% (196,824 structured, 9,823 free text).

## Genus- and family-group names (2026-11-14)

AntCat #1614 (merged 611dfea; Brian: keep Bolton's wording, subject first). Staging check 97f7038a, write f2ea815c: 1,106 protonyms, 3,623 lines (placement 1,696, as_synonym 1,089, as_rank 340, as_genus 316, incertae 182), 7,739 extra items, 149 held, 0 errors; staging share 97.1%. Held: citation notes ("[provisional]", "[{tax N}]"), "subsequent authors", "all authors", other wording. Production: see claude/HISTORY_ORDER.md in the AntCat project.

## Citation notes (2026-11-14)

AntCat #1616 (merged 6355519): `history_items.citation_note`, a note printed after a citation ("[Myrmicidae]", "[provisional]", "(see note in bibliography)"), kept as printed. `convert_higher_names.rb` and `convert_status_block.rb` keep such notes (commit 559de2d). Production: dump `antcat-manual-pre-citation-notes-20261114-1001`; higher names check ec24cf0f, canary e1d6c7c4, write e2a09e60 (688 lines); status block check 160f27e5, canary 7944d6ea, write dde62ad4 (518 lines); 0 errors; 2,074 items with a note; structured share 97.8%. `history_next_survey.rb` sized the options (new free text, notes, species-group leftovers).

## Small species-group kinds (2026-11-14)

AntCat #1618 and #1619. Production: dump `antcat-manual-pre-small-kinds-2-20261114-1451`; check 7c863e41, canary b94dd807 (no-op: nothing convertible), write cb544094: 572 lines, 0 errors; structured share 98.1%.

## Free-text status lines behind empty status-act cells (2026-12-30)

`convert_status_block.rb` and `convert_small_kinds_2.rb` take two opt-in flags (Brian, 2026-12-30; plan in the AntCat project, `claude/FREETEXT_STATUS_LINES_PLAN.md`). Without them they behave as before.
- `LOOSE_PAGES=1`: a citation whose pages are not in AntCat's standard format ("supplementary material, 8", "pl. 8, fig. 3", "436 (in key, footnote), 438") is taken whole as its pages, as typed, when AntCat's own page validation accepts it and it holds no other citation (an author and year, "subsequent authors"). The page reads the same.
- `PUNCT=1`: stray punctuation is fixed before a line is parsed: " ;" to ";", a final ";" or ";." to ".", "Status as species;" to "Status as species:", "combination in" to "Combination in". Each such line is listed in the output's detail column with its old text; the result is `punctuation_fixed`.
Offline test on the 17 Dec export: status-block lines parsed 27 of 149 as before, 81 with LOOSE_PAGES, 85 with both.
