import pandas as pd
import matplotlib.pyplot as plt
import glob
import os
import time
import math
#from pympler import asizeof    # It can be ued to profile memory usage


def main():

    # Paths to get the data (lucia.??.?????? files) and to store the results (csv and plots) IFS_NEMOp_TM5c_lpjg_test
    exp_cfg = "48IFS_90TM5_test"
    data_path = "./../data/" + exp_cfg + "/"
    path_csv = './csv_results/' + exp_cfg + "/"
    path_plots = './plots/' + exp_cfg + "/"

    if not os.path.exists(data_path):
        print("No input data provided. Check data path and exp_cfg variable. Current data_path: " + data_path)
        return 0

    print(exp_cfg)

    # Specify the number of timesteps to be shown in the plots. Long runs can make plots illegible otherwise.
    # If number_ts_to_print is -1 all ts will be shown
    number_ts_to_print = 64

    # Specify the number of timesteps that will be considered as init and end, therefore, ignored for the study
    ignore_init_ts = 50
    ignore_end_ts = 50

    # Create directories where outputs will be stored. Skip if already exist.
    os.makedirs(path_csv, exist_ok=True)
    os.makedirs(path_plots, exist_ok=True)

    number_of_components = len(glob.glob(data_path + "lucia.??.000000"))

    model_names = []

    field_frames = {}
    all_data_frames = {}
    timesteps = {}
    number_of_files = {}
    base_times = {}
    final_field_results = {}
    all_component_dependencies = {}
    total_dependencies = {}
    total_execution_time = {}
    ts_executed = {}
    number_ts_executed = {}
    data = {}
    fields = {}

    # Read files and store data into pandas dataframes
    for component_number in range(1, number_of_components + 1):

        # Read data form lucia files
        data_df, num_files = read_data(component_number, data_path)

        # Get component name
        component = data_df.iloc[1, 1]

        # Remove blank spaces, join MPI get and MPI put cols. Separate headers from data.
        fields[component], data[component] = prepare_dataframe(data_df)

        # We ignore IO servers (or any component without coupling operations)
        if fields[component].empty:
            continue

        model_names.append(component)
        number_of_files[component] = num_files

        ts_executed[component] = data[component].Timestep.unique()
        number_ts_executed[component] = len(ts_executed[component])

    # TODO: This is hardcoded. LPJG only uses one proc to communicate with OASIS
    if "lpjg" in model_names:
        number_of_files["lpjg"] = 1

    most_periodic_coupled_component = max(number_ts_executed, key=number_ts_executed.get)

    for component in model_names:
        ratio = number_ts_executed[most_periodic_coupled_component]/number_ts_executed[component]
        number_of_init_ts_to_ignore = math.ceil(ignore_init_ts/ratio)
        number_of_end_ts_to_ignore = math.ceil(ignore_end_ts/ratio)

        print(component, "Removing first ", number_of_init_ts_to_ignore, "and last", number_of_end_ts_to_ignore)
        # Remove init/end timesteps
        final_data, number_of_ts, base_times[component] = delete_irregular_ts(data[component], component,
                                                                              number_of_init_ts_to_ignore,
                                                                              number_of_end_ts_to_ignore)

        # Check that there is still data after removing the init and end timesteps
        if final_data.empty:
            print("Model", component, "has no data!.", number_of_init_ts_to_ignore + number_of_end_ts_to_ignore,
                  "ts have been removed and only", number_of_ts + number_of_init_ts_to_ignore +
                  number_of_end_ts_to_ignore, "ts have been executed during the simulation")
            print("Check that the number of timesteps ignored (init and end) is not greater than the total number of "
                  "timesteps of the simulation for this component. ")
            continue

        # Care! this is after delete_irregular_ts and not the total execution time of the experiment
        total_execution_time[component] = final_data.iloc[-1].Time - base_times[component]

        print(component, "has executed", number_of_ts + number_of_init_ts_to_ignore + number_of_end_ts_to_ignore,
              "timesteps. Only", number_of_ts, "are taken into account")

        if component == "ctm5mp":
            timesteps[component] = get_tm5_timesteps(final_data)
        else:
            timesteps[component] = get_tm5_timesteps(final_data)

        # DataFrame to store the Fields. Rename cols
        fields_received = fields[component][fields[component].Operation == 'RC']
        fields_sent = fields[component][fields[component].Operation == 'SN']
        df = pd.concat([fields_received, fields_sent])

        df.insert(0, "Origin", component, True)

        # Store the component data to main structures
        field_frames[component] = df
        all_data_frames[component] = final_data

    # Find the field interchanges between components. Stored in field_frames
    get_coupling_interchanges(field_frames, model_names)

    # Find the time spend in the coupling per field
    # Method:
    # Subtract the time before a coupling operation from the after value for a specific
    # operation type (interpo/MPI_*) and Field.\nDo this for all coupling timesteps
    # (all occurrences on the same file) and average the result (Res).
    # Compute the average of the result (Res) coming from all the
    # files of the same component
    for component in model_names:

        data_c = all_data_frames[component].reset_index(drop=True)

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
                          data_field[is_interp & is_before].Time.values
            time_mpi_put = data_field[is_mpi_put & ~is_before].Time.values - \
                           data_field[is_mpi_put & is_before].Time.values
            time_mpi_get = data_field[is_mpi_get & ~is_before].Time.values - \
                           data_field[is_mpi_get & is_before].Time.values

            # Save results on field_data
            field_time = (time_interp.sum() + time_mpi_get.sum() + time_mpi_put.sum()) / number_of_files[component]
            field_data.append((field, time_interp.sum()/number_of_files[component],
                               time_mpi_put.sum()/number_of_files[component],
                               time_mpi_get.sum()/number_of_files[component], field_time))

        # Save results to a DataFrame
        final_field_results[component] = pd.DataFrame(field_data, columns=["Field", "Interpolation", "MPI_put",
                                                                           "MPI_get", "Total"])

    # Find dependencies between components
    get_component_dependencies(model_names, field_frames, final_field_results, total_execution_time,
                               all_component_dependencies, total_dependencies)

    # Write to CSV
    write_results(model_names, field_frames, final_field_results, all_component_dependencies,
                  timesteps, total_execution_time, path_csv)

    # Create plots
    show_plots(model_names, final_field_results, total_execution_time,
               total_dependencies, timesteps, number_ts_to_print, path_plots)

    # Check results
    # check_results(model_names, all_data_frames, final_field_results, timesteps, base_times)

    print("Output in \"plots\" and \"csv_results\" directories")

    return 0


def read_data(component_number, data_path):
    list_of_slaves_data = []
    number = f"{component_number:02d}"
    input_files = glob.glob(data_path + "lucia." + number + ".*")
    num_files = len(input_files)
    for file_name in input_files:
        df = pd.read_csv(file_name,
                         names=["Balance", "Timestep", "Field", "Order", "Action", "Time", "Extra"],
                         delim_whitespace=True,
                         dtype={'Timestep': str, 'Field': str, 'Order': str, 'Action': str,
                                'Time': str, 'Extra': float}).iloc[:, 1:]
        list_of_slaves_data.append(df)

    # Concat the data from all MPI slave processes.
    data_df = pd.concat(list_of_slaves_data, axis=0, ignore_index=True)

    return data_df, num_files


def prepare_dataframe(data_in):

    is_mpi_mk = data_in['Action'] == "MPI"
    is_mpi = data_in[is_mpi_mk].copy(deep=False)
    is_mpi['Action'] = is_mpi['Action'] + "_" + is_mpi['Time']
    is_mpi['Time'] = is_mpi['Extra']
    data_in.update(is_mpi)
    del data_in['Extra']

    # Separate header from data
    is_head = data_in['Time'].isna()
    head = data_in[is_head].copy()
    head.drop_duplicates(inplace=True)

    # Get fields
    fields = head[pd.notnull(head.Order)].copy()
    fields.rename(index=str, columns={"Timestep": "Operation", "Order": "Fields", "Time": "Destination"}, inplace=True)
    del fields["Action"]
    fields.Field = fields.Field.astype(int)
    data = data_in[~is_head].copy()  # I use a full copy to avoid warning when changing column datatype
    data[["Timestep", "Field"]] = data[["Timestep", "Field"]].astype(int)
    data[["Time"]] = data[["Time"]].astype(float)
    idx = data[data.Timestep < 0].index
    data.drop(idx, inplace=True)
    data.reset_index(drop=True, inplace=True)
    return fields, data


# Delete the first number_of_init_ts_to_ignore and last timesteps from data
def delete_irregular_ts(in_data, model_name, number_of_init_ts_to_ignore, number_of_end_ts_to_ignore):

    ts = in_data.Timestep.unique()
    number_of_ts = len(ts)

    if (number_of_init_ts_to_ignore + number_of_end_ts_to_ignore) >= number_of_ts:
        print("Error! In component", model_name, ", the number of timesteps to ignore is greater or equal "
                                                 "than the number of timesteps executed.")
        exit(0)

    # In case there is nothing to do
    if (number_of_init_ts_to_ignore + number_of_end_ts_to_ignore) == 0:
        return in_data, number_of_ts, in_data.Time.min()

    # Only keep selected ts
    ts = ts[number_of_init_ts_to_ignore:(number_of_ts - number_of_end_ts_to_ignore)]
    new_data = in_data[in_data.Timestep.isin(ts)]

    # Update base time with the first event found in the remaining data
    base_time = new_data.Time.min()

    # Update number of ts
    number_of_ts -= number_of_init_ts_to_ignore + number_of_end_ts_to_ignore

    return new_data, number_of_ts, base_time


def get_timesteps(data):
    li = []
    lminmax = []
    lstd = []
    for ts in data.Timestep.unique():
        data_ts = data[data.Timestep == ts]
        get_mk = data_ts.Action == "MPI_get"
        is_get = data_ts[get_mk]
        is_interpo = data_ts[~get_mk]

        first_get_op = is_get.iloc[0]
        first_get_op_mk = (data_ts.Field == first_get_op.Field) & \
                          (data_ts.Order == first_get_op.Order) & \
                          (data_ts.Action == first_get_op.Action)

        last_get_op = is_get.iloc[-1]
        last_get_op_mk = (data_ts.Field == last_get_op.Field) & \
                         (data_ts.Order == last_get_op.Order) & \
                         (data_ts.Action == last_get_op.Action)

        get_op_times = data_ts[last_get_op_mk].Time.values - data_ts[first_get_op_mk].Time.values


        first_interpo_op = is_interpo.iloc[0]
        first_interpo_op_mk = (data_ts.Field == first_interpo_op.Field) & \
                              (data_ts.Order == first_interpo_op.Order) & \
                              (data_ts.Action == first_interpo_op.Action)

        last_interpo_op = is_interpo.iloc[-1]
        last_interpo_op_mk = (data_ts.Field == last_interpo_op.Field) & \
                             (data_ts.Order == last_interpo_op.Order) & \
                             (data_ts.Action == last_interpo_op.Action)

        interpo_op_times = data_ts[last_interpo_op_mk].Time.values - data_ts[first_interpo_op_mk].Time.values

        component_ts_times = data_ts[first_interpo_op_mk].Time.values - data_ts[last_get_op_mk].Time.values
        li.append([ts, get_op_times.mean(), component_ts_times.mean(), interpo_op_times.mean()])
        lstd.append([ts, get_op_times.std(), component_ts_times.std(), interpo_op_times.std()])
        lminmax.append([ts, get_op_times.max(), component_ts_times.max(), interpo_op_times.max()])

    # Create timesteps dataframe. Index used as timestep number identifier.
    timesteps = pd.DataFrame(li, columns=["Timestep", "MPI_get", "component_ts", "interpo"])

    return timesteps


def get_tm5_timesteps(data):
    li = []
    lminmax = []
    lstd = []
    first_ts = True
    for ts in data.Timestep.unique():
        data_ts = data[data.Timestep == ts]
        get_mk = data_ts.Action == "MPI_get"
        is_get = data_ts[get_mk]
        is_interpo = data_ts[~get_mk]

        if not is_get.empty:
            interpo_op_times = pd.Series(0)
            # This is the irregular coupling field only used by master proc
            first_get_op = data_ts[(data_ts[['Field','Order']] == [9, "Before"]).all(1)]

            last_get_op = is_get.iloc[-1]
            last_get_op_mk = (data_ts.Field == last_get_op.Field) & \
                             (data_ts.Order == last_get_op.Order) & \
                             (data_ts.Action == last_get_op.Action)

            serial_component_time = data_ts[(data_ts[['Field','Order']] == [12, "Before"]).all(1)].Time.values -\
                                    data_ts[(data_ts[['Field','Order']] == [11, "After"]).all(1)].Time.values
            get_op_times = data_ts[last_get_op_mk].Time.values - first_get_op.Time.values - serial_component_time

            if not first_ts:
                component_ts_times = first_get_op.Time.values - last_prev_op + serial_component_time
            else:
                component_ts_times = serial_component_time

            last_prev_op = data_ts[last_get_op_mk].Time.values

        else:
            get_op_times = pd.Series(0)
            first_interpo_op = is_interpo.iloc[0]
            first_interpo_op_mk = (data_ts.Field == first_interpo_op.Field) & \
                                  (data_ts.Order == first_interpo_op.Order) & \
                                  (data_ts.Action == first_interpo_op.Action)

            last_interpo_op = is_interpo.iloc[-1]
            last_interpo_op_mk = (data_ts.Field == last_interpo_op.Field) & \
                                 (data_ts.Order == last_interpo_op.Order) & \
                                 (data_ts.Action == last_interpo_op.Action)

            interpo_op_times = data_ts[last_interpo_op_mk].Time.values - data_ts[first_interpo_op_mk].Time.values
            first_op = data_ts[first_interpo_op_mk].Time.values

            if not first_ts:
                component_ts_times = first_op - last_prev_op
            else:
                component_ts_times = pd.Series(0)

            last_prev_op = data_ts[first_interpo_op_mk].Time.values

        li.append([ts, get_op_times.mean(), component_ts_times.mean(), interpo_op_times.mean()])
        #lstd.append([ts, get_op_times.std(), component_ts_times.std(), interpo_op_times.std()])
        #lminmax.append([ts, get_op_times.max(), component_ts_times.max(), interpo_op_times.max()])

        first_ts = False

    # Create timesteps dataframe. Index used as timestep number identifier.
    timesteps = pd.DataFrame(li, columns=["Timestep", "MPI_get", "component_ts", "interpo"])

    return timesteps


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


def get_component_dependencies(model_names, field_frames, final_field_results, total_execution_time, all_component_dependencies, total_dependencies):
    for component in model_names:
        other_components = [x for x in model_names if not x in component]
        frames = []
        total_value = {}
        print("Component %s total execution time = %.3f" % (component, total_execution_time[component]))
        for to_component in other_components:
            fields = field_frames[component][field_frames[component].Destination == to_component]
            fields_id = fields.Field
            df = final_field_results[component][final_field_results[component].Field.isin(fields_id)]
            mpi_put_time = df.MPI_put.sum()
            mpi_get_time = df.MPI_get.sum()
            interp_time = df.Interpolation.sum()
            total_coupling_time = mpi_put_time + mpi_get_time + interp_time
            print("Component %s has an overhead of %.3f (%.2f%%) seconds due to coupling with %s"
                  % (component, total_coupling_time, total_coupling_time/total_execution_time[component]*100, to_component))
            frame = {'Interpolation': interp_time, 'MPI_put': mpi_put_time, 'MPI_get': mpi_get_time}
            df2 = pd.DataFrame(frame, index=[to_component])
            frames.append(df2)
            total_value[to_component] = total_coupling_time
        all_component_dependencies[component] = pd.concat(frames)
        total_dependencies[component] = total_value
    print("\n")


def write_results(model_names, field_frames, final_field_results, all_component_dependencies, timesteps, total_execution_time, path_csv):
    out_summary = open(path_csv + "summary", "w")
    for component in model_names:
        file_out = path_csv + component + '.csv'

        # Write fields used by each component
        out_file = open(file_out, "w")
        out_file.write("Results for " + component + ":\n\n\n")
        out_file.write("Fields that the component uses during the coupling:\n\n")
        field_frames[component].to_csv(out_file, mode="a", index=False)
        out_file.write("\n-------------------------\n\n")

        # Write the total execution time
        out_file.write("Total execution time: " + str(total_execution_time[component]) + "\n\n")

        # Write the coupling time of each field
        out_file.write("Time in interpolation or MPI per Field:\n\n")
        final_field_results[component].to_csv(out_file, mode='a', index=False)
        out_file.write("\nSum (interpo, MPI_put, MPI_get, Total):\n")
        total_interpo = final_field_results[component].Interpolation.sum()
        total_MPI_put = final_field_results[component].MPI_put.sum()
        total_MPI_get = final_field_results[component].MPI_get.sum()
        total = total_interpo + total_MPI_put + total_MPI_get
        out_file.write(str(total_interpo) + ',' + str(total_MPI_put) + ',' + str(total_MPI_get) + ',' + str(total))
        out_file.write("\n-------------------------\n\n")

        # Write the time of each timestep of the component
        out_file.write("Timesteps:\n\n")
        out_file.write("timestep, MPI_get, component_ts, interpo + MPI_put\n")
        timesteps[component].to_csv(out_file, mode='a')
        out_file.write("\n SUM: MPI_get, component_ts, interpo\n")
        out_file.write(str(timesteps[component].MPI_get.sum()) + ", " +
                       str(timesteps[component].component_ts.sum()) + ", " +
                       str(timesteps[component].interpo.sum()))
        # Write irregular ts IFS
        if component == "ATMIFS":
            means = timesteps[component].component_ts.groupby((timesteps[component].Timestep/2700) % 4 == 0).mean()
            ts_without_radiation = means[0]
            ts_with_radiation = means[1]
            out_file.write("\n\n Mean ts without radiation = " + str(ts_with_radiation))
            out_file.write("\n Mean ts with radiation = " + str(ts_without_radiation))

        mean_ts = timesteps[component].component_ts.mean()
        out_file.write("\n\n Mean component ts = " + str(mean_ts))
        out_file.write("\n-------------------------\n\n")



        # Write the component dependencies
        out_file.write(component + " dependencies: (in seconds)\n\n")
        all_component_dependencies[component].to_csv(out_file, mode='a')

        out_file.close()

        # Find the coupling cost
        out_summary.write(component)
        out_summary.write("Total execution time: " + str(total_execution_time[component]))
        out_summary.write("\nCoupling cost: " + str(total) +
                          " (" + str(total/total_execution_time[component]*100) + "%)")
        out_summary.write("\nWaiting: " + str(total_MPI_get) + " Interpolation: " + str(total_interpo) +
                          " Sending: " + str(total_MPI_put) + "\n\n")
    out_summary.close()


def show_plots(model_names, data_fields, total_execution_time, total_dependencies, timesteps, n_ts_to_print, path_plots):

    # Set plots width automatically depending on the number of timesteps to be printed
    plot_width = max(n_ts_to_print / 5, 4.0)

    # fig4, ax4 = plt.subplots(figsize=(plot_width * 2, len(model_names) + 1))

    for component in model_names:
        number_ts_to_print = n_ts_to_print
        # Total component/coupling time
        names = ['component_time', 'interp', "Oasis_put", "Oasis_get"]
        total_component_time = total_execution_time[component] - data_fields[component].Total.sum()
        total_interp = data_fields[component].Interpolation.sum()
        total_mpi_put = data_fields[component].MPI_put.sum()
        total_mpi_get = data_fields[component].MPI_get.sum()
        total_values = [total_component_time, total_interp, total_mpi_put, total_mpi_get]
        fig1, ax1 = plt.subplots(figsize=(4, 3))
        ax1.bar(names, total_values, width=0.5)
        ax1.set_ylabel('time (s)')
        ax1.set_title(component)
        fig1.savefig(path_plots + component + '.png')

        if component == "ctm5mp":
            number_ts_to_print = math.ceil(number_ts_to_print/8)
        elif component == "lpjg":
            number_ts_to_print = math.ceil(number_ts_to_print/32)

        if number_ts_to_print != 0:
            if number_ts_to_print < 0:
                number_ts_to_print = timesteps[component].shape[0]
            else:
                number_ts_to_print = min(number_ts_to_print, timesteps[component].shape[0])

            data_to_print = timesteps[component].iloc[:number_ts_to_print, :]

            # Plot component timesteps
            fig2, ax2 = plt.subplots(figsize=(plot_width, 4))
            data_to_print.plot(ax=ax2, kind='bar', x='Timestep', y='component_ts', legend=False,
                               title='Component time ' + component)
            ax2.set_ylabel("time (s)")
            ax2.set_xlabel("timestep")
            fig2.tight_layout()
            fig2.savefig(path_plots + component + '_timesteps.png')

            # Plot coupling timesteps. Reuse previous Axes
            fig3, ax3 = plt.subplots(figsize=(plot_width, 4))
            data_to_print.plot.bar(ax=ax3, x='Timestep', stacked=True, title='Coupling timesteps ' + component)
            ax3.set_ylabel("time (s)")
            ax3.set_xlabel("timestep")
            fig3.tight_layout()
            fig3.savefig(path_plots + component + '_coupling_steps.png')

            # # Plot timeline.
            # pivot = 0
            # for i in range(0, number_ts_to_print):
            #     data_to_print = timesteps[component].iloc[i, 1:]
            #     ax4.barh(y=component, width=data_to_print.MPI_get, left=pivot, color="b")
            #     pivot += data_to_print.MPI_get
            #     ax4.barh(y=component, width=data_to_print.component_ts, left=pivot, color="tab:orange")
            #     pivot += data_to_print.component_ts
            #     ax4.barh(y=component, width=data_to_print.interpo, left=pivot, color="g")
            #     pivot += data_to_print.interpo
            #     ax4.barh(y=component, width=plot_width/number_ts_to_print*0.1, height=1, left=pivot, color="k")
            #     pivot += plot_width/number_ts_to_print*0.1     # WARNING: This will make the timeline longer in time)
            # ax4.legend(labels=data_to_print.index, ncol=len(data_to_print.index), bbox_to_anchor=(0, 1),
            #            loc="lower left", fontsize="small")

        # Plot component dependencies
        fig5, ax5 = plt.subplots(figsize=(4, 3))
        component_dependencies = total_dependencies[component]
        ax5.bar(*zip(*component_dependencies.items()), color='r')
        ax5.set_ylabel("time (s)")
        ax5.set_title(component + " dependencies")
        fig5.savefig(path_plots + component + '_dependencies.png')

    # # Save timeline
    # ax4.set_xlabel("time (s)")
    # ax4.set_title("Execution timeline")
    # fig4.savefig(path_plots + 'timeline.png', dpi=900)


def check_results(model_names, data, final_field_results, timesteps, base_times):

    for component in model_names:
        data_before = data[component][data[component].Order == "Before"]
        data_after = data[component][data[component].Order == "After"]

        time_in_oasis = data_after.Time.sum() - data_before.Time.sum()

        data_after = data_after.shift(1)
        data_after.iloc[0] = base_times[component]

        time_out_oasis = data_before.Time.sum() - data_after.Time.sum()

        total_fields_time = final_field_results[component].Interpolation.sum() + \
                            final_field_results[component].MPI_put.sum() + \
                            final_field_results[component].MPI_get.sum()

        print("Check results for", component, ":")
        print("Component_time = ", timesteps[component].Component_time.sum())
        print("Total time out of Oasis (Before - After, this includes component_ts and "
              "time between consecutive coupling op) = ", time_out_oasis)
        print("Coupling_time =", timesteps[component].Coupling_time.sum())
        print("Total time inside Oasis (After - Before) =", time_in_oasis)
        print("Total time between consecutive coupling op = ",
              time_out_oasis - timesteps[component].Component_time.sum())
        print("The difference between Master and slaves average is: (Master, slaves, diff)",
              time_in_oasis, total_fields_time, time_in_oasis - total_fields_time, "\n")


# Run
start = time.time()
main()
end = time.time()
print("Total time spent (s) : ", end - start)
