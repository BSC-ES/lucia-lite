import pandas as pd
import matplotlib.pyplot as plt
import glob
import os
import time
import math
import sys


def main():

    # Paths to get the data (lucia.??.?????? files) and to store the results (csv and plots) IFS_NEMOp_TM5c_lpjg_test
    exp_cfg = "IFS_NEMO_TM5/"
    # Optional passing cfg as argument to the script
    if len(sys.argv) == 2:
        exp_cfg = sys.argv[1]

    if exp_cfg[-1] != "/":
        exp_cfg = exp_cfg + "/"

    data_path = "./" + exp_cfg
    path_csv = './csv_results_lite/' + exp_cfg
    path_plots = './plots_lite/' + exp_cfg

    if not os.path.exists(data_path):
        print("No input data provided. Check data path and exp_cfg variable. Current data_path: " + data_path)
        return 0

    print(exp_cfg)
    # Specify the number of timesteps that will be considered as init and end, therefore, ignored for the study
    ignore_init_ts = 0
    ignore_end_ts = 0
    print("Removing first %i and last %i coupling steps of the execution" % (ignore_init_ts, ignore_end_ts))

    # Specify the step to use to read the lucia files (1 to read all files, 10 to read every 10 files, etc)
    read_files_factor = 5
    print("Reading one every %i files" % read_files_factor)

    # Create directories where outputs will be stored. Skip if already exist.
    os.makedirs(path_csv, exist_ok=True)
    os.makedirs(path_plots, exist_ok=True)

    number_of_components = len(glob.glob(data_path + "lucia.??.000000"))

    model_names = []

    field_frames = {}
    n_proc = {}
    n_proc_cpl = {}
    final_field_results = {}
    all_component_dependencies = {}
    total_dependencies = {}
    number_of_ts = {}
    number_ts_executed = {}
    data = {}
    fields = {}
    component_ids = {}
    ts_ids = {}

    # Read master files to get useful information
    for component_number in range(1, number_of_components + 1):

        # Get component name and number of ts executed from the master
        component, number_ts, ts = get_info_master(component_number, data_path)

        if number_ts == 0:
            continue
        number_ts_executed[component] = number_ts
        model_names.append(component)
        component_ids[component] = f"{component_number:02d}"
        ts_ids[component] = ts

    most_periodic_coupled_component = max(number_ts_executed, key=number_ts_executed.get)
    if number_ts_executed[most_periodic_coupled_component] <= (ignore_init_ts + ignore_end_ts):
        print("Error: more coupling steps to ignore than simulated! Check ignore_init/end_ts values.")
        sys.exit(1)
    first_sim_ts = ts_ids[most_periodic_coupled_component][ignore_init_ts]
    last_sim_ts = ts_ids[most_periodic_coupled_component][-(ignore_end_ts+1)]

    print("Only coupling steps between", max(0, first_sim_ts), "and", last_sim_ts,
          "(included) are taken into account for the study")

    for component in model_names:

        print("\nReading %s: " % component, end='')

        component_id = component_ids[component]

        # Read data form lucia files
        data_df, fields_df, num_files, num_files_cpl, n_ts = read_data(component_id, first_sim_ts, last_sim_ts,
                                                                       read_files_factor, data_path)

        print("%s has executed %d coupling steps. Only %d are taken into account for the study"
              % (component, number_ts_executed[component], n_ts))
        print("%s has used %d MPI processes. Only %d are used for the study" % (component, num_files, num_files_cpl))

        n_proc[component] = num_files
        n_proc_cpl[component] = num_files_cpl
        number_of_ts[component] = n_ts
        data[component] = data_df
        fields[component] = fields_df

    for component in model_names:

        # DataFrame to store the Fields. Rename cols
        fields_received = fields[component][fields[component].Operation == 'RC']
        fields_sent = fields[component][fields[component].Operation == 'SN']
        df = pd.concat([fields_received, fields_sent])

        df.insert(0, "Origin", component, True)

        # Store the component data to main structures
        field_frames[component] = df

    # Since all components are running in parallel, we choose to use the most periodic coupled
    # component execution time as common.
    # Care! this is after delete_irregular_ts and not the total execution time of the experiment
    cpl_execution_time = data[most_periodic_coupled_component].iloc[-1].Time - \
                         data[most_periodic_coupled_component].iloc[0].Time
    ts = data[most_periodic_coupled_component].Timestep.unique()
    simulated_time = ts[-1] - ts[0]

    # Find the field interchanges between components. Stored in field_frames
    get_coupling_interchanges(field_frames, model_names)

    # Get MPI_get, Interpo and MPI_put average time during the run per Field
    main_computation(model_names, data, n_proc_cpl, final_field_results)

    # Find dependencies between components
    get_component_dependencies(model_names, field_frames, final_field_results, cpl_execution_time,
                               all_component_dependencies, total_dependencies)

    # Write to CSV
    sypd, chpsy = write_results(model_names, field_frames, final_field_results, all_component_dependencies,
                         cpl_execution_time, n_proc, simulated_time, number_of_ts, path_csv)

    # Create plots
    show_plots(model_names, final_field_results, cpl_execution_time,
               total_dependencies, sypd, chpsy, path_plots)

    print("\nLUCIA results in %s and %s directories" % (path_plots, path_csv))

    return 0


def get_info_master(component_number, data_path):

    number = f"{component_number:02d}"
    file_name = data_path + "lucia." + number + ".000000"
    df = pd.read_csv(file_name,
                     names=["Balance", "Timestep", "Field", "Order", "Action", "Time"],
                     delim_whitespace=True,
                     dtype={'Timestep': str, 'Field': str, 'Order': str, 'Action': str,
                            'Time': float}).iloc[:, 1:]
    component_name = df.iloc[1, 1]
    fields, data = prepare_dataframe(df)
    ts = data.Timestep.unique()
    n_ts = len(ts)

    return component_name, n_ts, ts


def read_data(component_id, first_sim_ts, last_sim_ts, read_files_factor, data_path):
    list_of_data = []
    files_to_read = []
    input_files = glob.glob(data_path + "lucia." + component_id + ".*")
    input_files.sort()
    num_files = len(input_files)
    for i in range(0, num_files, read_files_factor):
        files_to_read.append(input_files[i])
    num_files_cpl = 0
    num_files_to_read = len(files_to_read)
    perc = 10
    for count, file_name in enumerate(files_to_read):
        if count == math.ceil(num_files_to_read * perc/100):
            print(int(math.ceil(perc)), "%..", sep='', end='', flush=True)
            perc += 10
        df = pd.read_csv(file_name,
                         names=["Balance", "Timestep", "Field", "Order", "Action", "Time"],
                         delim_whitespace=True,
                         dtype={'Timestep': str, 'Field': str, 'Order': str, 'Action': str,
                                'Time': float}).iloc[:, 1:]
        if file_name == data_path + "lucia." + component_id + ".000000":
            # Get component name
            fields, data_f = prepare_dataframe(df)
            data_f, number_of_ts = delete_irregular_ts(data_f, first_sim_ts, last_sim_ts)
            num_files_cpl += 1
        else:
            _, data_f = prepare_dataframe(df)
            # In case only the master process communicates with Oasis
            if not data_f.empty:
                data_f, _ = delete_irregular_ts(data_f, first_sim_ts, last_sim_ts)
                num_files_cpl += 1

        list_of_data.append(data_f)
    print("100%")
    # Concat the data from all MPI slave processes.
    data_df = pd.concat(list_of_data, axis=0, ignore_index=True)

    return data_df, fields, num_files, num_files_cpl, number_of_ts


def prepare_dataframe(data_in):

    # Separate header from data
    is_head = data_in['Time'].isna()
    head = data_in[is_head].copy()  # Full copy to avoid warning when changing column datatype
    data = data_in[~is_head].copy()

    # Get fields
    fields = head[pd.notnull(head.Order)].copy()
    fields.rename(index=str, columns={"Timestep": "Operation", "Order": "Fields", "Time": "Destination"}, inplace=True)
    del fields["Action"]
    fields.Field = fields.Field.astype(int)

    # is_mpi = data[data.Action == "MPI"].copy(deep=False)
    # is_mpi.Action = is_mpi.Action + "_" + is_mpi.Time
    # is_mpi.Time = is_mpi.Extra
    # data.update(is_mpi)
    # # del data.Extra

    data[["Timestep", "Field"]] = data[["Timestep", "Field"]].astype(int)

    return fields, data


def delete_irregular_ts(data, first_sim_ts, last_sim_ts):

    new_data = data[data.Timestep.between(first_sim_ts, last_sim_ts)]
    ts = new_data.Timestep.unique()
    number_of_ts = len(ts)

    return new_data, number_of_ts


def get_coupling_interchanges(field_frames, model_names):
    fields_origin_destiny = pd.concat(field_frames)
    fields_origin_destiny = fields_origin_destiny.sort_values(by=['Field'])
    fields_origin_destiny = fields_origin_destiny.reset_index(drop=True)
    for i in range(0, fields_origin_destiny['Field'].max() * 2, 2):
        fields_origin_destiny.loc[i, 'Destination'] = fields_origin_destiny.loc[i + 1, 'Origin']
        fields_origin_destiny.loc[i + 1, 'Destination'] = fields_origin_destiny.loc[i, 'Origin']
    for component in model_names:
        model = field_frames[component].iloc[0]['Origin']
        model_mk = fields_origin_destiny['Origin'] == model
        field_frames[component] = fields_origin_destiny[model_mk]


# Find the time spent in the coupling per field
def main_computation(model_names, data, n_proc_cpl, final_field_results):
    for component in model_names:

        data_c = data[component].reset_index(drop=True)

        field_data = []

        # iterate for every field
        for field in data_c.Field.unique():
            # Get data from a single field and store it on data_field.
            data_field = data_c[data_c.Field == field]

            # Masks to filter mpi, interpolation, before and after operations
            is_interp = data_field.Action == 'interpo'
            is_mpi_put = data_field.Action == 'MPI_put'
            is_mpi_get = data_field.Action == 'MPI_get'
            is_before = data_field.Order == 'Before'

            # Compute time spent, update totals and save to list field_data
            time_interp = data_field[is_interp & ~is_before].Time.values - \
                          data_field[is_interp & is_before].Time
            time_mpi_put = data_field[is_mpi_put & ~is_before].Time.values - \
                           data_field[is_mpi_put & is_before].Time
            time_mpi_get = data_field[is_mpi_get & ~is_before].Time.values - \
                           data_field[is_mpi_get & is_before].Time

            # Save results on field_data
            field_time = (time_interp.sum() + time_mpi_get.sum() + time_mpi_put.sum()) / n_proc_cpl[component]
            field_data.append((field, time_mpi_get.sum()/n_proc_cpl[component], time_interp.sum()/n_proc_cpl[component],
                               time_mpi_put.sum()/n_proc_cpl[component], field_time))

        # Save results to a DataFrame
        final_field_results[component] = pd.DataFrame(field_data, columns=["Field", "MPI_get", "Interpolation",
                                                                           "MPI_put", "Total"])


def get_component_dependencies(model_names, field_frames, final_field_results, cpl_execution_time,
                               all_component_dependencies, total_dependencies):

    for component in model_names:
        other_components = [x for x in model_names if not x in component]
        frames = []
        total_value = {}
        for to_component in other_components:
            fields = field_frames[component][field_frames[component].Destination == to_component]
            fields_id = fields.Field
            df = final_field_results[component][final_field_results[component].Field.isin(fields_id)]
            mpi_get_time = df.MPI_get.sum()
            interp_time = df.Interpolation.sum()
            mpi_put_time = df.MPI_put.sum()
            total_coupling_time = mpi_get_time + interp_time + mpi_put_time
            frame = {'MPI_get': mpi_get_time, 'Interpolation': interp_time, 'MPI_put': mpi_put_time}
            df2 = pd.DataFrame(frame, index=[to_component])
            frames.append(df2)
            total_value[to_component] = total_coupling_time
        all_component_dependencies[component] = pd.concat(frames)
        total_dependencies[component] = total_value


def write_results(model_names, field_frames, final_field_results, all_component_dependencies, cpl_execution_time,
                  n_proc, simulated_time, number_of_ts, path_csv):

    total_mpi_get = {}
    total_interpo = {}
    total_mpi_put = {}
    component_exe_time = {}
    component_exe_cost = {}
    component_cost = {}
    coupling_time_cost = {}
    mpi_get_cost = {}
    interpo_cost = {}
    total_time_in_cpl = {}
    percentual_component_exe_time = {}
    percentual_time_in_cpl = {}
    percentual_mpi_get = {}
    percentual_interpo = {}
    percentual_cpl_cost = {}
    sypd = {}
    chpsy = {}

    out_summary = open(path_csv + "summary", "w")
    total_n_proc = sum(n_proc.values())
    cpl_execution_cost = cpl_execution_time / 3600 * total_n_proc

    for component in model_names:
        file_out = path_csv + component

        # Write fields used by each component
        out_file = open(file_out, "w")
        out_file.write("Results for " + component + ":\n\n\n")
        out_file.write("Fields that the component uses during the coupling:\n\n")
        field_frames[component].to_csv(out_file, float_format='%g', mode="a", index=False)
        out_file.write("\n-------------------------\n\n")

        # Write the total execution time
        out_file.write("Total execution time: %.3g\n\n" % cpl_execution_time)

        # Write the coupling time of each field
        out_file.write("Time in interpolation or MPI per Field:\n\n")
        final_field_results[component].to_csv(out_file, float_format='%.3f', mode='a', index=False)
        
        total_mpi_get[component] = final_field_results[component].MPI_get.sum()
        percentual_mpi_get[component] = (total_mpi_get[component] / cpl_execution_time) * 100
        mpi_get_cost[component] = (total_mpi_get[component] / 3600) * n_proc[component]

        total_interpo[component] = final_field_results[component].Interpolation.sum()
        percentual_interpo[component] = (total_interpo[component] / cpl_execution_time) * 100
        interpo_cost[component] = (total_interpo[component] / 3600) * n_proc[component]
        
        total_mpi_put[component] = final_field_results[component].MPI_put.sum()
        
        total_time_in_cpl[component] = total_interpo[component] + total_mpi_put[component] + total_mpi_get[component]
        percentual_time_in_cpl[component] = (total_time_in_cpl[component]/cpl_execution_time) * 100
        coupling_time_cost[component] = (total_time_in_cpl[component] / 3600) * n_proc[component]

        percentual_cpl_cost[component] = coupling_time_cost[component] / cpl_execution_cost * 100

        out_file.write("\n\u03A3,%.3g,%.3g,%.3g,%.3g" %
                       (total_mpi_get[component], total_interpo[component], total_mpi_put[component], total_time_in_cpl[component]))
        out_file.write("\n\n-------------------------\n\n")

        component_exe_time[component] = cpl_execution_time - total_time_in_cpl[component]
        percentual_component_exe_time[component] = (component_exe_time[component]/cpl_execution_time) * 100
        # Cost
        component_exe_cost[component] = (component_exe_time[component] / 3600) * n_proc[component]
        component_cost[component] = (cpl_execution_time / 3600) * n_proc[component]

        # Write the component dependencies
        out_file.write("Dependencies (s):\n\n")
        other_components = [x for x in model_names if not x in component]
        for to_component in other_components:
            mpi_get = all_component_dependencies[component].loc[to_component, 'MPI_get']
            interpo = all_component_dependencies[component].loc[to_component, 'Interpolation']
            mpi_put = all_component_dependencies[component].loc[to_component, "MPI_put"]
            total_coupling_time_to_component = mpi_get + interpo + mpi_put
            out_file.write("Component %s has an overhead of %.3f (%.2f%%) seconds due to coupling with %s\n"
                           % (component, total_coupling_time_to_component,
                              (total_coupling_time_to_component / cpl_execution_time) * 100, to_component))
            all_component_dependencies[component].loc[[to_component]].to_csv(out_file, float_format='%.3f', mode='a')

        out_file.close()

        # CMIP6 metrics
        sypd[component] = (simulated_time / 365) / component_exe_time[component]
        chpsy[component] = n_proc[component] * (24 / sypd[component])

        # Find the coupling cost
        out_summary.write(component)
        out_summary.write("\nNumber of processes: %d" % n_proc[component])
        out_summary.write("\nNumber of ts: %d" % number_of_ts[component])
        out_summary.write("\nCoupled execution time: %.3f" % cpl_execution_time)
        out_summary.write("\nComponent execution time: %.3f (%.2f%%)"
                          % (component_exe_time[component], percentual_component_exe_time[component]))
        out_summary.write("\nCoupling time: %.3f (%.2f%%)"
                          % (total_time_in_cpl[component], percentual_time_in_cpl[component]))
        out_summary.write("\nWaiting time: %.3f (%.2f%%)"
                          % (total_mpi_get[component], percentual_mpi_get[component]))
        out_summary.write("\nInterpolation time: %.3f (%.2f%%)"
                          % (total_interpo[component], percentual_interpo[component]))
        out_summary.write("\nCoupled component cost (coupled time (h) * num_proc): %.3f" % component_cost[component])
        out_summary.write("\nComponent cost (component time (h) * num_proc): %.3f" % component_exe_cost[component])
        out_summary.write("\nCoupling cost (coupling time (h) * num_proc): %.3f" % coupling_time_cost[component])
        out_summary.write("\nWaiting cost (Waiting time (h) * num_proc): %.3f" % mpi_get_cost[component])
        out_summary.write("\nInterpolation cost (Interpolation time (h) * num_proc): %.3f" % interpo_cost[component])
        out_summary.write("\nPercentual coupling cost (component coupling cost / coupled execution cost): %.3f%%"
                          % percentual_cpl_cost[component])

        out_summary.write("\n\n%s SYPD: %.3f" % (component, sypd[component]))
        out_summary.write("\n%s CHPSY: %.3f" % (component, chpsy[component]))
        out_summary.write("\n\n-------------------------\n\n")

    cpl_cost = 1 - sum(component_exe_cost.values()) / ((cpl_execution_time / 3600) * total_n_proc)
    out_summary.write("\nTotal coupling cost: %.2f%%" % (cpl_cost * 100))
    out_summary.write("\nTotal coupling execution cost (execution time (h) * num_proc): %.2f" % cpl_execution_cost)
    cpl_sypd = (simulated_time / 365) / cpl_execution_time
    out_summary.write("\nCoupled SYPD: %.2f" % cpl_sypd)
    cpl_chpsy = total_n_proc * (24 / cpl_sypd)
    out_summary.write("\nCoupled CHPSY: %.2f" % cpl_chpsy)
    out_summary.close()

    # Table of results
    l_frames = []
    for component in model_names:
        frame = {'nproc': n_proc[component], 'number_ts': number_of_ts[component], 'exec_time': component_exe_time[component],
                 'waiting_time': total_mpi_get[component], 'interpo_time': total_interpo[component],
                 'SYPD': sypd[component], 'CHPSY': chpsy[component], 'cpl_cost': percentual_cpl_cost[component]}
        tmp_df = pd.DataFrame(frame, index=[component])
        l_frames.append(tmp_df)

    # Add coupled data
    frame = {'nproc': total_n_proc, 'number_ts': max(number_of_ts.values()), 'exec_time': cpl_execution_time,
             'waiting_time': sum(total_mpi_get.values()), 'interpo_time': sum(total_interpo.values()),
             'SYPD': cpl_sypd, 'CHPSY': cpl_chpsy, 'cpl_cost': cpl_cost}

    l_frames.append(pd.DataFrame(frame, index=["Coupled"]))
    table_df = pd.concat(l_frames, axis=0, ignore_index=False)
    table_df[['nproc', 'number_ts']] = table_df[['nproc', 'number_ts']].astype(int)
    table_out = open(path_csv + 'table.csv', mode='w')
    table_df.to_csv(table_out, float_format='%.3f')
    table_out.close()

    print("\nCoupled SYPD: %.3f" % cpl_sypd)
    print("Coupled CHPSY: %.3f" % cpl_chpsy)
    print("Coupling cost: %.3f%%" % (cpl_cost * 100))

    sypd["Coupled"] = cpl_sypd
    chpsy["Coupled"] = cpl_chpsy
    return sypd, chpsy


def show_plots(model_names, data_fields, cpl_execution_time, total_dependencies, sypd, chpsy, path_plots):

    for component in model_names:
        # Total component/coupling time
        names = ['useful', 'interp', "Oasis_put", "Oasis_get"]
        total_component_exe_time = cpl_execution_time - data_fields[component].Total.sum()
        total_interp = data_fields[component].Interpolation.sum()
        total_mpi_put = data_fields[component].MPI_put.sum()
        total_mpi_get = data_fields[component].MPI_get.sum()
        total_values = [total_component_exe_time, total_interp, total_mpi_put, total_mpi_get]
        fig1, ax1 = plt.subplots(figsize=(4, 3))
        ax1.bar(names, total_values, width=0.5)
        ax1.set_ylabel('time (s)')
        ax1.set_title(component)
        fig1.savefig(path_plots + component + '.png')

        # Plot component dependencies
        fig2, ax2 = plt.subplots(figsize=(4, 3))
        component_dependencies = total_dependencies[component]
        ax2.bar(*zip(*component_dependencies.items()), color='r')
        ax2.set_ylabel("time (s)")
        ax2.set_title(component + " dependencies")
        fig2.savefig(path_plots + component + '_dependencies.png')

    fig3, ax3 = plt.subplots(figsize=(4, 3))
    if "RNFMAP" in list(sypd.keys()):
        del sypd["RNFMAP"]
    if "RNFMAP" in list(chpsy.keys()):
        del chpsy["RNFMAP"]

    # Plot SYPD
    ax3.bar(list(sypd.keys()), list(sypd.values()), width=0.5)
    ax3.set_ylabel("SYPD")
    ax3.set_title("SYPD per component and coupled")
    fig3.savefig(path_plots + 'SYPD.png')

    # Plot CHPSY
    ax3.bar(list(chpsy.keys()), list(chpsy.values()), width=0.5, color='g')
    ax3.set_title("CHPSY per component and coupled")
    fig3.savefig(path_plots + 'CHPSY.png')


# Run
start = time.time()
main()
end = time.time()
print("Total time spent in LUCIA (s) : ", end - start)
