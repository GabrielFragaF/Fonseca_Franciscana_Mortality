# Fonseca et al. | Franciscana at-sea mortality map

Interactive map for the selected franciscana (*Pontoporia blainvillei*) mortality-position table used in the Fonseca et al. study.

## Contents and data handling

- `docs/index.html` is the interactive map; GitHub Pages can publish the `docs/` directory from the `main` branch.
- `docs/data/franciscana_h3_r3.geojson` through `franciscana_h3_r6.geojson` contain aggregated H3 cells for the map resolutions.
- `docs/data-manifest.json` records table and layer counts, metric definitions, totals, and SHA-256 hashes.
- `tools/build_franciscana_layers.py` rebuilds the aggregated map layers from the final Parquet table.

The source table has 115,220 possible-position rows for 4,302 individuals. The public map files contain aggregated cell-level values and filter categories; they do not include individual identifiers, raw coordinates, or source file paths.

The weighted possible-position layer sums to 4,302. Mortality-estimate layers use the table's 39%, 31%, and 24% carcass-flotation columns for the low, mean, and high estimates, respectively. These are the supplied table estimates; the map does not rerun the drift simulations or mortality calculations.

The source table contains both FMA assignments. The **Stranding FMA** filter selects individuals by `stranding_fma`; the **At-sea mortality FMA** filter selects possible mortality locations by `mortality_fma`. When both filters are enabled, both conditions apply. The table contains FMA labels, not boundary polygons. The map therefore draws indicative coastal divider lines at the two latitude transitions in those assignments (23.8°S and 27.6°S); these lines are a visual guide, not a substitute for an authoritative FMA boundary dataset.

## Rebuild the map data

Use Python with the packages listed in `requirements.txt`, then run:

```powershell
python tools/build_franciscana_layers.py --input C:\path\to\Franciscana_FMA.parquet
```

The builder expects the final selected table (4,302 unique `pb_id` values and 115,220 rows) and validates that allocation weights sum to 4,302. The input table is not included in this repository. The generated GeoJSON files and manifest are written under `docs/`.

## Hosting

In the GitHub repository settings, enable GitHub Pages with the `main` branch and `/docs` as the publishing source. Leaflet and the statistics library are bundled locally. Basemap tiles and Google Fonts are loaded from their external providers.

## Attribution and license

This map is adapted from the Fonseca et al. sea-turtle manuscript map. Cite the associated franciscana manuscript and data source when reusing the map or its aggregated data. Add the appropriate code and data license before public release, according to the authors' preferred terms.
