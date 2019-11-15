import pandas as pd
import matplotlib.pyplot as plt
import numpy as np
import glob, os, csv, time


def main():
    data_path = "./../data/IFS_NEMO/"
    path_csv = './csv_results/'
    path_plots = './plots/'

    ONLY_USE_MASTER = True

    # Specify the number of timesteps to be shown in the plots. Long runs can make plots illegible otherwise.
    number_ts_to_print = 64

    # Create directories where outputs will be stored. Skip if already exist.
    os.makedirs(path_csv, exist_ok=True)
    os.makedirs(path_plots, exist_ok=True)

    number_of_components = len(glob.glob(data_path + "lucia.??.000000"))

    field_frames = {}
    head_frames = []
    all_data_frames = {}
    master_data_frames = {}
    send_frames = []
    receive_frames = []
    timesteps = {}
    master_proc = []
    model_names = []
    number_of_files = {}
    base_times = {}

    for component in range(1, number_of_components + 1):
        li = []
        num_files = 0
        component_number = f"{component:02d}"
        # Save a copy of the master process of each component in a separate dataframe
        master_file_name = data_path + 'lucia.' + component_number + '.000000'
        master_df = pd.read_csv(master_file_name,
                                names=["Balance", "Field", "Order", "Action", "Time", "Extra"],
                                delim_whitespace=True,
                                dtype={'Field': str, 'Order': str, 'Action': str,
                                       'Time': str, 'Extra': float}).iloc[:, 1:]
        input_files = glob.glob(data_path + "lucia." + component_number + ".*")
        for file in input_files:
            df = pd.read_csv(file,
                             names=["Balance", "Field", "Order", "Action", "Time", "Extra"],
                             delim_whitespace=True,
                             dtype={'Field': str, 'Order': str, 'Action': str,
                                    'Time': str, 'Extra': float}).iloc[:, 1:]
            li.append(df)
            num_files += 1
        full_data = pd.concat(li, axis=0, ignore_index=True)

        # Remove blank spaces and join MPI get and MPI put cols
        prepare_dataframe(full_data)
        prepare_dataframe(master_df)

        master_proc.append(master_df)

        # Separate header from data
        is_head = full_data['Time'].isna()
        head = full_data[is_head]
        data = full_data[~is_head].copy()  # I use a full copy to avoid warning when changing column datatype
        # Field id is integer
        data.Field = data.Field.astype(int)

        # Same for the master process
        is_head_master = master_proc[component - 1]['Time'].isna()
        master_head = master_proc[component - 1][is_head_master]
        master_data = master_proc[component - 1][~is_head_master].copy()  # I use a full copy to avoid warning when \
        # changing column datatype
        # Field id is integer
        master_data.Field = master_data.Field.astype(int)

        # DataFrame to store the Fields. Rename cols
        fields_received = master_head[master_head['Field'] == 'RC']
        fields_sended = master_head[master_head['Field'] == 'SN']
        fields = pd.concat([fields_received, fields_sended])
        fields = fields.rename(index=str, columns={"Field": "Operation", "Order": "Field_id",
                                                   "Action": "Fields", "Time": "Destination"})
        fields['Field_id'] = pd.to_numeric(fields['Field_id'])

        # We ignore IO servers (or components without any SN/RC field)
        if fields.empty:
            continue

        model_name = head.iloc[1][1]
        number_of_files[model_name] = num_files
        model_names.append(model_name)
        fields.insert(0, "Origin", model_name, True)

        base_times[model_name] = float(head.iloc[0][1])

        head_frames.append(master_head)
        field_frames[model_name] = fields
        all_data_frames[model_name] = data
        master_data_frames[model_name] = master_data
        send_frames.append(fields_sended)
        receive_frames.append(fields_received)

    # Lets find the field interchanges between components
    field_frames = get_coupling_interchanges(field_frames, model_names)

    for model_name in model_names:

        if ONLY_USE_MASTER:
            data = master_data_frames[model_name]
            number_of_files[model_name] = 1
        else:
            data = all_data_frames[model_name]

        # Find time step and coupling length by step using only master process (rank 0)
        timesteps[model_name] = get_timesteps(master_data_frames[model_name], base_times[model_name])

        fields_id = field_frames[model_name].Field_id.unique()

        file_out = path_csv + model_name + '.csv'

        field_data = []

        total_interp = 0.0
        total_mpi = 0.0

        # iterate for every field
        for field in fields_id:
            # Get data from a single field and store it on data_field.
            field_mk = data['Field'] == field
            data_field = data[field_mk]

            # Masks to filter mpi, interpolation, before and after operations
            is_interp = data_field['Action'] == 'interpo'
            is_before = data_field['Order'] == 'Before'
            interp_ini = data_field[is_interp & is_before]
            interp_end = data_field[is_interp & ~is_before]
            mpi_ini = data_field[~is_interp & is_before]
            mpi_end = data_field[~is_interp & ~is_before]

            # Compute time spent, update totals and save to list field_data
            time_interp = (interp_end['Time'].sum() - interp_ini['Time'].sum()) / number_of_files[model_name]
            time_mpi = (mpi_end['Time'].sum() - mpi_ini['Time'].sum()) / number_of_files[model_name]

            # Save results on field_data
            field_time = time_interp + time_mpi
            field_data.append((time_interp, time_mpi, field_time))

            # Update the totals
            total_interp += time_interp
            total_mpi += time_mpi

        # Store the totals
        total_component_coupling = total_interp + total_mpi
        total_data = [[total_interp, total_mpi, total_component_coupling]]

        # Create and save results to a DataFrame
        df = pd.DataFrame(field_data, columns=["Interpolation", "MPI", "Total"],
                          index=['Field_%d' % x for x in fields_id])
        total = pd.DataFrame(total_data, columns=["Interpolation", "MPI", "Total"], index=["Fields_sum"])

        # Concat the totals to the results
        final = df.append(total)

        # Check results
        get_internal_oasis_time(model_name, master_data_frames[model_name],
                                total_component_coupling, timesteps[model_name])

        # Write to CSV
        write_results(file_out, model_name, final, field_frames, timesteps)

        # Create plots
        show_plots(model_name, final, timesteps[model_name], number_ts_to_print, path_plots)
    return 0


def prepare_dataframe(data):
    is_mpi_mk = data['Action'] == "MPI"
    is_mpi = data[is_mpi_mk].copy(deep=False)
    is_mpi['Action'] = is_mpi['Action'] + "_" + is_mpi['Time']
    is_mpi['Time'] = is_mpi['Extra']
    data.update(is_mpi)
    del data['Extra']
    data.Time = data.Time.astype(float)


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
    return field_frames


def show_plots(model_name, data_fields, data_ts, number_ts_to_print, path_plots):
    # Total component/coupling time
    names = ['component_time', 'coupling_time']
    total_values = [data_ts[-1][1], data_ts[-1][2]]
    plt.bar(names, total_values, width=0.5)
    plt.ylabel('time (s)')
    plt.title(model_name)
    plt.savefig(path_plots + model_name + '.png')

    # Set plots width automatically depending on the number of timesteps to be printed
    plot_width = number_ts_to_print / 5

    # Component time step
    data_ts = np.array(data_ts)  # As numpy array
    data_ts = np.delete(data_ts, -1, 0)  # Remove total value
    ts = data_ts[1:number_ts_to_print, 0]
    ts_time = data_ts[1:number_ts_to_print, 1]
    plt.figure(figsize=(plot_width, 3))
    plt.bar(ts, ts_time, width=0.1)
    plt.title(model_name + " timesteps")
    plt.ylabel('time (s)')
    plt.savefig(path_plots + model_name + '_timesteps.png')

    # Component coupling step
    ts_coupling = data_ts[1:number_ts_to_print, 2]
    ts = data_ts[1:number_ts_to_print, 0]
    plt.figure(figsize=(plot_width, 3))
    plt.bar(ts, ts_coupling, width=0.1)
    plt.title(model_name + " coupling time by step")
    plt.ylabel('time (s)')
    plt.savefig(path_plots + model_name + '_coupling_steps.png')


def get_internal_oasis_time(model_name, data, total_fields_time, timesteps):
    out_oasis = 0.0
    in_oasis = 0.0
    prev = data.iloc[0][:]
    for i in range(1, data.shape[0]):
        actual = data.iloc[i][:]
        if (prev.Order == "After") & (actual.Order == "Before"):
            out_oasis += actual.Time - prev.Time
        else:
            in_oasis += actual.Time - prev.Time
        prev = actual
    tmp = out_oasis - timesteps[-1][1]
    print(model_name, "total time out of Oasis (this includes component_ts) =", out_oasis)
    print("Total time inside Oasis (this includes coupling_ts) =", in_oasis)
    print("Total time out of Oasis - total_component_ts == total_coupling_ts - total_fields_time")
    print(tmp, " == ", timesteps[-1][2] - total_fields_time, "\n")


def get_timesteps(data, base_time):
    first_coupling_op = data.iloc[0][:]
    prev_last_coupling_op = pd.Series(['', '', '', base_time], index=['Field', 'Order', 'Action', 'Time'])
    coupling_time = []
    timestep_number = 0
    total_component_step = 0.0
    total_component_oasis = 0.0
    for i in range(1, data.shape[0]):
        if (first_coupling_op.Field == data.iloc[i].Field) & \
                (first_coupling_op.Order == data.iloc[i].Order) & \
                (first_coupling_op.Action == data.iloc[i].Action):

            last_coupling_op = data.iloc[i - 1][:]
            next_coupling_start = data.iloc[i][:]

            timestep_computation = first_coupling_op.Time - prev_last_coupling_op.Time
            timestep_coupling = last_coupling_op.Time - first_coupling_op.Time

            coupling_time.append([timestep_number, timestep_computation, timestep_coupling])
            total_component_step += timestep_computation
            total_component_oasis += timestep_coupling

            # Update variables
            first_coupling_op = next_coupling_start
            prev_last_coupling_op = last_coupling_op
            timestep_number += 1

    coupling_time.append([int(-1), total_component_step, total_component_oasis])
    return coupling_time


def write_results(file_out, model_name, final, field_frames, timesteps):
    out_file = open(file_out, "w")
    out_file.write("Results for " + model_name + ":\n\n\n")
    out_file.write("Fields that the component uses during the coupling:\n\n")
    field_frames[model_name].to_csv(out_file, mode="a", index=False)
    out_file.write("\n-------------------------\n\n")
    out_file.write("Time in interpolation or MPI per Field:\n\n")
    out_file.write("The value is computed as follows:\n"
                   "Subtract the time before a coupling operation from the after value for a specific "
                   "operation type (interpo/MPI_*) and Field_id.\nDo this for all coupling timesteps"
                   "(all occurrences on the same file) and average the result (Res).\n"
                   "Compute the average of the result (Res) coming from all the "
                   "files of the same component.\n\n")
    final.to_csv(out_file, mode='a')
    out_file.write("\n-------------------------\n\n")
    out_file.write("Timesteps:\n\n")
    out_file.write("The value is computed as follows:\n"
                   "Only the Master process ( MPI_rank == 0 ) of each component is used to give this information\n"
                   "coupling_step_start = Time of the first coupling event (of any Field) in a specific timestep\n"
                   "coupling_step_end = Time of the last coupling event in the same timestep\n"
                   "coupling_step = coupling_step_end - coupling_step_start\n"
                   "component_timestep(ts) = coupling_step_start(ts) - coupling_step_end(ts-1)\n"
                   "Therefore, component_time of timestep 0 can not be computed but considered as init part.\n\n")
    out_file.write("timestep, computing time, coupling time\n")
    writer = csv.writer(out_file)
    writer.writerows(timesteps[model_name])
    out_file.close()


# Run
start = time.time()
main()
end = time.time()
print("Output in \"plots\" and \"csv_results\" directories")
print("Total time spent (s) : ", end - start)
