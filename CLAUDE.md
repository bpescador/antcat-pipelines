# CLAUDE.md — briefing for agent sessions in this repo

You are operating Brian Fisher's AntCat pipeline toolkit on his Mac. Read
`WORKFLOW.md` before acting; for the Bolton NGC cycle read
`bolton/BOLTON_SYNC_RUNBOOK.md`. Those runbooks are the process — this file
is the rules of engagement.

## What you can reach

- **This Mac**: python3 (miniconda), git (push credentials in the keychain),
  the repo at `~/antcat/antcat-pipelines`, data in `~/antcat/taxonworks_sync/`
  and `~/antcat/snapshots/`.
- **The AntCat droplet**: `ssh antcat` (alias in Brian's ssh config). This is
  the PRODUCTION server for antcat.org. Real researchers depend on it.

## Hard rules

1. **Droplet is production.** Read-only by default. The only routine write is
   `export_references.rb` producing its CSV (Stage 1 of WORKFLOW.md). Anything
   beyond that requires Brian's explicit in-session go AND the staged gates:
   DigitalOcean snapshot → dry-run → single canary verified in the live UI →
   ~10-row batch verified → full run. No step skipped, ever.
2. **Show every droplet command before running it.** Never chain a droplet
   write behind an && where it executes without being seen.
3. **Verification gates are stop points.** Stage 2 must print `RESULT: PASS`
   and `join ... 100.00%`; Stage 3 must show 0 duplicate taxon_name_ids and
   near-100% agreement with the prior validated file, with every disagreement
   inspected row-by-row. A failed gate means stop and diagnose — never
   hand-patch outputs, never proceed on "close enough". Plausible counts are
   not validated counts.
4. **Data never enters git.** `.gitignore` enforces it; don't fight it. Data
   goes to `~/antcat/taxonworks_sync/`, snapshots to `~/antcat/snapshots/` as
   dated zips with `MANIFEST.sha256` (recipe in the snapshot CHANGELOGs).
5. **No secrets anywhere** — not in commits, not echoed to the transcript.
   Tokens come from env vars. This repo is public.
6. **Commit style**: small, verified, one concern per commit; message says
   what and why. Push after each verified unit of work. **Before any commit,
   `bash smoke.sh` from the repo root must print SMOKE PASS** — it catches
   truncated files and regressions of the hard-won fixes.
   **Boundary: smoke proves the code, not the pipeline.** A cold clone can
   verify syntax, tripwires, and importability — it cannot verify results,
   because data is not in git by design. The data-side gates run only where
   data lives: Stage 2's `RESULT: PASS` + 100.00% join, Stage 3's duplicate
   and agreement checks, and the diff_history counts oracle (~2 recent-acts /
   ~480 added-refs on the July inputs). SMOKE PASS on a fresh clone is never
   evidence that a pipeline run is correct.
7. **Detached-script provenance**: whenever a script is copied to a server
   (docker cp, curl from raw, scp), record in the session log the commit it
   came from (`git rev-parse --short HEAD`) and the file's md5 — a script
   running off-repo must always be traceable to the exact version.
8. **Anchor-asserted edits**: every scripted change to any file asserts the
   exact text it replaces and fails loudly if absent — a silent no-op leaves
   a file looking updated when it isn't. (Adopted from the genomics projects.)
9. **Command blocks handed to Brian**: one machine per block with a
   `# WHERE:` header, and `&&`-chained so a failed step stops the sequence —
   an unchained failed cp has silently produced an incomplete commit twice.
   Every block that changes a server starts with `test "$(hostname)" =
   <server> &&`, so in the wrong terminal it does nothing: the `# WHERE:`
   line is only a comment, and on 14 Nov 2026 a staging block ran in the
   antcat-prod terminal (harmless that time; the files were already gone).
10. **When Brian gives an instruction that conflicts with a runbook, say so
   before acting** — the runbooks encode hard-won failures (DOI page leak,
   append-ordering bug, wrong-terminal executions). Don't silently override
   them, and don't silently obey either.

11. **Type material in TaxonWorks is changed only through `type_history/`** (Brian, 27 Dec 2026): the
   routine archives the complete original record before it writes, holds a record it cannot archive and
   goes on with the others, and adds every change to the Type Material History Register. No direct
   DELETE or PATCH of a type material record. A specimen that requires review keeps its record.

## Session pattern

Start: `git pull`, `pip install -r requirements.txt` if the smoke env check
warns, read WORKFLOW.md, state which stage you're executing. Before pairing
or attaching any data inputs: `bash data_currency.sh` — it lists what exists
with age and md5 and enforces the same-moment rule on the newest dump/CSV pair.
End: summarize what ran, what was verified, what changed on disk and in git,
and what the next session should pick up. If the session touched process
knowledge, update WORKFLOW.md or the relevant runbook in the same session and
commit it — future sessions only know what's written down.

## Sandbox quirks

Agent sandboxes run with `PYTHONSAFEPATH=1`, which strips the current
directory from `sys.path` — repo-root imports (`import protonym`) fail there
unless you run `PYTHONPATH=. python3 ...`. Also, the agent's `python3` is its
own sandbox environment, not Brian's miniconda: an import that works (or
fails) for the agent says the module is sound, not that Brian's interpreter is
configured the same way.

Copying a file to Brian's Mac can deliver a stale version: on 14 Nov 2026 a
second commit of the same output path wrote the earlier copy, and only the
staging block's `md5sum -c` stopped it. After every copy to the Mac, check the
md5 on the Mac itself; if it is wrong, copy under a new file name. Mac blocks
that send a file on start with `test "$(md5 -q FILE)" = <md5> &&`.

## Context

Deeper background (infrastructure details, open items, decision history)
lives in Brian's AntCat Claude project knowledge, deliberately NOT in this
public repo. If you need it, ask Brian rather than guessing.
