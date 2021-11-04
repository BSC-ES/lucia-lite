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
    data_path = 'C:\\Users\PC\PycharmProjects\lucia-alternative\data_spoc_example'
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
    lucia_logs = data_path + 'timeline_*.nc'
    if len(lucia_logs) < 2:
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
    number_of_components = len(lucia_logs)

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

    # Get information from all components by reading only the master file
    component_names = ['ocean', 'atmos']
    total_n_proc_cpl_components = 0
    for component_name in component_names:
        d = xr.open_dataset(data_path + 'timeline_' + component_name + '_component.nc', decode_times=False)
        component_id = d.component_id
        df = d.to_dataframe()
        number_ts = len(df.tsid.unique())
        ts = df.tsid.unique()

        # Skyp components that do not communicate with OASIS
        if component_name in components_to_ignore:
            continue
        if number_ts == 0:
            print("Component %s does not communicate with OASIS but it is taken into account for the CHPSY. "
                  "If added to components_to_ignore parameter, it wont be used." % component_name)
            continue
        # Store the number of coupling steps, model name, component_id and coupling steps ids only if the component
        # communicates with OASIS
        component_ids[component_name] = component_id
        cpl_model_names.append(component_name)
        number_ts_executed[component_name] = number_ts
        ts_ids[component_name] = ts
        data[component_name] = df
        np = d.dims['ny']
        n_files_read_cpl[component_name] = np
        n_proc[component_name] = np
        total_n_proc_cpl_components += np



    # The component that communicates more frequently with OASIS is used as a base component to check that the
    # parameters to ignore coupling steps (ignore_init_ts and ignore_end_ts) are feasible and to set the first and last
    # coupling steps ids of the coupled execution
    most_frequent_coupled_component = max(number_ts_executed, key=number_ts_executed.get)
    if number_ts_executed[most_frequent_coupled_component] <= (args.ignore_init_ts + args.ignore_end_ts):
        sys.exit("\nERROR: more coupling steps to ignore than simulated! Check ignore_init_ts and ignore_end_ts values.")
    first_ts_id = ts_ids[most_frequent_coupled_component][args.ignore_init_ts]
    last_ts_id = ts_ids[most_frequent_coupled_component][-(args.ignore_end_ts + 1)]
    print("The max number of coupling steps executed is %d by component %s."
          % (number_ts_executed[most_frequent_coupled_component], most_frequent_coupled_component))
    print("Only coupling steps between %d and %d (%s , %s) are taken into account for the study. "
          % (first_ts_id, last_ts_id, pd.to_timedelta(first_ts_id, unit='s'), pd.to_timedelta(last_ts_id, unit='s')))
    if (args.ignore_init_ts + args.num_ts_print) >= number_ts_executed[most_frequent_coupled_component]:
        sys.exit("\nERROR: More coupling steps to analyze than the ones executed. Try reducing 'num_ts_print'.")

    # Get number of coupling steps executed by the Master process and the coupling steps that will be studied in detail
    # and shown as a plot.
    all_possible_ts = []
    for component in cpl_model_names:
        valid_ts = ts_ids[component][(ts_ids[component] >= first_ts_id) & (ts_ids[component] <= last_ts_id)]
        number_cpl_ts[component] = len(valid_ts)
        all_possible_ts = list(set(all_possible_ts) | set(valid_ts))
    all_possible_ts.sort()
    ts_ids_to_study = all_possible_ts[:args.num_ts_print]

    # Store fields information
    for component in cpl_model_names:
        # DataFrame to store the Fields. Rename cols
        fields_sn = data[component][data[component].kind == 1].field
        fields_sn_counterpart = data[component][data[component].kind == 1].component
        df_sn = pd.DataFrame(data=[['SN', fields_sn, fields_sn_counterpart]],
                             columns=['Operation', 'Field_id', 'Destination'])
        fields_rv = data[component][data[component].kind == 2].field
        fields_rv_counterpart = data[component][data[component].kind == 2].component
        df_rv = pd.DataFrame(data=[['SN', fields_rv, fields_rv_counterpart]],
                             columns=['Operation', 'Field_id', 'Destination'])
        df = pd.concat([df_sn, df_rv])

        df.insert(0, "Origin", component, True)

        # Store the component data to main structures
        field_frames[component] = df

        # Get the coupled execution time (total execution time) and the simulated time (time simulated by the experiment)
        # Care! This is after delete_init_end_ts and may not correspond to the total execution time of the experiment if
        # ignore_init_ts and/or ignore_end_ts are != 0
        min_time = data[cpl_model_names[0]].timer_strt.min()
        max_time = data[cpl_model_names[0]].timer_stop.max()
        min_ts = data[cpl_model_names[0]].tsid.min()
        max_ts = data[cpl_model_names[0]].tsid.max()
        for component in cpl_model_names:
            min_time = min(min_time, data[component].timer_strt.min())
            max_time = max(max_time, data[component].timer_stop.max())
            min_ts = min(min_ts, data[component].tsid.min())
            max_ts = max(max_ts, data[component].tsid.max())
        cpl_execution_time = max_time - min_time
        simulated_time = max_ts - min_ts

    # Find the field interchanges between components. Stored in field_frames
    # No need. Counterpart component already in data

    if args.method == "average":
        main_average_computation(cpl_model_names, data, final_field_results, all_possible_ts, ts_ids_to_study, timesteps)
    elif args.method == "minmax":
        main_minmax_computation(cpl_model_names, data, final_field_results, jitter, all_possible_ts, ts_ids_to_study,
                                timesteps)

    # Find dependencies between components TODO
    #get_component_dependencies(cpl_model_names, field_frames, final_field_results, all_component_dependencies,
    #                           total_dependencies)

    # Write to CSV
    sypd, chpsy = write_results(cpl_model_names, field_frames, args.method, final_field_results, jitter,
                                all_component_dependencies, cpl_execution_time, n_proc, total_n_proc_cpl_components,
                                simulated_time, number_cpl_ts, csv_path)

def main_average_computation(cpl_model_names, data, final_field_results, all_possible_ts, ts_ids_to_study, timesteps):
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
def main_minmax_computation():
    pass


def write_results(cpl_model_names, field_frames, method, final_field_results, jitter, all_component_dependencies,
                  cpl_execution_time, n_proc, total_n_proc_cpl_components, simulated_time, number_cpl_ts, csv_path):
    total_waiting = {}
    total_interpo = {}
    total_sending = {}
    total_waiting_cost = {}
    total_interpo_cost = {}
    total_sending_cost = {}
    component_exe_time = {}
    component_exe_cost = {}
    component_cost = {}
    total_time_in_cpl = {}
    percentual_component_exe_time = {}
    percentual_time_in_cpl = {}
    percentual_cpl_cost = {}
    sypd = {}
    chpsy = {}

    out_summary = open(csv_path + "summary.txt", "w")
    out_fields = open(csv_path + "oasis_fields.txt", "w")
    total_n_proc = sum(n_proc.values())
    cpl_execution_cost = cpl_execution_time / 3600 * total_n_proc

    max_cpl_event_cost = 0
    for component in cpl_model_names:
        file_out = csv_path + component + ".txt"

        # Write fields used by each component
        out_fields.write("%s fields:\n\n" % component)
        field_frames[component].to_csv(out_fields, float_format='%g', mode="a", index=False)
        out_fields.write("\n--------------------------------\n\n\n")

        # Write the coupling time of each field
        out_file = open(file_out, "w")
        out_file.write("Results for " + component + ":\n\n\n")
        out_file.write("Time in interpolation or MPI per field:\n\n")
        final_field_results[component].to_csv(out_file, float_format='%.3f', mode='a')

        total_waiting[component] = final_field_results[component].Waiting.sum()
        total_interpo[component] = final_field_results[component].Interpolation.sum()
        total_sending[component] = final_field_results[component].Sending.sum()
        total_waiting_cost[component] = total_waiting[component] / 3600 * n_proc[component]
        total_interpo_cost[component] = total_interpo[component] / 3600 * n_proc[component]
        total_sending_cost[component] = total_sending[component] / 3600 * n_proc[component]

        total_time_in_cpl[component] = total_interpo[component] + total_sending[component] + total_waiting[component]
        percentual_time_in_cpl[component] = (total_time_in_cpl[component] / cpl_execution_time) * 100

        percentual_cpl_cost[component] = (total_time_in_cpl[component] / 3600) * n_proc[component] / cpl_execution_cost * 100

        out_file.write("\nsum:%.3g,%.3g,%.3g,%.3g" %
                       (total_waiting[component], total_interpo[component], total_sending[component],
                        total_time_in_cpl[component]))

        component_exe_time[component] = cpl_execution_time - total_time_in_cpl[component]
        percentual_component_exe_time[component] = (component_exe_time[component] / cpl_execution_time) * 100

        # Cost
        component_exe_cost[component] = (component_exe_time[component] / 3600) * n_proc[component]
        component_cost[component] = (cpl_execution_time / 3600) * n_proc[component]

        # Write the component dependencies
        # out_file.write("\n\n\nDependencies:\n\n")
        # other_components = [x for x in cpl_model_names if not x in component]
        # for to_component in other_components:
        #     waiting = all_component_dependencies[component].loc[to_component, 'Waiting']
        #     interpo = all_component_dependencies[component].loc[to_component, 'Interpolation']
        #     sending = all_component_dependencies[component].loc[to_component, "Sending"]
        #     total_coupling_time_to_component = waiting + interpo + sending
        #     out_file.write("Component %s has an overhead of %.3f seconds \n"
        #                    "(%.2f%% of the total execution time) due to coupling with %s\n\n"
        #                    % (component, total_coupling_time_to_component,
        #                       (total_coupling_time_to_component / cpl_execution_time) * 100, to_component))
        #     all_component_dependencies[component].loc[[to_component]].to_csv(out_file, float_format='%.3f', mode='a')
        #
        # out_file.close()

        # CMIP6 metrics
        sypd[component] = (simulated_time / 365) / component_exe_time[component]
        chpsy[component] = n_proc[component] * (24 / sypd[component])

        # Find the coupling cost
        out_summary.write(component)
        out_summary.write("\nNumber of processes: %d" % n_proc[component])
        out_summary.write("\nNumber of coupling steps: %d" % number_cpl_ts[component])
        out_summary.write("\nCoupled component execution cost (coupled time (h) * num_proc): %.3f"
                          % component_cost[component])
        out_summary.write("\nComponent useful execution time: %.3f (%.2f%%)"
                          % (component_exe_time[component], percentual_component_exe_time[component]))
        out_summary.write("\nComponent total coupling time: %.3f (%.2f%%)"
                          % (total_time_in_cpl[component], percentual_time_in_cpl[component]))
        out_summary.write("\n    ( cpl event:   Time(s) | Cost in core-hours (time(h) * num_proc)  )")
        out_summary.write("\n    - Waiting:       %.3f  |  %.3f " % (total_waiting[component],
                                                                     total_waiting_cost[component]))
        out_summary.write("\n    - Interpolation: %.3f  |  %.3f " % (total_interpo[component],
                                                                     total_interpo_cost[component]))
        out_summary.write("\n    - Sending:       %.3f  |  %.3f " % (total_sending[component],
                                                                     total_sending_cost[component]))

        out_summary.write("\n\n%s partial coupling cost: %.3f%%" % (component, percentual_cpl_cost[component]))
        out_summary.write("\n%s SYPD: %.3f" % (component, sypd[component]))
        out_summary.write("\n%s CHPSY: %.3f" % (component, chpsy[component]))
        if method == "minmax":
            out_summary.write("\nMin/Max metrics:")
            out_summary.write("\n%s Cn: %.3f" % (component, component_exe_time[component] + total_interpo[component]))
            out_summary.write("\n%s En: %.3f" % (component, total_waiting[component] + total_sending[component]))
            out_summary.write("\n%s Jitter: %.3f" % (component, jitter[component]))
        out_summary.write("\n\n-----------------------------------\n\n")

    out_summary.write("\nHint: try to minimize the coupling event with higher cost among all components if possible\n")
    out_summary.write("\nTotal coupled execution time: %.3f" % cpl_execution_time)
    cpl_cost = 1 - sum(component_exe_cost.values()) / ((cpl_execution_time / 3600) * total_n_proc_cpl_components)
    out_summary.write("\nTotal coupling cost: %.2f%%" % (cpl_cost * 100))
    cpl_sypd = (simulated_time / 365) / cpl_execution_time
    out_summary.write("\nCoupled SYPD: %.2f" % cpl_sypd)
    cpl_chpsy = total_n_proc * (24 / cpl_sypd)
    out_summary.write("\nCoupled CHPSY: %.2f" % cpl_chpsy)
    out_summary.close()

    # Table of results
    l_frames = []
    for component in cpl_model_names:
        frame = {'nproc': n_proc[component], 'number_ts': number_cpl_ts[component],
                 'exec_time': component_exe_time[component],
                 'waiting_time': total_waiting[component], 'interpo_time': total_interpo[component],
                 'SYPD': sypd[component], 'CHPSY': chpsy[component], 'cpl_cost': percentual_cpl_cost[component]}
        tmp_df = pd.DataFrame(frame, index=[component])
        l_frames.append(tmp_df)

    # Add coupled data
    frame = {'nproc': total_n_proc, 'number_ts': max(number_cpl_ts.values()), 'exec_time': cpl_execution_time,
             'waiting_time': sum(total_waiting.values()), 'interpo_time': sum(total_interpo.values()),
             'SYPD': cpl_sypd, 'CHPSY': cpl_chpsy, 'cpl_cost': (cpl_cost * 100)}

    l_frames.append(pd.DataFrame(frame, index=["Coupled"]))
    table_df = pd.concat(l_frames, axis=0, ignore_index=False)
    table_df[['nproc', 'number_ts']] = table_df[['nproc', 'number_ts']].astype(int)
    table_out = open(csv_path + 'table.csv', mode='w')
    table_df.to_csv(table_out, float_format='%.3f')
    table_out.close()

    print("\nCoupled SYPD: %.3f" % cpl_sypd)
    print("Coupled CHPSY: %.3f" % cpl_chpsy)
    print("Coupling cost: %.3f%%" % (cpl_cost * 100))

    sypd["Coupled"] = cpl_sypd
    return sypd, chpsy


# Run
start = time.time()
kind_id_mapping = 'undefined send receive map file_output file_input restart_writing partial_restart_writing partition_def end_def terminate'
main()
end = time.time()
print("Total time spent in LUCIA (s) : ", end - start)
