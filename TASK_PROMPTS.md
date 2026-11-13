# TASK_PROMPTS.md — one prompt per task

How to use: open a new AI chat, paste **AI_CONTEXT.md**, then paste the prompt for your task (everything
inside its box). When done, run the tests, open a PR, and update your section of `docs/TASK_BOARD.md`.

Order (backend done by Sunday night):

| When | Dev A (M3 Pro) | Dev B (Air) |
|---|---|---|
| Fri night | T00 → T10 (start download) → T11a | T20 → T21 |
| Sat | T10 finish → T12 → T13 · T11 runs in background | T23 → T24 → T40 harness |
| Sun | T30 → run T40 on real reference | T41 pipeline + figures → integration test |
| Sun night | **Backend freeze**: `run_pipeline` works on real reference + mocks + real dataset | |

---

## T00 — Repo setup (Dev A, no AI needed, ~30 min)

Run on the M3 Pro. Replace `<you>` and `<teammate>` with GitHub usernames.

```bash
gh auth login
uv init edna-biodiversity --no-workspace && cd edna-biodiversity
uv python pin 3.12
mkdir -p src/{reference,ingest,models,uncertainty,simulate,baseline,diversity,evaluation,experiments,pipeline} \
         scripts/figures tests/fixtures docs shared_data data
touch src/__init__.py && for d in src/*/; do touch "$d/__init__.py"; done
rm -f main.py hello.py
printf "data/\n.venv/\n__pycache__/\n*.pyc\n.env\n.DS_Store\n" > .gitignore
touch shared_data/.gitkeep
# copy AI_CONTEXT.md, TASK_PROMPTS.md into the root and TASK_BOARD.md into docs/
uv add torch numpy pandas pyarrow scikit-learn biopython umap-learn matplotlib cutadapt
uv add --dev pytest
cat >> pyproject.toml <<'EOF'

[tool.pytest.ini_options]
pythonpath = ["."]
testpaths = ["tests"]
EOF
uv run python -c "import torch; print('mps', torch.backends.mps.is_available())"
git init -b main && git add . && git commit -m "chore(T00): skeleton, contracts, task board"
gh repo create edna-biodiversity --private --source=. --remote=origin --push
git checkout -b develop && git push -u origin develop
gh api -X PUT repos/<you>/edna-biodiversity/collaborators/<teammate> -f permission=push
```

Both Macs: `brew install mmseqs2 blast vsearch fastp seqkit sratoolkit` (Dev B only needs `mmseqs2 blast`).
Acceptance: Dev B can `git clone`, `uv sync`, `uv run pytest` (0 tests is fine).

---

## T10 — Reference database builder (Dev A)

```
TASK T10: build the 12S MiFish reference database.

Files to create: src/reference/build_reference.py, src/reference/split.py, tests/test_reference.py,
tests/fixtures/ncbi_sample.gb (a few small hand-made GenBank records for tests).

build_reference.py (CLI: --out-dir, --email, --api-key optional, --max-records, --cache-dir):
1. Query NCBI nucleotide with Biopython Entrez for 12S / mitochondrial genome records of
   Actinopterygii and Chondrichthyes, e.g.
   '(12S[Title] OR "complete genome"[Title] OR mitochondrion[Title]) AND (Actinopterygii[Organism] OR
   Chondrichthyes[Organism]) AND 150:20000[SLEN] AND mitochondrion[Filter]'.
   Use esearch with usehistory, efetch in batches of 200 (rettype=gb), sleep to respect rate limits
   (3/s without key, 10/s with key), cache raw batches in --cache-dir so re-runs don't re-download.
2. For each record keep accession.version, organism name and taxid (from the source feature db_xref).
   Drop records whose organism is not a binomial (contains "sp.", "cf.", "aff.", digits, or < 2 words).
3. Extract the MiFish-U insert with cutadapt as a linked adapter on both orientations:
   cutadapt -g "GTCGGTAAAACTCGTGCCAGC...CAAACTGGGATTAGATACCCCACTATG" --discard-untrimmed
   -e 0.15 --revcomp, keep inserts of 140–220 bp. (The second primer here is the reverse complement of
   the MiFish-U reverse primer.)
4. Fetch lineage for each unique taxid via Entrez efetch db=taxonomy (batch 200), take
   genus, family, order, class from LineageEx. Drop records missing genus or family.
5. Deduplicate: identical sequence + same species → keep one; identical sequence shared by different
   species → drop all copies and log them to out_dir/ambiguous.tsv.
6. Write reference.fasta and reference_taxonomy.tsv exactly as in the contract, plus build_log.txt with
   counts after every step.

split.py (CLI: --reference-dir, --heldout-fraction 0.15, --seed 0) writes split.tsv:
- heldout: randomly choose ~15% of species, only from genera that have >= 2 species (so genus fallback
  is testable). All sequences of those species are heldout.
- remaining species: >= 3 sequences → 1 test, 1 val, rest train; 2 → 1 test, 1 train; 1 → train.

Tests (no network): parse the GenBank fixture, binomial filter, dedup rules (incl. cross-species
conflict), split rules (heldout species have no train rows, every accession appears once, seeded =
reproducible). Mock the Entrez and cutadapt calls.

Acceptance: every FASTA accession has exactly one taxonomy row and one split row; no duplicate
sequences; build_log shows counts. Expect a few thousand sequences / ~1000+ species; report the numbers.
```

Dev A: once built, copy `reference.fasta`, `reference_taxonomy.tsv`, `split.tsv` to `shared_data/reference/`
if under ~20 MB total, so Dev B can run baselines on real data.

---

## T11a — Pick the real dataset (Dev A, ~45 min, any AI with web search, or by hand)

```
TASK T11a: find ONE public marine 12S MiFish eDNA dataset to use as real-world data.
Requirements: MiFish-U (or MiFish-E) primers, paired-end Illumina in NCBI SRA or ENA, sample
coordinates and dates available (in BioSample attributes or the paper's supplement), ideally a
published processed ASV/OTU table with sequences (Dryad/Zenodo/GitHub/supplement).
Give 3 candidates with: paper citation, BioProject accession, number of runs, total size in GB,
primers used, where the metadata is, whether processed ASV tables exist.
Do NOT invent accessions. Mark anything you could not verify. I will check each one on NCBI myself.
```

Dev A: verify the chosen BioProject on ncbi.nlm.nih.gov/sra by hand. Pick 10–20 samples.
**If a processed ASV table + sequences exist, use them and skip most of T11.**

---

## T11 — Real eDNA → ASVs (Dev A, runs in the background Sat)

```
TASK T11: shell + python pipeline that turns SRA paired-end 12S runs into contract sample-set files.

Files: src/ingest/download_sra.sh, src/ingest/make_asv.sh, src/ingest/to_contract.py,
src/ingest/README.md.

download_sra.sh RUNLIST OUTDIR [MAX_READS]: for each SRR in RUNLIST (one per line), prefetch then
fasterq-dump --split-files, gzip, optional head to MAX_READS read pairs for dev runs. Skip runs already
done. Process one run at a time and delete the .sra after conversion (disk).

make_asv.sh FASTQ_DIR OUTDIR: per sample
 1. fastp (adapter + quality trim, -q 20, length >= 100)
 2. cutadapt: remove MiFish-U primers from R1/R2 (-g FWD -G REV, --discard-untrimmed); report % reads
    with primers (log it; < 50% means wrong primers → stop)
 3. vsearch --fastq_mergepairs, --fastq_filter --fastq_maxee 1 --fastq_minlen 140 --fastq_maxlen 220,
    relabel reads with sample name (--relabel SAMPLE.)
 Then across all samples:
 4. concatenate, vsearch --derep_fulllength --minuniquesize 2 --sizeout
 5. vsearch --cluster_unoise (minsize 8) → --uchime3_denovo → ASVs (relabel asv_000001 ...)
 6. vsearch --usearch_global all reads vs ASVs --id 0.97 --otutabout table.tsv
to_contract.py: converts the wide OTU table to long asv_table.tsv (drop zeros), writes asv.fasta,
and builds samples.tsv from a user-provided metadata CSV (sample_id, latitude, longitude, date,
depth_m) plus a --dataset name. Missing metadata → empty cells, logged.

README: exact commands, tool versions, the primer-detection rate per sample, disk use.
Acceptance: run on 3 samples with MAX_READS=50000 first; output files match the contracts.
```

Commit the final `asv.fasta`, `asv_table.tsv`, `samples.tsv` to `shared_data/real/` (they are small).

---

## T12 — Encoding, CNN, training, classify (Dev A, coordinator reviews)

```
TASK T12: the 1D CNN classifier.

Files: src/models/encoding.py, src/models/augment.py, src/models/cnn.py, src/models/train.py,
src/models/classify.py, tests/test_models.py.

encoding.py: one_hot(seq, length=220) -> float32 array (4, length); A,C,G,T channels, N/other = all
zeros; sequences longer than length are centre-cropped, shorter are right-padded with zeros.
augment.py (train only, numpy rng): random trim of 0–8 bp at each end, substitutions at rate
U(0, 0.01), with prob 0.2 one 1–2 bp insertion or deletion. Seeded.
cnn.py: Conv1d(4,64,k7,p3)-BN-ReLU-MaxPool2 → Conv1d(64,128,k5,p2)-BN-ReLU-MaxPool2 →
Conv1d(128,256,k3,p1)-BN-ReLU → global average pool → 256-d embedding → Dropout(0.3) →
Linear(256, n_species). forward returns logits; method embed(x) returns the 256-d vector.
train.py: train(reference_dir, seed, epochs) per the interface in AI_CONTEXT.
 - classes = species that have any split==train row (labels.json: index -> species).
 - each epoch samples K=20 augmented copies per train sequence (fresh augmentation every epoch),
   class-balanced sampling (WeightedRandomSampler).
 - AdamW lr 1e-3, wd 1e-4, cosine schedule, batch 256, device mps/cpu, early stop on val loss
   (patience 5); val = split==val sequences (no augmentation). If a species has no val row it simply
   isn't in val.
 - saves model.pt (state_dict), labels.json, config.json (length, arch, seed, epochs, train time).
 - T13 adds calibration; for now write temperature.json = {"T": 1.0}.
classify.py: classify(asv_fasta, reference_dir, out_dir, tau) per interface.
 - logits / T → softmax over species.
 - rank fallback: if max species prob >= tau → species, status assigned; else sum probs to genus using
   reference_taxonomy.tsv, if max >= tau → genus, low_confidence; else family likewise; else
   unresolved (empty predicted_taxon). confidence = the prob at the reported rank.
 - writes predictions.tsv (method=cnn, cluster_id empty) and probabilities.parquet (prob >= 1e-4).
 - batch inference, works on CPU.

Tests: one_hot shapes/padding/N handling; augment is seeded and keeps length within bounds; a tiny
training run on tests/fixtures/reference (2 epochs, CPU) produces model files; classify on
tests/fixtures asv.fasta writes valid contract columns/values; rank fallback unit test with a fake
probability vector.

Acceptance: on the real reference, species-level accuracy on split==test (no augmentation) is reported
in the training log, along with training time on mps.
```

---

## T13 — Calibration + τ selection (Dev A, coordinator reviews)

```
TASK T13: calibrate CNN confidence.

Files: src/models/calibrate.py, changes to src/models/train.py (call calibrate at the end),
tests/test_calibrate.py.

- fit_temperature(logits, labels) -> float: optimise log T with LBFGS on NLL over the val set.
- ece(confidences, correct, n_bins=15) -> float (equal-width bins).
- After training: compute val logits, fit T, write temperature.json {"T": ..., "ece_before": ...,
  "ece_after": ..., "nll_before": ..., "nll_after": ...}.
- choose_tau: on val (known species) + a slice of heldout sequences, sweep tau in 0.3..0.95 and pick
  the tau that maximises (species accuracy on known assigned) − (fraction of heldout wrongly assigned at
  species). Save chosen tau into config.json. classify() keeps the tau argument; the pipeline passes the
  saved value.
Tests: temperature fitting recovers T≈2 when logits are a known model's logits ×2 (synthetic);
ece of a perfectly calibrated synthetic set is ~0; ece of overconfident set > 0.
Acceptance: ece_after < ece_before on the real reference; numbers in the log.
```

---

## T30 — Novelty clustering (Dev A, coordinator reviews)

```
TASK T30: cluster low-confidence sequences into candidate novel taxa.

Files: src/uncertainty/novelty.py, tests/test_novelty.py.
cluster_unresolved(asv_fasta, predictions, reference_dir, out_dir) per interface:
- take ASVs with status in {low_confidence, unresolved}; if fewer than 10, set no clusters and return.
- embeddings = CNN embed() (load model from reference_dir/model).
- UMAP(n_components=10, n_neighbors=15, min_dist=0.0, random_state=0) on embeddings, then
  sklearn.cluster.HDBSCAN(min_cluster_size=5) → cluster_id (-1 noise). Also a 2-D UMAP saved to
  out_dir/novelty_umap.tsv (asv_id, x, y, cluster_id) for plots.
- rewrite predictions.tsv with cluster_id filled for those ASVs.
Evaluation helper evaluate_novelty(predictions, truth) -> dict: for truth in_reference=false ASVs:
fraction flagged not-species-assigned (novelty recall); AUROC of (1 − confidence) known vs novel;
adjusted Rand index of cluster_id vs true species among clustered novel ASVs. Writes novelty_metrics.json.
Tests: on synthetic embeddings with 3 well-separated blobs, HDBSCAN finds 3 clusters; fewer than 10
ASVs → no crash.
```

---

## T20 — Synthetic reference + mock communities (Dev B, FIRST — it unblocks both)

```
TASK T20: simulator.

Files: src/simulate/make_fixture.py, src/simulate/mock_community.py, tests/test_simulate.py,
generated tests/fixtures/ (committed, small).

make_fixture.py --out tests/fixtures --seed 0:
 - fake reference: 3 families × 3 genera × 4 species = 36 species, 3 sequences each, length 170.
   Build a tree-like structure so it is learnable: random family root sequence; genus = family root
   with 8% substitutions; species = genus with 3% substitutions; each sequence = species with 0.5%.
 - accessions FAKE000001..., taxonomy with order "Fakiformes", class "Actinopterygii".
 - split.tsv using the SAME rules as T10's split.py (15% heldout species from genera with >=2 species;
   3 sequences → 1 test, 1 val, 1 train). Re-implement the rules here; do not import Dev A's module.
 - then calls mock_community on that reference to produce tests/fixtures/mock/ (3 samples).
mock_community.py (CLI: --reference-dir, --out, --n-samples 10, --species-per-sample 15-40,
--include-heldout true, --seed):
 - draws species ONLY from split in {test, heldout} (so mocks are never training data); with
   --include-heldout, ~15% of chosen species are heldout ones.
 - abundances ~ Dirichlet(alpha=0.5) × total reads (20,000 per sample); for each species pick one of
   its test/heldout sequences, add 0–2 random substitutions → ASV; read_count = its abundance (round,
   drop zeros). Same ASV sequence across samples keeps the same asv_id.
 - writes asv.fasta, asv_table.tsv, samples.tsv (random plausible lat/lon in the Caribbean and
   dates in 2023, dataset="mock"), truth.tsv (in_reference=false for heldout species), and
   diversity_truth.tsv (method=truth, mode=hard, computed directly from the true species counts).
Tests: all files pass schema checks (columns, allowed values, types); every asv_id in the table is in
asv.fasta and truth.tsv; no train-split sequence used; seeded runs are identical.
```

---

## T21 — Diversity metrics (Dev B)

```
TASK T21: diversity.

Files: src/diversity/metrics.py, tests/test_diversity.py.
compute_diversity(asv_table, predictions, out_path, probabilities=None) per interface:
- for each (sample, method) in predictions × asv_table:
  hard: counts per species from ASVs with status assigned and rank species → richness, Shannon (ln),
        Simpson (1 − Σp²).
  soft (only if probabilities given, method cnn): E[n_j] = Σ_i read_count_i · P(j|x_i); p_j =
        E[n_j]/Σ E; Shannon/Simpson from p_j; richness = #taxa with E[n_j] >= 1.
- empty sample (no assigned reads) → richness 0, shannon 0, simpson 0 (document this).
- single species → richness 1, shannon 0, simpson 0.
- also expose pure functions shannon(counts), simpson(counts), richness(counts) for reuse.
Tests (>= 8): hand-computed Shannon/Simpson on [10,10] (ln2, 0.5), [1,1,1,1], single species, empty,
hard ignores low_confidence/unresolved, soft E[n_j] on a 2-ASV hand example, soft richness threshold,
output columns/allowed values, multiple samples and methods in one file.
```

---

## T23 — MMseqs2 and BLAST baselines (Dev B)

```
TASK T23: baseline classifiers that implement classify(asv_fasta, reference_dir, out_dir, tau).

Files: src/baseline/common.py, src/baseline/mmseqs.py, src/baseline/blast.py, tests/test_baseline.py.
Use only split in {train, val} sequences as the database (so the test/heldout comparison with the CNN
is fair). Build DBs lazily into reference_dir/mmseqs/ and reference_dir/blast/ keyed by a hash of the
database FASTA.
mmseqs.py: mmseqs easy-search query db result tmp --search-type 3 -e 1e-5 --max-seqs 50
  --format-output "query,target,pident,alnlen,qlen,bits".
blast.py: makeblastdb -dbtype nucl; blastn -task megablast -max_target_seqs 50 -evalue 1e-5
  -outfmt "6 qseqid sseqid pident length qlen bitscore".
common.py: shared assignment from hits:
 - keep hits with alignment coverage >= 0.9 of qlen; take hits within 1% identity of the best hit.
 - lowest common ancestor of their taxonomies; then identity thresholds decide max rank:
   species if pident >= 98 and LCA resolves species; genus if >= 95; family if >= 90; else unresolved.
 - status: species → assigned, genus/family → low_confidence, none → unresolved.
   confidence = best pident / 100. tau is accepted but ignored (document).
 - writes predictions.tsv with method mmseqs2 / blast.
Tests: LCA + threshold logic on hand-made hit tables (no tools needed); one integration test on
tests/fixtures marked @pytest.mark.skipif(shutil.which("mmseqs") is None) etc.
```

---

## T24 — Evaluation metrics (Dev B, coordinator reviews)

```
TASK T24: evaluation.

Files: src/evaluation/metrics.py, tests/test_evaluation.py.
evaluate(predictions, truth, reference_taxonomy, out_path) per interface → metrics.tsv.
- join predictions to truth on asv_id; build the predicted lineage from predicted_taxon + rank using
  reference_taxonomy (a genus call has genus + family; species call has all three).
- for each method × rank in (species, genus, family) × subset in (known, novel, all):
  correct at rank r = predicted lineage has a value at r and it equals truth at r.
  accuracy = correct / n. precision/recall/f1 = macro over true taxa at rank r (sklearn), treating
  "no call at r" as its own label "__none__" that is excluded from the macro average labels.
- novel subset: also report in the log the fraction wrongly assigned at species (should be low).
- ece column: for method cnn, rank species, subset known: ECE (15 bins) of confidence vs correct;
  other rows empty.
Tests: hand-made 6-ASV example with known accuracy at each rank; genus call counts as correct at
genus/family and not at species; novel subset handling; ece on perfectly calibrated toy data ≈ 0.
```

---

## T40 — Reference-completeness harness (Dev B writes, Dev A runs)

```
TASK T40: experiment harness.

Files: src/experiments/subset_reference.py, src/experiments/completeness.py, tests/test_experiments.py.
subset_reference(reference_dir, remove_fraction, seed, out_dir): remove that fraction of species
that have split in {train, val} (seeded). Delete only the train/val rows of removed species; keep
every test/heldout row untouched so the evaluation sets are identical across runs. Write a fresh reference_dir
(fasta, taxonomy, split) + removed_species.txt. R = remaining_train_species / original_train_species.
completeness.py (CLI: --reference-dir, --mock-dir, --fractions 0 0.2 0.4 0.6, --reps 3, --out
data/runs/completeness, --epochs, --skip-existing):
 for fraction, rep: subset → train() (CNN) → classify with cnn, mmseqs2, blast on the mock asv.fasta
 → evaluate against truth (truth in_reference must be recomputed per run: a species removed from
 training counts as novel for that run) → compute_diversity → diversity error vs diversity_truth
 (absolute error in richness, Shannon, Simpson per sample). fraction 0 runs once per rep seed.
 Append rows to results.tsv: fraction, R, rep, method, mode, rank, accuracy, f1, ece,
 richness_abs_err, shannon_abs_err, simpson_abs_err. Resumable (--skip-existing).
Tests: subset_reference removes the right fraction, keeps test/heldout rows, is seeded; the harness
runs end to end on tests/fixtures with epochs=1 and fractions 0 0.5, reps 1 (mark slow, CPU).
```

Dev A runs it on the M3 Pro: `uv run python -m src.experiments.completeness --reference-dir data/reference --mock-dir data/mock --reps 3`.

---

## T41 — Pipeline entry point + figures (Dev B)

```
TASK T41: one command for the whole backend, plus figure scripts.

Files: src/pipeline/run.py, scripts/figures/*.py, tests/test_pipeline.py.
run.py CLI: --asv-fasta --asv-table --samples --reference-dir --out [--truth] [--methods cnn mmseqs2
blast] [--tau from model config by default].
Steps: classify per method → cluster_unresolved on cnn predictions → concatenate predictions.tsv
(all methods) + probabilities.parquet → compute_diversity → if --truth: evaluate + novelty metrics →
copy samples.tsv → write out/run_summary.json (counts per status per method, timings).
This output folder is exactly what the web app will read later.
Figures (matplotlib, PNG 300 dpi, each script reads only data/runs/...):
 fig_accuracy_by_rank.py (methods × rank bars, known subset), fig_reliability.py (CNN reliability
 diagram before/after temperature scaling — needs temperature.json and val predictions),
 fig_novelty_umap.py (2-D UMAP coloured by cluster, novel truth marked), fig_diversity_hard_soft.py
 (estimated vs true Shannon per sample, per method/mode), fig_completeness.py (accuracy and diversity
 error vs R with mean ± sd over reps, one line per method).
Tests: run.py end to end on tests/fixtures (CNN trained 1 epoch in the test, baselines skipped if tools
missing) produces all output files with valid schemas.
```

---

## Review prompt (paste into a different AI, or into the coordinator chat for T12/T13/T24/T30)

```
Review this diff against AI_CONTEXT.md (pasted above). Check: contract compliance (columns, allowed
values, signatures), correctness of the maths, data leakage between train/val/test/heldout,
reproducibility (seeds), test quality (would they catch a wrong answer?), and anything that will break
on macOS / Apple Silicon. List concrete problems with file:line and a fix. Do not rewrite the code.
```
