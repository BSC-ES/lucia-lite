# YAC integration implementation plan

## Goal

Add explicit YAC trace support to Lucia Lite while preserving the existing OASIS behavior and the exact `lucia_lite_results/table.csv` path, column order, types, and formatting.

Planned invocation:

```bash
python lucia_lite_v2.py \
  --coupler yac \
  --data_path /home/bsc/bsc335617/lucia/yac_data/traces_20260720_184622_N8_v0.1.1 \
  average 0 0 4 \
  --generate_plots false
```

`--coupler` must accept `oasis` and `yac`, defaulting to `oasis` for backward compatibility.

## Repository and path assessment

- Requested code path: `/home/bsc/bsc335617/lucia/lucia-lite`.
- This path is a symlink to `/home/bsc/bsc335617/Repos/lucia-lite` (physical GPFS path: `/gpfs/home/bsc/bsc335617/Repos/lucia-lite`).
- Branch created from `master` at `e93bc86`: `dev/yac-integration`.
- The working tree was clean before this plan.
- The launcher is `/home/bsc/bsc335617/lucia/post_lucia.sh`.
- The launcher is **outside the Git repository** and is not currently trackable on this branch.
- The supplied YAC root contains one trace set:
  `/home/bsc/bsc335617/lucia/yac_data/traces_20260720_184622_N8_v0.1.1`.

The current runtime flow is:

1. `post_lucia.sh` builds arguments and invokes `lucia-lite/lucia_lite_v2.py`.
2. `lucia_lite_v2.py` parses arguments and creates `LuciaConfig` and `Simulation`.
3. `LuciaConfig` recognizes OASIS ASCII (`lucia.??.*`) or NetCDF (`timeline_*.nc`).
4. `Component` normalizes either OASIS input into the internal event columns.
5. `Simulation` computes metrics and writes `lucia_lite_results/table.csv`.

There is no automated test suite. A current OASIS baseline was executed successfully from the tracked `data_spoc_example/timeline_*.nc` files with:

```bash
python lucia_lite_v2.py --data_path <temporary-copy> average 0 0 5 --generate_plots false
```

Its table header is:

```text
component_name,nproc,nthreads,ncores,number_ts,exec_time,waiting_time,interpo_time,sending_time,sypd,chsy,cpl_cost
```

## Supplied YAC trace assessment

### Inventory

- Format/version: `yac_pak_version=v0.1.1`, `yac_version=v3.19.0`.
- Trace metadata: `mpi_size=8`, `trace_stride=1`.
- Eight tab-separated `.csv` files plus `trace_metadata.json`.
- `ocean`: ranks 0-3, four files/processes, five unique simulated timestamps, 16 GET and 12 PUT rows across ranks.
- `atmos`: ranks 4-7, four files/processes, nine unique simulated timestamps, 32 GET and 20 PUT rows across ranks.
- Every rank of a component has an identical event sequence in this sample.
- Required coupling rows have populated `rank`, `field`, `component`, `grid`, `type`, `datetime`, `tstart`, `tend`, and `duration`.
- `duration == tend - tstart` within floating-point precision.
- Per-rank `epoch_ref` values differ by at most about 1.43 microseconds and can be used to align rank clocks.
- The YAC `action` column contains numeric YAC status/action codes (`2` and `8`); it is not the Lucia operation. The Lucia operation is the YAC `type` column (`GET`/`PUT`).

### Mapping to Lucia's internal event model

| Lucia value | YAC source | Assessment |
|---|---|---|
| component name | `component` | Present |
| process ID | `rank` | Present |
| process count | unique traced ranks per component | Present because `trace_stride=1` |
| field ID | `field` string | Present; internal code must allow strings |
| event action | `type` (`GET`, `PUT`, future `MAP`) | GET/PUT present |
| event start/stop | `tstart`, `tend`, aligned with `epoch_ref` | Present |
| coupling-step ID | seconds from the earliest parsed `datetime` | Present |
| waiting time | mean GET duration over ranks per field/timestamp | Present under the existing Lucia definition |
| sending time | mean PUT duration over ranks per field/timestamp | Present under the existing Lucia definition |
| interpolation time | distinct MAP event duration | **Not present** |
| component thread count | metadata/trace column | **Not present** |
| destination/counterpart component | metadata/trace column | **Not present** |

### Table feasibility

The sample has enough data to produce the same `table.csv` schema and all rows under these explicit assumptions:

1. Treat GET duration as waiting and PUT duration as sending.
2. Report `interpo_time=0.000` because YAC exposes no distinct MAP events in this trace.
3. Assume `nthreads=1` unless supplied by a new per-component override.
4. Only accept complete traces (`trace_stride=1`) when deriving per-component process counts.

Without these assumptions, a semantically equivalent table cannot be generated: interpolation cannot be separated from GET/PUT, and actual core counts cannot be known for threaded components. The missing destination component does not affect `table.csv`, but it prevents reliable dependency reports/plots.

## Decisions required before implementation

Recommended defaults are listed first.

1. **Interpolation:** emit numeric zero and a clear warning such as `YAC trace has no MAP events; interpo_time is reported as 0`. Do not redistribute GET/PUT time without evidence from the trace producer. Alternative: extend the YAC trace format to expose MAP/interpolation events before implementing production support.
2. **Threads:** default each YAC component to one thread and add an optional repeatable override, for example `--component_nthreads ocean=2 atmos=4`. Validate positive integers and unknown/duplicate component names. Alternative: require the trace producer to add per-component thread metadata.
3. **Launcher tracking:** import a maintained launcher into this repository (recommended), then deploy or symlink `/home/bsc/bsc335617/lucia/post_lucia.sh` to the tracked copy. Alternative: keep the launcher external, but its required `--coupler yac` update cannot be tracked by this branch.

## Implementation steps

### 1. Establish regression tests before changing readers

Add a small standard-library `unittest` suite (or add `pytest` explicitly if preferred) that:

- Runs the existing OASIS NetCDF path against a temporary copy of `data_spoc_example`.
- Captures the current table header, component ordering, row count, and numeric baseline.
- Verifies omitting `--coupler` is equivalent to `--coupler oasis`.
- Uses temporary output directories so tests do not dirty tracked sample directories.

Commit this separately so OASIS compatibility is reviewable.

### 2. Add explicit coupler selection and validation

Update `lucia_lite_v2.py` and `config_class.py`:

- Add `--coupler {oasis,yac}` with default `oasis`.
- Preserve the existing OASIS ASCII/NetCDF detection unchanged behind `coupler=oasis`.
- For `coupler=yac`, require a direct trace-set directory containing `trace_metadata.json` and rank CSV files. If the user points to the supplied parent `yac_data`, fail with a message naming the single trace subdirectory rather than choosing silently.
- Validate `yac_pak_version`, `mpi_size`, `trace_stride`, required CSV columns, filename/content rank consistency, unique rank files, one component per file, and consistent per-file metadata.
- Reject `trace_stride != 1` until per-component process counts are available independently.
- Build a deterministic sorted component-to-files map and set the component count from it.
- Rename the overloaded internal `lucia_version` concept to an input format/reader identifier if this can be done without widening the diff; otherwise add a documented YAC reader key and leave legacy values 1/2 intact.

### 3. Implement one YAC normalization path

Update `component_class.py`:

- Add a YAC reader selected only by `--coupler yac`.
- Read the tab-separated files with comment lines ignored for the tabular body while parsing comment metadata separately.
- Read each trace set once if practical, then group rows by component; avoid rereading every file for every component.
- Keep only coupling operations `GET`, `PUT`, and `MAP`. Ignore lifecycle rows (`INIT`, `DEF_COMP`, `ENDDEF`, `FINALIZE`) for Lucia metrics.
- Preserve the numeric YAC `action` as `yac_action` if useful for diagnostics; map YAC `type` to Lucia `action`. Do not create duplicate `action` columns.
- Normalize columns as follows:

  ```text
  rank      -> process_id
  field     -> field_id
  type      -> action
  tstart    -> timer_strt
  tend      -> timer_stop
  datetime  -> tsid (simulated seconds from the trace-wide earliest coupling datetime)
  ```

- Align rank clocks before normalization using the per-file epoch offset, preferably with decimal subtraction to avoid loss of precision:

  ```text
  aligned_timer = (file_epoch_ref - trace_init_epoch_sec) + local_timer
  ```

  Confirm this interpretation against the trace producer/specification; add a focused test for cross-rank offsets.
- Parse datetimes strictly, reject missing/invalid coupling datetimes, and produce sorted numeric `ts_ids`.
- Set `nproc` from unique complete traced ranks and `nthreads` from the approved override/default policy.
- Keep string field names; audit and remove assumptions that `field_id` is an integer on the YAC path.
- Create the minimal `fields` frame required by existing computations. Mark destination component unavailable rather than guessing from field names or grid names.

### 4. Make shared computations robust to YAC ordering

Update `component_class.py`/`simulation_class.py` only where required:

- In `delete_init_end_ts`, sort and de-duplicate `ts_ids` after filtering. The supplied YAC event order is not monotonic in simulated datetime; the current unsorted `unique()` result can incorrectly reduce `simulation_length` from 28,800 to 25,200 seconds.
- Ensure components with zero usable coupling events or fewer than the required detailed timesteps fail with actionable messages.
- Ensure a missing event class produces numeric zero series, preserving the existing table writer.
- Keep the metric formulas and `write_results()` table construction unchanged unless a regression test proves a format defect.
- For YAC, skip dependency inference with an explicit warning. Matching field names is not a reliable substitute for the absent destination component.
- Treat plots and dependency reports as out of scope for the first YAC table integration unless they work from the normalized model without YAC-specific guesses.

### 5. Add YAC fixtures and end-to-end tests

Copy the supplied small trace set (about 12 KiB) into a tracked test fixture, or create an equivalent reduced fixture with corrected metadata. Do not make tests depend on the user's external `/home/.../yac_data` path.

Test:

- Successful parsing of both components and ranks.
- Exact output path and exact CSV header/order/three-decimal formatting.
- Rows `atmos`, `ocean`, and `Coupled`.
- `nproc=4` for each component and 8 coupled.
- `number_ts=9` for `atmos`, 5 for `ocean`, and 9 coupled with `ignore_init_ts=ignore_end_ts=0`.
- Correct simulated span of 28,800 seconds after timestamp sorting.
- GET/PUT aggregation against independently calculated expected values.
- Approved no-MAP policy and warning.
- Default and overridden thread counts.
- Rejection of missing metadata, malformed columns, duplicate/missing rank files, mismatched rank values, invalid datetimes, and `trace_stride != 1`.
- No OASIS table regression.

### 6. Integrate the launcher and documentation

After resolving launcher ownership:

- Track the maintained `post_lucia.sh` source or clearly separate a tracked generic launcher from site-local paths.
- Make the launcher accept/forward `--coupler`, rather than hard-coding YAC in Python.
- For YAC, skip the current OASIS-only `rsync .../log/001/*` collection and point `--data_path` at a trace-set directory.
- Preserve the existing OASIS defaults.
- Add concise README examples for both couplers, the direct trace-directory requirement, the no-MAP behavior, thread override, and `trace_stride=1` limitation.

Suggested launcher interface:

```bash
./post_lucia.sh --coupler yac \
  --data-path /home/bsc/bsc335617/lucia/yac_data/traces_20260720_184622_N8_v0.1.1
```

### 7. Validate and commit in reviewable steps

Suggested commit sequence after this plan:

1. `test: capture Lucia OASIS table baseline`
2. `feat: add YAC trace reader and coupler argument`
3. `test: cover YAC table generation and invalid traces`
4. `docs: document YAC launcher usage and limitations`

Run at minimum:

```bash
/home/bsc/bsc335617/.conda/envs/lucia/bin/python -m unittest discover -s tests -v
/home/bsc/bsc335617/.conda/envs/lucia/bin/python lucia_lite_v2.py \
  --coupler oasis --data_path <oasis-fixture-copy> average 0 0 5 --generate_plots false
/home/bsc/bsc335617/.conda/envs/lucia/bin/python lucia_lite_v2.py \
  --coupler yac \
  --data_path /home/bsc/bsc335617/lucia/yac_data/traces_20260720_184622_N8_v0.1.1 \
  average 0 0 4 --generate_plots false
```

Before every commit, verify `git status`, inspect the diff, and commit only related tracked files on `dev/yac-integration`.

## Acceptance criteria

- Existing commands without `--coupler` still produce the OASIS baseline table.
- `--coupler yac` validates and reads the supplied YAC trace set.
- YAC output is written to `DATA_PATH/lucia_lite_results/table.csv`.
- The YAC CSV has exactly the existing 12 columns, order, integer columns, and three-decimal float formatting.
- Component and coupled metrics are derived from normalized YAC events, not hard-coded fixture values.
- Unsupported or unavailable YAC information is warned/rejected explicitly; no counterpart, interpolation, thread count, or missing rank data is guessed silently.
- Tests pass in the existing `lucia` conda environment.
- All implementation and documentation changes are committed on `dev/yac-integration`; any site-local launcher deployment is recorded separately if it cannot be tracked.
