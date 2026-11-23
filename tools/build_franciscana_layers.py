"""Build privacy-preserving H3 layers from the final franciscana mortality table.

The output keeps each H3 cell as one polygon and stores aggregated stranding
attributes and mortality metrics in a `groups` array for the interactive filters.
Individual identifiers, raw coordinates, and source paths are not exported.
"""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
import math
from pathlib import Path

import h3
import pandas as pd
import pyarrow.parquet as parquet


SPECIES = "Pontoporia blainvillei"
RESOLUTIONS = range(3, 7)
FILTER_FIELDS = (
    "sex",
    "development_stage",
    "decomposition_code",
    "stranding_fma",
    "mortality_fma",
    "year",
    "month",
    "season",
    "Fishing",
    "Marine_Debris",
    "Agression",
    "Boat_collision",
    "Dredging",
)
METRIC_MAP = {
    "weight_csp": "allocation_weight",
    "mortality_est_csp_low": "estimated_death_contribution_float_high_39pct",
    "mortality_est_csp_mean": "estimated_death_contribution_float_mean_31pct",
    "mortality_est_csp_high": "estimated_death_contribution_float_low_24pct",
}
INPUT_COLUMNS = [
    "pb_id",
    "mortality_lat",
    "mortality_long",
    *FILTER_FIELDS,
    *METRIC_MAP.values(),
]


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def json_scalar(value):
    if pd.isna(value):
        return "Unknown"
    if hasattr(value, "item"):
        value = value.item()
    if isinstance(value, float) and value.is_integer():
        return int(value)
    return value


def cell_ring(cell: str) -> list[list[float]]:
    boundary = h3.cell_to_boundary(cell)
    ring = [[float(lon), float(lat)] for lat, lon in boundary]
    ring.append(ring[0].copy())
    return ring


def build_features(frame: pd.DataFrame, resolution: int) -> list[dict]:
    work = frame.copy()
    work["h3_index"] = [
        h3.latlng_to_cell(float(lat), float(lon), resolution)
        for lat, lon in zip(work["mortality_lat"], work["mortality_long"])
    ]
    metric_columns = list(METRIC_MAP)
    source_columns = list(METRIC_MAP.values())
    work = work.rename(columns={source: metric for metric, source in METRIC_MAP.items()})
    keys = ["h3_index", *FILTER_FIELDS]
    grouped = (
        work.groupby(keys, dropna=False, sort=True, as_index=False)[metric_columns]
        .sum()
        .sort_values("h3_index", kind="stable")
    )

    features = []
    for cell, rows in grouped.groupby("h3_index", sort=True):
        records = []
        for record in rows.to_dict(orient="records"):
            group = {"species": SPECIES}
            for key in FILTER_FIELDS:
                group[key] = json_scalar(record[key])
            for key in metric_columns:
                group[key] = float(record[key])
            records.append(group)
        features.append(
            {
                "type": "Feature",
                "id": cell,
                "properties": {"h3_index": cell, "groups": records},
                "geometry": {"type": "Polygon", "coordinates": [cell_ring(cell)]},
            }
        )
    return features


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, required=True, help="Final Franciscana_FMA.parquet")
    parser.add_argument("--output-dir", type=Path, default=Path(__file__).resolve().parents[1] / "docs" / "data")
    parser.add_argument("--manifest", type=Path, default=Path(__file__).resolve().parents[1] / "docs" / "data-manifest.json")
    args = parser.parse_args()

    source = args.input.resolve()
    args.output_dir.mkdir(parents=True, exist_ok=True)
    args.manifest.parent.mkdir(parents=True, exist_ok=True)
    schema = parquet.read_schema(source).names
    missing = sorted(set(INPUT_COLUMNS).difference(schema))
    if missing:
        raise ValueError(f"Input table is missing required columns: {missing}")

    frame = parquet.read_table(source, columns=INPUT_COLUMNS).to_pandas()
    if frame["pb_id"].nunique() != 4302 or len(frame) != 115220:
        raise ValueError(
            "Expected the selected final table with 4,302 individuals and 115,220 rows; "
            f"received {frame['pb_id'].nunique():,} individuals and {len(frame):,} rows."
        )
    if frame[["mortality_lat", "mortality_long"]].isna().any().any():
        raise ValueError("Input contains missing mortality coordinates.")
    if not math.isclose(float(frame["allocation_weight"].sum()), 4302.0, rel_tol=0, abs_tol=1e-8):
        raise ValueError("Allocation weights do not sum to 4,302.")

    manifest = {
        "title": "Fonseca et al. | Franciscana at-sea mortality",
        "species": [SPECIES],
        "source_file": "Franciscana_FMA.parquet",
        "source_sha256": sha256(source),
        "source_rows": len(frame),
        "individuals": int(frame["pb_id"].nunique()),
        "fma_assignments": {
            "stranding_fma": {
                "description": "FMA assigned to the individual's stranding location.",
                "rows_by_category": {str(k): int(v) for k, v in frame["stranding_fma"].value_counts().sort_index().items()},
                "individuals_by_category": {str(k): int(frame.loc[frame["stranding_fma"] == k, "pb_id"].nunique()) for k in sorted(frame["stranding_fma"].dropna().unique())},
            },
            "mortality_fma": {
                "description": "FMA assigned to each possible at-sea mortality location.",
                "rows_by_category": {str(k): int(v) for k, v in frame["mortality_fma"].value_counts().sort_index().items()},
                "individuals_with_positions_by_category": {str(k): int(frame.loc[frame["mortality_fma"] == k, "pb_id"].nunique()) for k in sorted(frame["mortality_fma"].dropna().unique())},
            },
        },
        "built_utc": datetime.now(timezone.utc).isoformat(),
        "metrics": {
            "weight_csp": {
                "source_column": "allocation_weight",
                "description": "Weighted possible mortality locations; sums to the number of retained strandings.",
                "sum": float(frame["allocation_weight"].sum()),
            },
            "mortality_est_csp_low": {
                "source_column": "estimated_death_contribution_float_high_39pct",
                "description": "Lower mortality estimate using the 39% flotation scenario.",
                "sum": float(frame["estimated_death_contribution_float_high_39pct"].sum()),
            },
            "mortality_est_csp_mean": {
                "source_column": "estimated_death_contribution_float_mean_31pct",
                "description": "Mean mortality estimate using the 31% flotation scenario.",
                "sum": float(frame["estimated_death_contribution_float_mean_31pct"].sum()),
            },
            "mortality_est_csp_high": {
                "source_column": "estimated_death_contribution_float_low_24pct",
                "description": "Upper mortality estimate using the 24% flotation scenario.",
                "sum": float(frame["estimated_death_contribution_float_low_24pct"].sum()),
            },
        },
        "layers": [],
    }

    for resolution in RESOLUTIONS:
        features = build_features(frame, resolution)
        output_path = args.output_dir / f"franciscana_h3_r{resolution}.geojson"
        output_path.write_text(
            json.dumps(
                {"type": "FeatureCollection", "features": features},
                ensure_ascii=False,
                separators=(",", ":"),
                allow_nan=False,
            ),
            encoding="utf-8",
        )
        entry = {
            "file": output_path.name,
            "h3_resolution": resolution,
            "cells": len(features),
            "groups": sum(len(feature["properties"]["groups"]) for feature in features),
            "size_bytes": output_path.stat().st_size,
            "sha256": sha256(output_path),
        }
        manifest["layers"].append(entry)
        print(
            f"{output_path.name}: {entry['cells']:,} cells, "
            f"{entry['groups']:,} filter groups, {entry['size_bytes']:,} bytes",
            flush=True,
        )

    args.manifest.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    print(f"Wrote manifest {args.manifest}", flush=True)


if __name__ == "__main__":
    main()
