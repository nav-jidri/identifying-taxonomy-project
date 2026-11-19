# API contract

Implemented as plain functions in `src/api/service.py` (one per endpoint) and exported by `src/api/export.py` to
`shared_data/api_snapshot/`. Species names in paths use underscores. "Our model" = `cnn_verified`, "CNN only" = `cnn`,
probabilistic = CNN soft diversity.

## Paths

```
GET  /api/summary                          -> Summary
GET  /api/datasets                         -> Dataset[]
POST /api/datasets                         -> UploadResponse
GET  /api/datasets/:id/status              -> JobStatus
GET  /api/datasets/:id/overview            -> Overview
GET  /api/datasets/:id/species             -> SpeciesCard[]
GET  /api/species/:name?dataset=:id        -> SpeciesDetail
GET  /api/datasets/:id/unknowns            -> Unknowns
GET  /api/datasets/:id/biodiversity        -> Biodiversity
GET  /api/performance                      -> Performance
GET  /api/datasets/:id/report-summary      -> ReportSummary
GET  /api/datasets/:id/report.pdf, report.csv -> files
```

Snapshot layout (offline frontend): `summary.json`, `datasets.json`, `performance.json`,
`datasets/<id>/{overview,species,unknowns,biodiversity,report-summary,status}.json`,
`datasets/<id>/species/<Name_with_underscores>.json` (= SpeciesDetail for that dataset).

**All proportions are 0-1** (confidence, identity, accuracy, unknown_named_as_known, completeness), never percentages.

## Types

```
Method = "Our model" | "CNN only" | "MMseqs2" | "BLAST"
Dataset { id, name, location, description, is_simulated: bool, citation: str|null, n_samples, n_asvs }
Summary { reference_species: int, methods: Method[] }
UploadResponse { id }
JobStatus { state: "queued"|"running"|"done"|"error", step: str|null, progress: 0-1, message: str|null }
SamplePoint { sample_id, site: str|null, lat: num|null, lon: num|null, date: str|null, reads: int }
Overview { dataset: Dataset, counts: { species, genus_or_family, unknown_groups, samples },
  samples: SamplePoint[], top_species: [{ name, common_name: str|null, reads }],
  top_dna: [{ taxon, rank, common_name: str|null, reads }],   // 5 most abundant taxa at ANY rank
  agreement: { compared_with, shared_species_calls, agree } | null }
SpeciesCard { name, common_name: str|null, family: str|null, image_url: str|null, n_samples, reads,
  confidence: 0-1, verified: bool }
SpeciesInfo { name, accepted_name: str|null, also_known_as: str|null, rank: "species"|"genus"|"family",
  common_name: str|null, common_names: str[], class, order, family: str|null,
  habitat: { marine, brackish, freshwater: bool|null }, description: str|null,
  description_source: str|null, image_url: str|null, image_credit_url: str|null,
  top_countries: [{ country, code, records }], occurrence_count: int|null, iucn: str|null,
  iucn_code: str|null, monotypic_of: str|null,
  links: { gbif, worms, wikipedia, fishbase: str|null }, data_source: "live"|"cache"|"unavailable",
  cached_at: str|null }
SpeciesDetail { info: SpeciesInfo, in_dataset: { total_reads, confidence, verified: bool,
  samples: [{ sample_id, lat|null, lon|null, reads }],
  other_methods: [{ method: Method, call: str|null, rank, identity: 0-1|null, agrees: bool }] } }
UnknownGroup { group_id, label, rank: "genus"|"family"|"unresolved", taxon: str|null, family: str|null,
  info: SpeciesInfo|null, confidence, best_identity: 0-1|null, possibly_novel: bool, n_asvs, reads,
  samples: str[] }
Unknowns { groups: UnknownGroup[], points: [{ x, y, group_id }] }
DiversityValues { richness, shannon, simpson }
Biodiversity { has_truth: bool, samples: [{ sample_id, lat|null, lon|null,
  values: { our_model, probabilistic, mmseqs2, blast: DiversityValues }, truth: DiversityValues|null }] }
Performance { comparison: [{ method, species, genus, family, unknown_named_as_known }],
  completeness_note: str,   // "Completeness experiment run with the CNN; our model's verification step was not part of it."
  completeness: [{ completeness, method, species, genus }],
  diversity_error: [{ completeness, estimate, shannon_error }], limitations: str[] }
ReportSummary { dataset, counts, top_species: [{ name, common_name, n_samples, reads }],
  unknown_groups: [{ label, n_asvs, reads }],
  diversity: [{ sample_id, our_model: DiversityValues, probabilistic: DiversityValues }] }
```

## How each field is computed

- **Species list / overview**: species calls of `cnn_verified` with status `assigned`; reads are summed from `asv_table.tsv`;
  `confidence` is the read-weighted mean call confidence. `verified` is true for every card (cnn_verified keeps only
  species calls that passed alignment verification).
- **Unknown groups**: `cnn_verified` ASVs with status `low_confidence` or `unresolved`, grouped by the CNN novelty
  `cluster_id` (noise/none: by genus or family call, else one "unidentified" group). `best_identity` is the best BLAST
  identity (0-1) among the group's ASVs; `possibly_novel` = `best_identity` < `verify_identity` (from
  `shared_data/models/v2/config.json`). Label: genus groups "Likely a <family common name> (genus X)",
  family groups "Likely from the <family common name> family (Y)", falling back to "Likely genus X" /
  "Likely family Y" / "Unidentified fish DNA" (a species' common name is never used for a genus).
- **other_methods**: calls of the species' highest-read ASV; `identity` = baseline identity as a fraction (null for CNN only).
- **Performance**: `comparison` from the simulated community (`mock_run/metrics.tsv`, subset `all`);
  `unknown_named_as_known` = share of species missing from the reference that a method names at species level.
  `completeness` = share of reference species kept (1 - removed fraction), mean of the repetitions; the experiment covers
  CNN only, MMseqs2 and BLAST (not the verified model). `diversity_error` = mean absolute Shannon error.
- **SpeciesInfo**: `species_detail` uses live-first lookups (cache fallback); all other endpoints read the cache only.
  `also_known_as` = the queried name when GBIF's accepted name differs (`accepted_name`).
  `monotypic_of` = the species whose Wikipedia page a genus/family name redirects to.
- **Datasets**: `florida_real`, `mock_sim`, plus any `data/runs/uploads/<id>/dataset.json`
  (`{id, name, location, description, is_simulated, citation, run_dir, input_dir}`; optional `status.json`).

## Server (`src/api/server.py`, run with `scripts/run_backend.sh`)

Routes as in the paths above under `/api`, plus `GET /api/health` -> `{status, species_info_mode}`. Species names accept
underscores or URL-encoded spaces. Unknown dataset/species -> 404 with a message; dataset not finished -> 409.
`POST /api/datasets` (multipart: `fasta` required; `counts` = asv_table.tsv format `asv_id, sample_id, read_count`;
`samples` = samples.tsv format, only `sample_id` required) validates (letters A/C/G/T/N, 100-300 bp, unique ids,
<= 2,000 sequences; 400 with a message), returns `{id}` and processes in a background thread, reporting steps through
`status`. Without counts: one sample `uploaded`, 1 read per sequence; without samples: no coordinates. Species info for the
new taxa is prefilled afterwards in a separate thread. `report.csv`: `scientific_name, common_name, rank, samples, reads,
confidence, verified` (species, genus and family calls of our model); `report.pdf`: generated offline (reportlab).
