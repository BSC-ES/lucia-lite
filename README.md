# LUCIA alternative

Tool to get performance metrics from coupled ESMs using OASIS

Gitlab project: https://earth.bsc.es/gitlab/ces/hpc-for-es-team/lucia-alternative

Find more information and some output examples in the [documentation](https://earth.bsc.es/gitlab/es/lucia-alternative/-/blob/master/Final_lucia_lite_documentation.pdf)


Requeriments:
- Tested with Python 3.6 - 3.8
- Pandas 1.0.3
- Matplotlib 3.1.3

## Steps
1. Go to the directory where the lucia_logs are located (`runtime/log/${leg}/`).
2. Clone the repository
3. Switch to the `lucia_for_ece3` branch
4. Load the required Python environment
5. Run the script. You can call the script for extra help if needed:

```sh 
python lucia_lite_v2.py -h
usage: lucia_lite_v2.py [-h] [--data_path DATA_PATH]
                        [--components_to_ignore [COMPONENTS_TO_IGNORE ...]]
                        method ignore_init_ts ignore_end_ts num_ts_print

Lucia-lite: A tool developed at BSC to analyze the performance of coupled EC-Earth experiments

positional arguments:
  method                method used (average or minmax)
  ignore_init_ts        number of coupling steps to ignore at the beginning of the simulation
  ignore_end_ts         number of coupling steps to ignore at the end of the simulation
  num_ts_print          number of coupling steps to print individually (normally between 32 and 128

optional arguments:
  -h, --help            show this help message and exit
  --data_path DATA_PATH
                        full path to the directory where the data is stored
  --components_to_ignore [COMPONENTS_TO_IGNORE ...]
                        List of components to ignore for the analysis (e.g., "AMIPFORC" "RNFMAP"
                        "ctm5mp" "lpjg" "oceanx" "xios.x" "ATMIFS")
```

Example:

```sh
python lucia_lite_v2.py average 50 50 64
```

#### Customizing Components
You can modify the components to be considered:

```sh
python lucia_lite_v2.py average 10 10 10 --components_to_ignore xios.x RNFMAP
```
#### Specifying a Different Data Directory
You can specify a different directory where the data is stored:

```sh
python lucia_lite_v2.py --path_to_data /gpfs/scratch/bsc32/my/path average 10 10 10
```

Note that the results will always be stored in **lucia_lite_results** and **lucia_lite_plots** subdirectories created in the data path (the same location where the lucia_log files are located).


## If using Autosubmit:
1. Set the `LUCIA` variable to `-3` in `proj.conf`.
2. The tool will be executed in the `POST job`.
3. You can find the results in the `runtime/log/${leg}` directory. Note that 
`CLEAN` job will compress the results into a tgz file and move it out of the
runtime folder.

It is possible to modify the parameters inside the `POST.cmd`. Default ones will be used otherwise.
