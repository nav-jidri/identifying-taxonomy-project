#!/usr/bin/env bash
# Usage: make_asv.sh FASTQ_DIR OUTDIR
# Paired MiFish-U reads (FASTQ_DIR/SRR_1.fastq.gz, SRR_2.fastq.gz) -> OUTDIR/asv.fasta + OUTDIR/table.tsv.
# Sample name = SRR id. Per-sample primer detection rate goes to OUTDIR/primer_rates.tsv.
set -euo pipefail
IN=${1:?usage: make_asv.sh FASTQ_DIR OUTDIR}
OUT=${2:?usage: make_asv.sh FASTQ_DIR OUTDIR}
FWD=GTCGGTAAAACTCGTGCCAGC            # MiFish-U-F
REV=CATAGTGGGGTATCTAATCCCAGTTTG      # MiFish-U-R
RC_FWD=GCTGGCACGAGTTTTACCGAC         # reverse complements, trimmed where reads run through the amplicon
RC_REV=CAAACTGGGATTAGATACCCCACTATG
for tool in fastp cutadapt vsearch; do
  command -v "$tool" >/dev/null || { echo "missing tool: $tool (brew install fastp vsearch; cutadapt via uv)" >&2; exit 1; }
done
mkdir -p "$OUT/tmp" "$OUT/logs"
printf 'sample\tpairs_in\tpairs_with_primers\tpct_primers\n' > "$OUT/primer_rates.tsv"
: > "$OUT/tmp/all_reads.fa"

for r1 in "$IN"/*_1.fastq.gz; do
  s=$(basename "$r1" _1.fastq.gz); r2="$IN/${s}_2.fastq.gz"; t="$OUT/tmp/$s"
  fastp -i "$r1" -I "$r2" -o "$t.t1.fq.gz" -O "$t.t2.fq.gz" -q 20 -l 100 --detect_adapter_for_pe \
        -j "$OUT/logs/$s.fastp.json" -h /dev/null 2>"$OUT/logs/$s.fastp.log"
  cutadapt -g "$FWD" -G "$REV" -a "$RC_REV" -A "$RC_FWD" --discard-untrimmed -e 0.15 --times 2 \
           -o "$t.c1.fq.gz" -p "$t.c2.fq.gz" "$t.t1.fq.gz" "$t.t2.fq.gz" > "$OUT/logs/$s.cutadapt.log"
  total=$(awk '/Total read pairs processed/{gsub(",","",$NF); print $NF}' "$OUT/logs/$s.cutadapt.log")
  kept=$(awk '/Pairs written/{gsub(",","",$5); print $5}' "$OUT/logs/$s.cutadapt.log")
  pct=$(awk -v k="${kept:-0}" -v t="${total:-0}" 'BEGIN{printf "%.1f", t ? 100*k/t : 0}')
  printf '%s\t%s\t%s\t%s\n' "$s" "$total" "$kept" "$pct" >> "$OUT/primer_rates.tsv"
  echo "$s: $pct% of pairs have primers"
  if awk -v p="$pct" 'BEGIN{exit !(p < 50)}'; then
    echo "ERROR: <50% primer detection in $s - wrong primers or non-MiFish run" >&2; exit 1
  fi
  vsearch --fastq_mergepairs "$t.c1.fq.gz" --reverse "$t.c2.fq.gz" --fastq_allowmergestagger --fastqout "$t.merged.fq" --quiet 2>"$OUT/logs/$s.merge.log"
  vsearch --fastq_filter "$t.merged.fq" --fastq_maxee 1 --fastq_minlen 140 --fastq_maxlen 220 \
          --relabel "${s}_" --sample "$s" --fasta_width 0 --fastaout "$t.fa" --quiet 2>>"$OUT/logs/$s.merge.log"
  cat "$t.fa" >> "$OUT/tmp/all_reads.fa"
  rm -f "$t".*.fq* "$t.merged.fq"
done

A="$OUT/tmp"
vsearch --derep_fulllength "$A/all_reads.fa" --minuniquesize 2 --sizeout --fasta_width 0 --output "$A/derep.fa" --quiet
vsearch --cluster_unoise "$A/derep.fa" --minsize 8 --sizein --sizeout --fasta_width 0 --centroids "$A/zotu.fa" --quiet
vsearch --uchime3_denovo "$A/zotu.fa" --sizein --sizeout --fasta_width 0 --nonchimeras "$A/nochim.fa" --quiet
awk '/^>/{printf(">asv_%06d\n", ++n); next} 1' "$A/nochim.fa" > "$OUT/asv.fasta"
vsearch --usearch_global "$A/all_reads.fa" --db "$OUT/asv.fasta" --id 0.97 --otutabout "$OUT/table.tsv" --quiet
echo "ASVs: $(grep -c '>' "$OUT/asv.fasta"); table: $OUT/table.tsv; primer rates: $OUT/primer_rates.tsv"
