# type_history: the write routine for type material in TaxonWorks

Every deletion or change of a type material record, its VerbatimTypeStatus or its Confidence goes
through this folder's code. Preserving the original is part of the write, not a step to remember.

- `tw_type_write.js`: loaded into a signed-in TaxonWorks tab. `TWT.capture` reads each complete
  record twice and holds what is incomplete; `TWT.run` writes only with the archive's receipt, holds
  a record that changed since the capture, and reads every record back.
- `unpack.py`: puts a file that left the browser as text pages together and checks its SHA-256.
- `type_history.py`: the archive and the register (capture, result, build, verify, find).
- `selftest.py`: runs the archive side on made-up records; `smoke.sh` calls it.

The register and the original records are data and stay out of git: Dropbox,
`AntCat/2026 AntCat Claude workflow/Type_material_history/` (its README explains it to a reader).
The copy of `type_history.py` in its `tools/` is the one that runs; keep it equal to this one.

## One batch

1. Build the list of operations (see the top of `tw_type_write.js`); upload it and the script into the
   tab; `await TWT.capture(batch, ops)`.
2. Show the pages (`TWT.show(0)`, `get_page_text`, ... in ONE browser_batch), `unpack.py`, copy the
   file to the Mac, check its md5 there, `type_history.py capture FILE`. It prints the receipt.
3. `await TWT.run(receipt, {limit: 1})`, look at the record, then `await TWT.run(receipt)`.
4. Take the result file(s) out the same way: `type_history.py result FILE`, then `verify`.

Records that fail step 1 are listed as held and are not written; the others go on. A record shown as
"STOPPED DURING THE WRITE" or "READ BACK DIFFERS" is repaired by hand from its archived original.

Rules (Brian Fisher, 27 Dec 2026): a specimen that requires review keeps its type material record and
gets the Confidence level "Type status requires review"; the original assertion and the current
assessment are two separate things; successive decisions are separate entries.
