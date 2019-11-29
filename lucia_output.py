import pandas as pd
import matplotlib.pyplot as plt
import numpy as np
import glob, os, csv, time


def main():

    # Paths to get the data (lucia.??.?????? files) and to store the results (csv and plots)
    data_path = "./../data/IFS_NEMO_TM5/"
    path_csv = './csv_results/'
    path_plots = './plots/'

    # Whether if use only the master data to get the time spent in each field
    # or use the average of all the MPI processes
    use_master_only = False

    # Specify the number of timesteps to be shown in the plots. Long runs can make plots illegible otherwise.
    # If number_ts_to_print is -1 all ts will be shown
    number_ts_to_print = 64

    # Specify the number of timesteps that will be considered as init and end, therefore, ignored for the study
    number_of_init_ts_to_ignore = 2
    number_of_end_ts_to_ignore = 1

    # Create directories where outputs will be stored. Skip if already exist.
    os.makedirs(path_csv, exist_ok=True)
    os.makedirs(path_plots, exist_ok=True)

    number_of_components = len(glob.glob(data_path + "lucia.??.000000"))

    model_names = []

    field_frames = {}
    all_data_frames = {}
    master_data_frames = {}
    timesteps = {}
    number_of_files = {}
    base_times = {}
    final_field_results = {}
    all_component_dependencies = {}
    total_dependencies = {}

    # Read files and store data into pandas dataframes
    for component_number in range(1, number_of_components + 1):
        list_of_slaves_data = []
        num_files = 0
        number = f"{component_number:02d}"
        input_files = glob.glob(data_path + "lucia." + number + ".*")
        master_file_name = data_path + 'lucia.' + number + '.000000'
        for file in input_files:
            if file == master_file_name:
                # Save a copy of the master process of each component in a separate dataframe
                master_df = pd.read_csv(master_file_name,
                                        names=["Balance", "Field", "Order", "Action", "Time", "Extra"],
                                        delim_whitespace=True,
                                        dtype={'Field': str, 'Order': str, 'Action': str,
                                               'Time': str, 'Extra': float}).iloc[:, 1:]
                # If only the data from the master is used, it is copied to data_df.
                if use_master_only:
                    data_df = master_df.copy()
                    num_files = 1
            elif not use_master_only:
                df = pd.read_csv(file,
                                 names=["Balance", "Field", "Order", "Action", "Time", "Extra"],
                                 delim_whitespace=True,
                                 dtype={'Field': str, 'Order': str, 'Action': str,
                                        'Time': str, 'Extra': float}).iloc[:, 1:]
                list_of_slaves_data.append(df)
                num_files += 1

        # Concat the data from all MPI slave processes.
        if list_of_slaves_data:
            data_df = pd.concat(list_of_slaves_data, axis=0, ignore_index=True)
        # In case there is nothing to concat (use_master_only == True or he component only uses 1 MPI process),
        # only the data from the master will be used.
        elif not use_master_only:
            num_files = 1
            data_df = master_df.copy()

        # Remove blank spaces, join MPI get and MPI put cols. Separate headers from data.
        head, data = prepare_dataframe(data_df)
        master_head, master_data = prepare_dataframe(master_df)

        # We ignore IO servers (or any component without coupling operations)
        if master_data.empty:
            continue

        # Get model name
        component = master_head.iloc[1][1]

        # Remove bad timesteps (init and end)
        master_data, number_of_ts, base_times[component] = \
            delete_irregular_ts(master_data, component, number_of_init_ts_to_ignore, number_of_end_ts_to_ignore, 1)
        data, *_ = delete_irregular_ts(data, component, number_of_init_ts_to_ignore,
                                       number_of_end_ts_to_ignore, num_files)

        # TODO only for debug purposes
        print(component, "has executed", number_of_ts, "timesteps")

        if (number_of_init_ts_to_ignore + number_of_end_ts_to_ignore) == 0:
            base_times[component] = float(master_head.iloc[0][1])

        # Slaves average on timesteps
        #number_of_op_per_file = master_data.shape[0]
        #timesteps_slaves = get_timesteps(data[0:number_of_op_per_file], base_times[component], number_of_init_ts_to_ignore, number_of_end_ts_to_ignore, number_of_ts)
        #for i in range(1, num_files//10):
        #    timesteps_slaves += get_timesteps(data.iloc[i*number_of_op_per_file: (i+1)*number_of_op_per_file],
        #                                                       base_times[component], number_of_init_ts_to_ignore,
        #                                                       number_of_end_ts_to_ignore, number_of_ts)
        #timesteps_slaves /= (num_files//10)

        timesteps[component] = get_timesteps(master_data, base_times[component], number_of_init_ts_to_ignore,
                                             number_of_end_ts_to_ignore, number_of_ts)

        # Check that there is still data after removing the init and end timesteps
        if master_data.empty:
            print("Model", component, "has no data!")
            print("Check that the number of timesteps ignored (init and end) is not greater than the total number of "
                  "timesteps of the run for this component. ")
            continue

        # DataFrame to store the Fields. Rename cols
        fields_received = master_head[master_head['Field'] == 'RC']
        fields_sent = master_head[master_head['Field'] == 'SN']
        fields = pd.concat([fields_received, fields_sent])
        fields = fields.rename(index=str, columns={"Field": "Operation", "Order": "Field_id",
                                                   "Action": "Fields", "Time": "Destination"})
        fields['Field_id'] = pd.to_numeric(fields['Field_id'])

        number_of_files[component] = num_files
        model_names.append(component)
        fields.insert(0, "Origin", component, True)

        # Store the component data to main structures
        field_frames[component] = fields
        if not use_master_only:
            all_data_frames[component] = data
        master_data_frames[component] = master_data

    # Find the field interchanges between components. Stored in field_frames
    get_coupling_interchanges(field_frames, model_names)

    # Find the time spend in the coupling per field
    # Method:
    # Subtract the time before a coupling operation from the after value for a specific
    # operation type (interpo/MPI_*) and Field_id.\nDo this for all coupling timesteps
    # (all occurrences on the same file) and average the result (Res).
    # Compute the average of the result (Res) coming from all the
    # files of the same component

    for component in model_names:

        if use_master_only:
            data = master_data_frames[component].reset_index(drop=True)
        else:
            data = all_data_frames[component].reset_index(drop=True)

        fields_id = field_frames[component].Field_id.unique()

        field_data = []

        total_interp = 0.0
        total_mpi = 0.0

        # iterate for every field
        for field in fields_id:
            # Get data from a single field and store it on data_field.
            field_mk = data.Field == field
            data_field = data[field_mk]

            # Masks to filter mpi, interpolation, before and after operations
            is_interp = data_field.Action == 'interpo'
            is_mpi_put = data_field.Action == 'MPI_put'
            is_mpi_get = data_field.Action == 'MPI_get'
            is_before = data_field.Order == 'Before'
            interp_ini = data_field[is_interp & is_before]
            interp_end = data_field[is_interp & ~is_before]
            mpi_put_ini = data_field[is_mpi_put & is_before]
            mpi_put_end = data_field[is_mpi_put & ~is_before]
            mpi_get_ini = data_field[is_mpi_get & is_before]
            mpi_get_end = data_field[is_mpi_get & ~is_before]

            # Compute time spent, update totals and save to list field_data
            time_interp = (interp_end.Time.sum() - interp_ini.Time.sum()) / number_of_files[component]
            time_mpi_put = (mpi_put_end.Time.sum() - mpi_put_ini.Time.sum()) / number_of_files[component]
            time_mpi_get = (mpi_get_end.Time.sum() - mpi_get_ini.Time.sum()) / number_of_files[component]

            # Save results on field_data
            field_time = time_interp + time_mpi_get + time_mpi_put
            field_data.append((field, time_interp, time_mpi_put, time_mpi_get, field_time))

        # Create and save results to a DataFrame
        final_field_results[component] = pd.DataFrame(field_data, columns=["Field_id", "Interpolation", "MPI_put",
                                                                           "MPI_get", "Total"])

        total_interp = final_field_results[component].Interpolation.sum()
        total_mpi = final_field_results[component].MPI_put.sum() + final_field_results[component].MPI_get.sum()

    # Find dependencies between components
    get_component_dependencies(model_names, field_frames, final_field_results,
                               all_component_dependencies, total_dependencies)

    # Write to CSV
    write_results(model_names, field_frames, final_field_results, timesteps, all_component_dependencies, path_csv)

    # Create plots
    show_plots(model_names, final_field_results, timesteps, total_dependencies, number_ts_to_print, path_plots)

    # Check results
    check_results(model_names, master_data_frames, final_field_results, timesteps, base_times)

    print("Exiting main()")
    return 0


def prepare_dataframe(data_in):

    is_mpi_mk = data_in['Action'] == "MPI"
    is_mpi = data_in[is_mpi_mk].copy(deep=False)
    is_mpi['Action'] = is_mpi['Action'] + "_" + is_mpi['Time']
    is_mpi['Time'] = is_mpi['Extra']
    data_in.update(is_mpi)
    del data_in['Extra']
    data_in.Time = data_in.Time.astype(float)

    # Separate header from data
    is_head = data_in['Time'].isna()
    head = data_in[is_head]
    data = data_in[~is_head].copy()  # I use a full copy to avoid warning when changing column datatype
    # Field id is integer
    data.Field = data.Field.astype(int)
    data.reset_index(drop=True, inplace=True)
    return head, data


# Delete the first number_of_init_ts_to_ignore and last timesteps from data and master_data
# It is considered that all MPI processes do the same work during the process except for the master (rank 0) that
# can be different. Otherwise, it won't work.

def delete_irregular_ts(in_data, model_name, number_of_init_ts_to_ignore, number_of_end_ts_to_ignore, num_files):

    # TODO If the first_coupling_op is irregular the number of timesteps will be incorrect
    first_coupling_op = in_data.iloc[0]
    first_coupling_op_mk = (in_data.Field == first_coupling_op.Field) & \
                           (in_data.Order == first_coupling_op.Order) & \
                           (in_data.Action == first_coupling_op.Action)

    number_of_ts = (first_coupling_op_mk.sum() // num_files)

    if number_of_init_ts_to_ignore + number_of_end_ts_to_ignore > number_of_ts:
        print("Error! In component", model_name, ", the number of timesteps to ignore is greater "
                                                 "than the number of timesteps executed.")
        exit(0)

    # Get the indexes for the first coupling operation in each timestep (number of coupling op per ts can be irregular)
    idx_first_coupling_op = first_coupling_op_mk.index[first_coupling_op_mk]

    # Create a mask to filter the data
    number_of_coupling_op = in_data.shape[0] // num_files
    coupling_op_to_keep = pd.Series(False, index=['%i' % x for x in range(number_of_coupling_op)])

    # If no end ts to ignore, take data until the end
    if number_of_end_ts_to_ignore == 0:
        coupling_op_to_keep[idx_first_coupling_op[number_of_init_ts_to_ignore]:] = True
    else:
        coupling_op_to_keep[idx_first_coupling_op[number_of_init_ts_to_ignore]:
                            idx_first_coupling_op[-number_of_end_ts_to_ignore]] = True

    # All coupling timesteps must be regular
    coupling_op_to_keep = pd.concat([coupling_op_to_keep] * num_files)

    # Get the time of the last coupling operation ignored and use it as component base time
    base_time = in_data.iloc[idx_first_coupling_op[number_of_init_ts_to_ignore] - 1].Time

    # Keep only valid timesteps
    new_data = in_data.iloc[in_data.index[coupling_op_to_keep]]

    return new_data, number_of_ts, base_time


def get_timesteps(data, base_time, number_of_init_ts_to_ignore, number_of_end_ts_to_ignore, number_of_ts):

    first_coupling_op = data.iloc[0]
    first_coupling_op_mk = (data.Field == first_coupling_op.Field) & \
                           (data.Order == first_coupling_op.Order) & \
                           (data.Action == first_coupling_op.Action)

    last_coupling_op = data.iloc[-1]
    last_coupling_op_mk = (data.Field == last_coupling_op.Field) & \
                          (data.Order == last_coupling_op.Order) & \
                          (data.Action == last_coupling_op.Action)

    coupling_timesteps = data[last_coupling_op_mk].Time - data[first_coupling_op_mk].Time.values
    a = data[last_coupling_op_mk].Time
    a = a.shift(1)
    a.iloc[0] = base_time
    component_timesteps = data[first_coupling_op_mk].Time - a.values
    frame = {'Component_time': component_timesteps.values, 'Coupling_time': coupling_timesteps.values}

    # Create timesteps dataframe. Index used as timestep number identifier.
    timesteps = pd.DataFrame(frame, index=['%i' % idx for idx in range(number_of_init_ts_to_ignore,
                             number_of_ts - number_of_end_ts_to_ignore)])

    return timesteps


def get_timesteps_slaves(data, base_time, number_of_init_ts_to_ignore, number_of_end_ts_to_ignore, number_of_ts, num_files):

    first_coupling_op = data.iloc[0]
    first_coupling_op_mk = (data.Field == first_coupling_op.Field) & \
                           (data.Order == first_coupling_op.Order) & \
                           (data.Action == first_coupling_op.Action)

    last_coupling_op = data.iloc[-1]
    last_coupling_op_mk = (data.Field == last_coupling_op.Field) & \
                          (data.Order == last_coupling_op.Order) & \
                          (data.Action == last_coupling_op.Action)

    coupling_timesteps = data[last_coupling_op_mk].Time - data[first_coupling_op_mk].Time.values
    a = data[last_coupling_op_mk].Time
    a = a.shift(1)
    a.iloc[0] = base_time
    component_timesteps = data[first_coupling_op_mk].Time - a.values
    frame = {'Component_time': component_timesteps.values, 'Coupling_time': coupling_timesteps.values}

    # Create timesteps dataframe. Index used as timestep number identifier.
    timesteps_slaves = pd.DataFrame(frame, index=['%i' % idx for idx in range(number_of_init_ts_to_ignore,
                             number_of_ts - number_of_end_ts_to_ignore)])

    return timesteps_slaves

def get_coupling_interchanges(field_frames, model_names):
    fields_origin_destiny = pd.concat(field_frames)
    fields_origin_destiny = fields_origin_destiny.sort_values(by=['Field_id'])
    fields_origin_destiny = fields_origin_destiny.reset_index(drop=True)
    for i in range(0, fields_origin_destiny['Field_id'].max() * 2, 2):
        fields_origin_destiny.loc[i, 'Destination'] = fields_origin_destiny.loc[i + 1, 'Origin']
        fields_origin_destiny.loc[i + 1, 'Destination'] = fields_origin_destiny.loc[i, 'Origin']
    for name in model_names:
        model = field_frames[name].iloc[0]['Origin']
        model_mk = fields_origin_destiny['Origin'] == model
        field_frames[name] = fields_origin_destiny[model_mk]


def get_component_dependencies(model_names, field_frames, final_field_results, all_component_dependencies, total_dependencies):
    for component in model_names:
        other_components = [x for x in model_names if not x in component]
        frames = []
        total_value = {}
        for to_component in other_components:
            fields = field_frames[component][field_frames[component].Destination == to_component]
            fields_id = fields.Field_id
            df = final_field_results[component][final_field_results[component].Field_id.isin(fields_id)]
            mpi_put_time = df.MPI_put.sum()
            mpi_get_time = df.MPI_get.sum()
            interp_time = df.Interpolation.sum()
            total_time = mpi_put_time + mpi_get_time + interp_time
            print("Component %s has an overhead of %.3f seconds due to coupling with %s"
                  % (component, total_time, to_component))
            frame = {'Interpolation': interp_time, 'MPI_put': mpi_put_time, 'MPI_get': mpi_get_time}
            df2 = pd.DataFrame(frame, index=[to_component])
            frames.append(df2)
            total_value[to_component] = total_time
        all_component_dependencies[component] = pd.concat(frames)
        total_dependencies[component] = total_value
    print("\n")


def write_results(model_names, field_frames, final_field_results, timesteps, all_component_dependencies, path_csv):

    for component in model_names:
        file_out = path_csv + component + '.csv'

        # Write fields used by each component
        out_file = open(file_out, "w")
        out_file.write("Results for " + component + ":\n\n\n")
        out_file.write("Fields that the component uses during the coupling:\n\n")
        field_frames[component].to_csv(out_file, mode="a", index=False)
        out_file.write("\n-------------------------\n\n")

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
        out_file.write("timestep, computing time, coupling time\n")
        timesteps[component].to_csv(out_file, mode='a')
        out_file.write("\n-------------------------\n\n")

        # Write the component dependencies
        out_file.write(component + " dependencies: (in seconds)\n\n")
        all_component_dependencies[component].to_csv(out_file, mode='a')

        out_file.close()


def show_plots(model_names, data_fields, timesteps, total_dependencies, number_ts_to_print, path_plots):

    for component in model_names:
        # Total component/coupling time
        names = ['component_time', 'coupling_time']
        total_component_time = timesteps[component].Component_time.sum()
        total_coupling_time = timesteps[component].Coupling_time.sum()
        total_values = [total_component_time, total_coupling_time]
        fig1, ax1 = plt.subplots()
        fig1.set_figwidth(4)
        fig1.set_figheight(3)
        ax1.bar(names, total_values, width=0.5)
        ax1.set_ylabel('time (s)')
        ax1.set_title(component)
        fig1.savefig(path_plots + component + '.png')

        if number_ts_to_print != 0:
            if number_ts_to_print < 0:
                number_ts_to_print = timesteps[component].shape[0]
            else:
                number_ts_to_print = min(number_ts_to_print, timesteps[component].shape[0])

            data_to_print = timesteps[component].iloc[:number_ts_to_print, :]

            # Set plots width automatically depending on the number of timesteps to be printed
            plot_width = max(number_ts_to_print/5, 4.0)

            # Plot component timesteps
            fig2, ax2 = plt.subplots()
            fig2.set_figwidth(plot_width)
            fig2.set_figheight(3)
            data_to_print.plot(ax=ax2, kind='bar', y='Component_time', legend=False, title='Component_timesteps')
            ax2.set_ylabel("time (s)")
            fig2.savefig(path_plots + component + '_timesteps.png')

            # Plot coupling timesteps. Reuse previous Axes
            ax2.clear()
            data_to_print.plot(ax=ax2, kind='bar', y='Coupling_time', legend=False, title='Coupling_timesteps', color='r')
            plt.savefig(path_plots + component + '_coupling_steps.png')

        # Plot component dependencies
        ax1.clear()
        component_dependencies = total_dependencies[component]
        ax1.bar(*zip(*component_dependencies.items()), color='r')
        fig1.savefig(path_plots + component + '_dependencies.png')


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
print("Output in \"plots\" and \"csv_results\" directories")
print("Total time spent (s) : ", end - start)
