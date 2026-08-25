# YAC integration implementation record

- Branch: `dev/yac-integration`
- Base: `e93bc86` (`master`)
- Tracked launcher: `post_lucia.sh`
- Site launcher: `/home/bsc/bsc335617/lucia/post_lucia.sh`
- Deployment: site launcher replaced by the relative symlink `lucia-lite/post_lucia.sh`
- Previous site launcher backup: `/home/bsc/bsc335617/lucia/post_lucia.sh.pre-yac`

## Validation

Executed with `/home/bsc/bsc335617/.conda/envs/lucia/bin/python`:

```bash
python -m unittest discover -s tests -v
```

All eight integration tests pass. Coverage includes:

- Existing OASIS default and explicit `--coupler oasis` table baselines.
- YAC parsing, timestamp normalization, and GET/PUT metric aggregation.
- Exact `table.csv` schema and component counts.
- Thread-count overrides.
- Invalid metadata, columns, ranks, datetimes, and trace stride.
- Tracked launcher execution.

The deployed site launcher was also run against a temporary copy of:

```text
/home/bsc/bsc335617/lucia/yac_data/traces_20260720_184622_N8_v0.1.1
```

It generated `lucia_lite_results/table.csv` with `atmos`, `ocean`, and `Coupled` rows.

## Confirmed limitations

- YAC traces have no MAP events: interpolation is reported as zero with a warning.
- YAC traces have no thread metadata: one thread is assumed unless overridden.
- YAC traces have no counterpart component: dependency inference is skipped.
- Process counts require complete traces with `trace_stride=1`.

## Real YAC PAK v0.1.2 validation

The reader now accepts YAC PAK v0.1.2 datasets passed either as a flat raw
trace directory or as a dataset root containing `raw/`. It also supports
components with different coupling frequencies when preparing the optional
detailed timestep data.

Validated against:

```text
/home/bsc/bsc335617/lucia/yac_data/YAC-PAK-example-traces/coupledR2B4_levante_atm-oce_128ranks
```

The dataset declares `mpi_size=128` but contains 126 rank CSVs: 121 `atmo`
ranks and 5 `ocean` ranks. Lucia warns about the world-size/file-count
difference and derives component process counts from the observed files. The
trace has 768 atmosphere timestamps and 96 ocean timestamps over almost four
simulated days.

Generated successfully:

```text
coupledR2B4_levante_atm-oce_128ranks/lucia_lite_results/table.csv
```

The processed/enriched files and `coupling_config.yaml` remain useful for
external trace analysis. The current Lucia table reader intentionally uses the
raw per-rank files, keeps GET/PUT as waiting/sending, reports no interpolation
when no MAP events are traced, assumes one thread unless overridden, and does
not yet infer dependency reports from the YAML or `pair_id` metadata.

The second YAC PAK v0.1.2 example was also analyzed successfully:

```text
/home/bsc/bsc335617/lucia/yac_data/YAC-PAK-example-traces/sap0006_dolpung_R2B8-R2B9_532ranks
```

This trace contains all 532 rank files: 48 `atm` ranks and 484 `oce` ranks.
It has 1,152 atmosphere timestamps and 288 ocean timestamps over one
simulated day. Its output is at
`sap0006_dolpung_R2B8-R2B9_532ranks/lucia_lite_results/table.csv`.
The processed report confirms Lucia's GET/PUT averages after division by the
number of ranks.
