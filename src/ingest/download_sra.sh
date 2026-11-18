#!/usr/bin/env bash
# Usage: download_sra.sh RUNLIST OUTDIR [MAX_READS]
# Downloads each SRR in RUNLIST (one per line) to OUTDIR/SRR_1.fastq.gz and SRR_2.fastq.gz.
# MAX_READS (optional) keeps only the first N read pairs, for dev runs. Finished runs are skipped.
set -euo pipefail
RUNLIST=${1:?usage: download_sra.sh RUNLIST OUTDIR [MAX_READS]}
OUT=${2:?usage: download_sra.sh RUNLIST OUTDIR [MAX_READS]}
MAX=${3:-}
for tool in prefetch fasterq-dump gzip; do
  command -v "$tool" >/dev/null || { echo "missing tool: $tool (brew install sratoolkit)" >&2; exit 1; }
done
mkdir -p "$OUT"
while read -r srr; do
  [ -z "$srr" ] && continue
  if [ -s "$OUT/${srr}_1.fastq.gz" ] && [ -s "$OUT/${srr}_2.fastq.gz" ]; then echo "skip $srr"; continue; fi
  echo "fetch $srr"
  prefetch "$srr" -O "$OUT/.sra" >/dev/null
  fasterq-dump --split-files -O "$OUT" "$OUT/.sra/$srr/$srr.sra" >/dev/null
  rm -rf "$OUT/.sra/$srr"  # keep disk use low: one run at a time
  for r in 1 2; do
    if [ -n "$MAX" ]; then
      head -n $((MAX * 4)) "$OUT/${srr}_$r.fastq" | gzip > "$OUT/${srr}_$r.fastq.gz"
      rm "$OUT/${srr}_$r.fastq"
    else
      gzip -f "$OUT/${srr}_$r.fastq"
    fi
  done
done < "$RUNLIST"
rm -rf "$OUT/.sra"
