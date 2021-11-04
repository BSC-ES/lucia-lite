import xarray as xr
import pandas as pd
import numpy as np
import glob
import os
import time
import sys
import math
import argparse


def main():
    # Set path to data and folders to save the results of Lucia
    print(os.getcwd())
    data_path = '/home/sergi/PycharmProjects/lucia-alternative/data_spoc_example'
    csv_path = './lucia_lite_results/'
    plots_path = './lucia_lite_plots/'

    parser = argparse.ArgumentParser(description="Balance tool for BSC")

    parser.add_argument('method', type=str, help='method used (average or minmax)')
    parser.add_argument('ignore_init_ts', type=int, help='number of coupling steps to ignore at the beginning of the '
                                                         'simulation')
    parser.add_argument('ignore_end_ts', type=int, help='number of coupling steps to ignore at the end of the '
                                                        'simulation')
    parser.add_argument('num_ts_print', type=int, help='number of coupling steps to print individually (it is '
                                                       'recommended to use values between 32 and 128')
    args = parser.parse_args()

    if not data_path[-1] == '/':
        data_path += '/'

    # Check data_path is correct
    lucia_logs = data_path + 'lucia.01.000000'
    if not os.path.isfile(lucia_logs):
        print("No input data provided. Current data_path: " + data_path)
        return 0

    # Specify if what method you want to use (string): "average" (default) or "minmax"
    print("Method used: %s" % args.method)

    # Specify the number of coupling steps that will be considered as init and end, therefore, ignored for the study
    # Natural number
    print("Removing first %i and last %i coupling steps of the execution" % (args.ignore_init_ts, args.ignore_end_ts))

    # Number of coupling steps to print for NEMO and IFS (hint: use between 32 and 128)
    # Natural number
    print("%d timesteps will be analysed" % args.num_ts_print)

    # Components that will not be taken into account for the analysis ( should look like: ["AMIPFORC", "RNFMAP"] )
    # Maping of the binary names in EC-Earth (runoffi mapper -> RNFMAP, AMIP forcing -> AMIPFORC,
    # XIOS -> xios.x, NEMO -> oceanx, IFS -> ATMIFS, LPJG -> lpjg, TM5 -> ctm5mp)
    components_to_ignore = []
    print("Ignoring components: ", components_to_ignore)

    # Create directories where outputs will be stored. Skip if already exist.
    os.makedirs(csv_path, exist_ok=True)
    os.makedirs(plots_path, exist_ok=True)

    # Get the number of components used
    number_of_components = len(glob.glob(data_path + "lucia.??.000000"))

    # Variables declaration
    cpl_model_names = []
    field_frames = {}
    n_proc = {}
    n_files_read_cpl = {}
    final_field_results = {}
    all_component_dependencies = {}
    total_dependencies = {}
    number_cpl_ts = {}
    number_ts_executed = {}
    data = {}
    fields = {}
    component_ids = {}
    ts_ids = {}
    timesteps = {}
    jitter = {}



path_to_data = 'data_spoc_example/'
d_ocean = xr.open_dataset(path_to_data + 'timeline_ocean_component.nc', decode_times=False)
d_atmos = xr.open_dataset(path_to_data + 'timeline_atmos_component.nc', decode_times=False)

df_ocean = d_ocean.to_dataframe()
df_atmos = d_atmos.to_dataframe()

proc_n = 0
event_n = 0
print(df_atmos['tsid'][:, proc_n])

cpl_model_names = ['ocean', 'atmos']
data = dict()
data['ocean'] = df_ocean
data['atmos'] = df_atmos

res = np.append(df_ocean.tsid.unique(), df_atmos.tsid.unique())
all_possible_ts = np.unique(res)

final_field_results = dict()

# Start main computation
for component in cpl_model_names:
    data_c = data[component]
    field_data_means = []
    acc_time_waiting = pd.Series(0, index=all_possible_ts)
    acc_time_sending = pd.Series(0, index=all_possible_ts)
    acc_time_interpo = pd.Series(0, index=all_possible_ts)

    # Iterate for every field_id
    for field in data_c.field.unique():
        # Get data from a single field and store it on data_field.
        data_field = data_c[data_c.field == field]

        # Masks to filter MPI, interpolation, before and after operations
        is_sending = data_field.kind == 1  # MPI_put (send)
        is_waiting = data_field.kind == 2  # MPI_get (receive)
        is_interpo = data_field.kind == 3  # interpo (map)

        # Compute time spent, update totals and save to list field_data
        # MEAN
        avg_time_interpo = data_field[is_interpo].groupby(["tsid"])["timer_stop"].mean() - \
                           data_field[is_interpo].groupby(["tsid"])["timer_strt"].mean()
        avg_time_sending = data_field[is_sending].groupby(["tsid"])["timer_stop"].mean() - \
                           data_field[is_sending].groupby(["tsid"])["timer_strt"].mean()
        avg_time_waiting = data_field[is_waiting].groupby(["tsid"])["timer_stop"].mean() - \
                           data_field[is_waiting].groupby(["tsid"])["timer_strt"].mean()

        # Fix the index so it corresponds to the list of timesteps executed by the component
        avg_time_interpo = avg_time_interpo.reindex(index=all_possible_ts, copy=True, fill_value=0)
        avg_time_sending = avg_time_sending.reindex(index=all_possible_ts, copy=True, fill_value=0)
        avg_time_waiting = avg_time_waiting.reindex(index=all_possible_ts, copy=True, fill_value=0)

        # Save the time accumulated per filed
        if not avg_time_interpo.empty:
            acc_time_interpo += avg_time_interpo
        if not avg_time_sending.empty:
            acc_time_sending += avg_time_sending
        if not avg_time_waiting.empty:
            acc_time_waiting += avg_time_waiting

        # Save results on field_data
        field_total_cpl_time = (avg_time_interpo.sum() + avg_time_waiting.sum() + avg_time_sending.sum())
        field_data_means.append(
            (field, avg_time_waiting.sum(), avg_time_interpo.sum(), avg_time_sending.sum(), field_total_cpl_time))

    # Save results to a DataFrame
    final_field_results[component] = pd.DataFrame(field_data_means,
                                                  columns=["Field_id", "Waiting", "Interpolation",
                                                           "Sending", "Total"])
final_field_results['ocean'].to_csv('ocean.out', index=False)
final_field_results['atmos'].to_csv('atmos.out', index=False)
kind_id_mapping = 'undefined send receive map file_output file_input restart_writing partial_restart_writing partition_def end_def terminate'

# Run
start = time.time()
main()
end = time.time()
print("Total time spent in LUCIA (s) : ", end - start)
