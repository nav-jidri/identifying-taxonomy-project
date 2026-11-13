# src/contracts.py
"""Frozen data contracts and classifier protocol definitions.
"""

from pathlib import Path
from typing import Protocol, List

# Column definitions
REFERENCE_TAXONOMY_COLS: List[str] = ["accession", "species", "genus", "family", "order", "class"]
ASV_TABLE_COLS: List[str] = ["asv_id", "sample_id", "read_count"]
SAMPLES_COLS: List[str] = ["sample_id", "latitude", "longitude", "date", "depth_m", "dataset"]
PREDICTIONS_COLS: List[str] = ["asv_id", "method", "predicted_taxon", "rank", "confidence", "status", "cluster_id"]
PROBABILITIES_COLS: List[str] = ["asv_id", "taxon", "prob"]
DIVERSITY_COLS: List[str] = ["sample_id", "method", "mode", "richness", "shannon", "simpson"]

# Valid enum sets
VALID_METHODS = {"cnn", "mmseqs2", "blast"}
VALID_RANKS = {"species", "genus", "family", "unresolved"}
VALID_STATUSES = {"assigned", "low_confidence", "unresolved"}
VALID_MODES = {"hard", "soft"}


class Classifier(Protocol):
    """Callable classifier protocol.

    Implementations receive an ASV FASTA file, a directory with reference data, and an output directory.
    They must write a ``predictions.tsv`` file (and optionally ``probabilities.parquet``) and return the path to the predictions file.
    """

    def __call__(self, asv_fasta: Path, reference_dir: Path, out_dir: Path) -> Path:
        ...
