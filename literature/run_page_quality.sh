#!/usr/bin/env bash
# run_page_quality.sh -- the overnight run on Brian's Mac: check, score and repair the text of the description pages.
#   1 a private python environment with numpy and opencv (first run only), the self-test, tesseract's languages
#   2 a trial of 40 pages, so a problem shows within minutes
#   3 protonym_pdf_check.py without new OCR: which PDF page each name is on, with the PDFs as they are now
#   4 page_quality.py on every description page and the page after it
# Writes only in OUT and in ~/antcat/literature/.venv_page_quality. No server, no AntCat, no change to the library.
# Usage: bash literature/run_page_quality.sh OUT PROTONYMS.tsv OLD_CHECK.tsv LANGUAGES.tsv [JOBS] [MAX_MINUTES]
# Stopped or out of time: run the same command again; finished steps and pages are kept.
set -euo pipefail
OUT=${1%/}; PROT=$2; OLD=$3; LANGS=$4
CORES=$(sysctl -n hw.ncpu 2>/dev/null || nproc); JOBS=${5:-$((CORES > 3 ? CORES - 2 : 1))}; MINUTES=${6:-660}
LIB=${ANTCAT_LIBRARY:-$HOME/antcat/literature}; V=$LIB/.venv_page_quality
HERE=$(cd "$(dirname "$0")" && pwd)
trap 'echo "STOPPED at line $LINENO. Nothing in the library or on AntCat was changed. Paste the lines above."' ERR
mkdir -p "$OUT"
exec > >(tee -a "$OUT/run.log") 2>&1
echo "===== 1 setup: $JOBS pages at a time, at most $MINUTES minutes; $(date)"
for f in "$PROT" "$OLD" "$LANGS" "$LIB/library.sqlite"; do test -s "$f" || { echo "missing: $f"; false; }; done
command -v pdftoppm >/dev/null || { echo "pdftoppm is missing"; false; }
HAVE=$(tesseract --list-langs 2>&1)
for g in eng fra deu ita spa por nld lat rus; do grep -qx "$g" <<<"$HAVE" || { echo "tesseract lacks $g"; false; }; done
if ! "$V/bin/python" -c 'import cv2, numpy' 2>/dev/null; then
  python3 -m venv "$V"
  "$V/bin/python" -m pip install -q --disable-pip-version-check numpy opencv-python-headless
fi
PY=$V/bin/python
"$PY" "$HERE/page_quality.py" --self-test
echo "===== 2 trial of 40 pages"
"$PY" "$HERE/page_quality.py" --library "$LIB" --check "$OLD" --out "$OUT/trial" --languages "$LANGS" --jobs "$JOBS" --limit 40
ERRORS=$(awk -F'\t' 'NR>1 && $5=="error"' "$OUT/trial/pages.tsv" | wc -l | tr -d ' ')
[ "$ERRORS" -le 2 ] || { echo "$ERRORS of 40 trial pages failed"; false; }
echo "TRIAL OK. The long part starts now; leave the Mac plugged in with the lid open."
echo "===== 3 where each name is, with the PDFs as they are now"
if [ ! -s "$OUT/check.tsv" ]; then
  "$PY" "$HERE/../pdfs/protonym_pdf_check.py" --library "$LIB" --protonyms "$PROT" --out "$OUT/check_part.tsv" --no-reocr
  mv "$OUT/check_part.tsv" "$OUT/check.tsv"
fi
echo "===== 4 all pages"
"$PY" "$HERE/page_quality.py" --library "$LIB" --check "$OUT/check.tsv" --out "$OUT" --languages "$LANGS" --jobs "$JOBS" --max-minutes "$MINUTES"
echo "===== RUN FINISHED $(date): $OUT/summary.txt"
