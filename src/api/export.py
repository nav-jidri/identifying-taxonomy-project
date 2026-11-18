"""Write every endpoint output (cache_only, no network) to shared_data/api_snapshot/ for the offline frontend."""

import argparse
import json
import logging
from pathlib import Path

from src.api import service

log = logging.getLogger(__name__)


def _write(path: Path, obj) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, indent=1, ensure_ascii=False) + "\n")


def export(out_dir: Path = Path("shared_data/api_snapshot")) -> dict:
    out_dir = Path(out_dir)
    _write(out_dir / "summary.json", service.summary())
    _write(out_dir / "datasets.json", service.list_datasets())
    _write(out_dir / "performance.json", service.performance())
    for ds in service.list_datasets():
        i, d = ds["id"], out_dir / "datasets" / ds["id"]
        _write(d / "overview.json", service.overview(i))
        _write(d / "species.json", species := service.species_list(i))
        _write(d / "unknowns.json", service.unknowns(i))
        _write(d / "biodiversity.json", service.biodiversity(i))
        _write(d / "report-summary.json", service.report_summary(i))
        _write(d / "status.json", service.status(i))
        for card in species:
            _write(d / "species" / (card["name"].replace(" ", "_") + ".json"),
                   service.species_detail(i, card["name"], mode="cache_only"))
    files = [f for f in out_dir.rglob("*.json")]
    return {"files": len(files), "bytes": sum(f.stat().st_size for f in files)}


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out", type=Path, default=Path("shared_data/api_snapshot"))
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    print(export(p.parse_args().out))


if __name__ == "__main__":
    main()
