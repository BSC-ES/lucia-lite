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

All seven integration tests pass. Coverage includes:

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
