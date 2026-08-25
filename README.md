# LUCIA alternative

Gitlab project: https://earth.bsc.es/gitlab/es/lucia-alternative

- **EC-Earth_integration**: Mandatory changes to OASIS src code. Changes to the old
  Lucia tool (CERFACS) so that it is compatible with the modifications done to 
  OASIS. lucia_lite_bsc.py is the script that runs the analysis in the POST job.
- **Final_lucia_lite_documentation.pdf**: Report with detailed information on how to 
  use the tool and interpret the results

Tool to get performance metrics from coupled experiments using OASIS

Requeriments:
- Tested with Python 3.6 - 3.8, Pandas 1.0.3 and Matplotlib 3.1.3 packages 
  (module load gcc/5.4.0 python/3.7.4 is enough in MN4)


**If using Autosubmit:**
1. Set the LUCIA variable to -3 in proj.conf.
2. The tool will be executed in the POST job.
3. You can find the results in the runtime/log/${leg} directory. Note that 
CLEAN job will compress the results into a tgz file and move it out of the
runtime folder.

It is possible to modify the parameters inside the POST.cmd / lucia_lite_bsc.py
files. Default ones will be used otherwise.

**If running without Autosubmit:**

1. Skip this if using EC-Earth 3.3.3.1 or later. Overwrite the Oasis src files (oasis3-mct/lib/psmile/src) with the files 
   found [here](https://earth.bsc.es/gitlab/es/lucia-alternative/-/tree/master/EC-Earth_integration/changes_to_oasis).
   
   1.1 If you pan to also use the old Lucia tool, overwrite the Lucia source files (oasis3-mct/util/lucia) with the files
   found [here](https://earth.bsc.es/gitlab/es/lucia-alternative/-/tree/master/EC-Earth_integration/changes_to_old_lucia)  
2. Once the simulation has finished, copy the lucia_lite.py script where the lucia.??.?????? log files 
   are located (normally, in the runtime directory)
3. Run the script. Arguments
   - Method: "average" or "minmax"
   - ignore_init_ts: number of the coupling steps that will be considered as 
     initialization. Thus, they are ignored.
   - ingore_end_ts: Same but for the finalization.
   - num_ts_print: number of timesteps that will be printed in detail

Example:
> python lucia_lite.py average 50 50 64

It is also possible to modify the components that will be taken into account. To do so, open the script and add or remove
them from the components_to_ignore variable. 

Results will be stored in **lucia_lite_results** and **lucia_lite_plots** subdirectories.

Find more information and some output examples in the [documentation](https://earth.bsc.es/gitlab/es/lucia-alternative/-/blob/master/Final_lucia_lite_documentation.pdf).

## YAC traces

Use `--coupler yac` with a YAC PAK trace set. Lucia accepts either a flat
trace directory containing `trace_metadata.json` and the rank CSV files, or a
YAC PAK dataset root containing those files in `raw/`. The `processed/` and
`converted/` directories are optional and are not required for the Lucia
metrics.

For example, with the YAC PAK v0.1.2 ICON example:

```bash
./post_lucia.sh \
  --coupler yac \
  --data-path /path/to/coupledR2B4_levante_atm-oce_128ranks
```

The output is written to
`/path/to/coupledR2B4_levante_atm-oce_128ranks/lucia_lite_results/table.csv`.
YAC PAK v0.1.1 and v0.1.2 are supported. In v0.1.2, `mpi_size` is the MPI
world size; some non-component ranks may not have a rank CSV, so component
process counts are derived from the observed component files with a warning.

YAC GET and PUT events map to Lucia waiting and sending times. MAP events are
used for interpolation when present. UPDATE, lifecycle, and REGION events are
ignored. The supplied YAC PAK examples have no distinct MAP events, so
`interpo_time` is reported as zero with a warning.

YAC traces do not expose component thread counts. Lucia defaults to one thread
per process; override known values when needed:

```bash
--component-nthreads ocean=2 atmos=4
```

Complete per-component traces with `trace_stride=1` are required to derive
process counts. Components may have different coupling frequencies; each
component's `number_ts` is reported separately and the coupled row uses the
union of their coupling timestamps. Counterpart/dependency inference is not
yet derived from `coupling_config.yaml`, so YAC dependency reports remain
empty.
