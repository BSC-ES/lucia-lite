import pandas as pd
import matplotlib.pyplot as plt
import numpy as np
import glob, os, csv, time


def main():
    data_path = "./../data/IFS_TM5_NEMO/"
    path_csv = './csv_results/'
    path_plots = './plots/'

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

    for component in range(1, number_of_components + 1):
        li = []
        num_files = 0
        component_number = f"{component:02d}"
        # Save a copy of the master process of each component in a separate dataframe
        master_file_name = data_path + 'lucia.' + component_number + '.000000'
        df = pd.read_csv(master_file_name,
                         names=["Balance", "Field", "Order", "Action", "Time", "Extra"],
                         delim_whitespace=True,
                         dtype={'Field': str, 'Order': str, 'Action': str, 'Time': str, 'Extra': float}).iloc[:, 1:]
        input_files = glob.glob(data_path + "lucia." + component_number + ".*")
        for file in input_files:
            df = pd.read_csv(file,
                             names=["Balance", "Field", "Order", "Action", "Time", "Extra"],
                             delim_whitespace=True,
                             dtype={'Field': str, 'Order': str, 'Action': str, 'Time': str, 'Extra': float}).iloc[:, 1:]
            li.append(df)
            num_files += 1
        full_data = pd.concat(li, axis=0, ignore_index=True)

        # Remove blank spaces and join MPI get and MPI put cols
        prepare_dataframe(full_data)
        prepare_dataframe(df)

        master_proc.append(df)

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

        head_frames.append(master_head)
        field_frames[model_name] = fields
        all_data_frames[model_name] = data
        master_data_frames[model_name] = master_data
        send_frames.append(fields_sended)
        receive_frames.append(fields_received)

    # Lets find the field interchanges between components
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
    for model_name in model_names:

        data = all_data_frames[model_name]

        # Find time step and coupling length by step using only master process (rank 0)
        timesteps[model_name] = get_timesteps(master_data_frames[model_name])

        num_fields = len(field_frames[model_name].index)
        fields_id = field_frames[model_name].Field_id.unique()

        file_out = path_csv + model_name + '.csv'

        field_data = []

        total_interp = 0.0
        total_mpi = 0.0

        # iterate for every field
        for field_num in range(num_fields):
            # Throw data from different fields. Access the corresponding field dataframe and get the field_id from
            # the corresponding column (Field_id) and row (for loop field_id)
            field_id = field_frames[model_name].iloc[field_num]['Field_id']
            field_mk = data['Field'] == field_id
            data_field = data[field_mk]

            # Masks to filter mpi, interpolation, before and after
            is_interp = data_field['Action'] == 'interpo'
            is_before = data_field['Order'] == 'Before'
            interp_ini = data_field[is_interp & is_before]
            interp_end = data_field[is_interp & ~is_before]
            mpi_ini = data_field[~is_interp & is_before]
            mpi_end = data_field[~is_interp & ~is_before]

            # Compute time spent, update totals and save to list field_data
            time_interp = (interp_end['Time'].sum() - interp_ini['Time'].sum()) / number_of_files[model_name]
            time_mpi = (mpi_end['Time'].sum() - mpi_ini['Time'].sum()) / number_of_files[model_name]
            total_interp += time_interp  # Total model time on interpolation
            total_mpi += time_mpi  # Total model time on MPI
            field_data.append((time_interp, time_mpi, time_mpi + time_interp))

        total_data = [[total_interp, total_mpi, total_interp + total_mpi]]

        # Create and save results to a DataFrame
        df = pd.DataFrame(field_data, columns=["Interpolation", "MPI", "Total"],
                          index=['Field_%d' % x for x in fields_id])
        total = pd.DataFrame(total_data, columns=["Interpolation", "MPI", "Total"], index=["Fields_sum"])

        final = df.append(total)

        # Write to CSV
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
                       "Compute the average of the result (Res) comming from all the "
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

        # Create plots
        show_plots(model_name, final, timesteps[model_name], number_ts_to_print , path_plots)
    return 0


def prepare_dataframe(data):
    is_mpi_mk = data['Action'] == "MPI"
    is_mpi = data[is_mpi_mk].copy(deep=False)
    is_mpi['Action'] = is_mpi['Action'] + "_" + is_mpi['Time']
    is_mpi['Time'] = is_mpi['Extra']
    data.update(is_mpi)
    del data['Extra']
    data.Time = data.Time.astype(float)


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


def get_timesteps(data):
    first_coupling_op = data.iloc[0][:]
    coupling_time = []
    timestep_number = 0
    total_component_step = total_component_oasis = 0.0
    for i in range(1, data.shape[0]):
        a = first_coupling_op[0:data.shape[1] - 1]
        b = data.iloc[i][0:data.shape[1] - 1]
        if a.equals(b):
            last_coupling_op = data.iloc[i - 1][:]
            timestep_coupling = last_coupling_op['Time'] - first_coupling_op['Time']
            next_coupling_start = data.iloc[i][:]
            timestep_computation = next_coupling_start['Time'] - last_coupling_op['Time']
            if timestep_number == 0:  # The first ts is giving strange results
                timestep_computation = timestep_coupling = 0
            coupling_time.append([timestep_number, timestep_computation, timestep_coupling])
            total_component_step += timestep_computation
            total_component_oasis += timestep_coupling
            timestep_number += 1
            first_coupling_op = next_coupling_start
    coupling_time.append([int(-1), total_component_step, total_component_oasis])
    return coupling_time


# Run
start = time.time()
main()
end = time.time()
print("Output in \"plots\" and \"csv_results\" directories")
print("Total time spent (s) : ", end - start)
