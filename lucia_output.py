import pandas as pd
import matplotlib.pyplot as plt
import numpy as np
import sys, glob, os, csv, time, fileinput

def main():

    os.chdir(".")
    data_path = "./../data/test_data/"

    number_of_components = len(glob.glob(data_path + "lucia.??.000000"))

    # Substitute MPI_by MPI_ on all files to read with pandas
    #prepare_files(data_path)

    field_frames = []
    head_frames = []
    all_data_frames = []
    master_data_frames = []
    send_frames = []
    receive_frames = []
    timesteps = []
    master_proc = []

    for component in range(1, number_of_components + 1):
        li = []
        component_number = f"{component:02d}"
        # Save a copy of the master process of each component in a separate dataframe
        master_file_name = data_path + 'lucia.' + component_number + '.000000'
        df = pd.read_csv(master_file_name, names=["Balance", "Field", "Order", "Action", "Time", "Extra"], delim_whitespace=True, dtype={'Field': str, 'Order': str, 'Action': str, 'Time': str, 'Extra': float}, ).iloc[:, 1:]
        prepare_dataframe(df)
        master_proc.append(df)
        input_files = glob.glob(data_path + "lucia." + component_number + ".*")
        for file in input_files:
            df = pd.read_csv(file, names=["Balance", "Field", "Order", "Action", "Time", "Extra"], delim_whitespace=True,
                                    dtype={'Field': str, 'Order': str, 'Action': str, 'Time': str, 'Extra': float}, ).iloc[:, 1:]
            li.append(df)
        full_data = pd.concat(li, axis=0, ignore_index=True)
        prepare_dataframe(full_data)


        # Separate header from data
        is_head = full_data['Time'].isna()
        head = full_data[is_head]
        data = full_data[~is_head]

        # Same for the master process
        is_head_master = master_proc[component-1]['Time'].isna()
        master_head = master_proc[component-1][is_head_master]
        master_data = master_proc[component - 1][~is_head_master]

        # DataFrame to store the Fields. Rename cols
        fields_received = master_head[master_head['Field'] == 'RC']
        fields_sended = master_head[master_head['Field'] == 'SN']
        fields = pd.concat([fields_received, fields_sended])
        fields = fields.rename(index=str, columns={"Field": "Direction", "Order": "Field_id",
                                                   "Action": "Fields", "Time": "Destination"})
        fields['Field_id'] = pd.to_numeric(fields['Field_id'])
        if fields.empty:  # We ignore IO servers (or components without any SN/RC field)
            continue

        model_name = head.iloc[1][1]
        fields.insert(0, "Origin", model_name, True)

        head_frames.append(master_head)
        field_frames.append(fields)
        all_data_frames.append(data)
        master_data_frames.append(master_data)
        send_frames.append(fields_sended)
        receive_frames.append(fields_received)


    # Let's find the field interchanges between components
    fields_origen_destiny = pd.concat(field_frames)
    fields_origen_destiny = fields_origen_destiny.sort_values(by=['Field_id'])
    fields_origen_destiny = fields_origen_destiny.reset_index(drop=True)
    for i in range(0, int(fields_origen_destiny['Field_id'].max())*2, 2):
        fields_origen_destiny.loc[i, 'Destination'] = fields_origen_destiny.loc[i+1, 'Origin']
        fields_origen_destiny.loc[i+1, 'Destination'] = fields_origen_destiny.loc[i, 'Origin']
    for i in range(len(field_frames)):
        model = field_frames[i].iloc[0]['Origin']
        model_mk = fields_origen_destiny['Origin'] == model
        field_frames[i] = fields_origen_destiny[model_mk]
    for idx, data in enumerate(all_data_frames):

        model_name = head_frames[idx].iloc[1][1]

        timesteps.insert(idx, get_timesteps(master_data_frames[idx-1]))

        tmp = head_frames[idx].Order.value_counts()
        num_files = tmp[model_name]
        num_fields = len(field_frames[idx].index)
        fields_id = field_frames[idx].Field_id.unique()

        file_out = model_name + '.csv'

        field_data = []

        time_interp = 0.0
        time_MPI = 0.0
        total_interp = 0.0
        total_MPI = 0.0

        # iterate for every field
        for field_num in range(num_fields):
            # Throw data from different fields. Access the corresponding field dataframe and get the field_id from
            # the corresponding column (Field_id) and row (for loop field_id)
            field_id = int(field_frames[idx].iloc[field_num]['Field_id'])
            field_mk = data['Field'].astype(int) == field_id
            dataf = data[field_mk]

            # Masks to filter mpi, interpolation, before and after
            is_interp = dataf['Action'] == 'interpo'
            is_mpi_get = dataf['Action'] == 'MPI_get'
            is_before = dataf['Order'] == 'Before'
            interp_ini = dataf[is_interp & is_before]
            interp_end = dataf[is_interp & ~is_before]
            MPI_ini = dataf[is_mpi_get & is_before]
            MPI_end = dataf[is_mpi_get & ~is_before]

            # Compute time spent, update totals and save to list field_data
            time_interp = (interp_end['Time'].sum() - interp_ini['Time'].sum()) / num_files
            time_MPI = (MPI_end['Time'].sum() - MPI_ini['Time'].sum()) / num_files
            total_interp += time_interp   # Total model time on interpolation
            total_MPI += time_MPI  # Total model time on MPI
            field_data.append((time_interp, time_MPI, time_MPI+time_interp))

        total_data = [[total_interp, total_MPI, total_interp+total_MPI]]

        # Create and save results to a DataFrame
        df = pd.DataFrame(field_data, columns=["Interpolation", "MPI", "Total"],
                          index=['Field %d' % x for x in fields_id])
        total = pd.DataFrame(total_data, columns=["Interpolation", "MPI", "Total"], index=["Sum"])

        final = df.append(total)

        # Write to CSV
        outF = open(file_out, "w")
        outF.write("Results for ")
        outF.write(model_name)
        outF.write(":\n\n")
        outF.close()
        field_frames[idx].to_csv(file_out, mode="a", encoding='utf-8', sep=' ', index=False)
        outF = open(file_out, "a")
        outF.write("\n-------------------------\n\n")
        outF.close()
        final.to_csv(file_out, mode='a', encoding='utf-8', sep=' ')
        with open(file_out, mode='a', encoding='utf-8') as writeFile:
            writeFile.write("\n-------------------------\n\n")
            writeFile.write("\nTimesteps:\n")
            writeFile.write("(timestep, computing time, coupling time)\n")
            writer = csv.writer(writeFile)
            writer.writerows(timesteps[idx])
        outF.close()
        writeFile.close()
        showplots(model_name, final, timesteps[idx])
    return 0


def prepare_files(path_to_data):
    input_files = glob.glob(path_to_data + 'lucia.??.*')
    print("Reading " + str(len(input_files)) + " files")

    for file in input_files:
        for line in fileinput.input(file, inplace=True):
            print(line.replace("MPI ", "MPI_"))


def prepare_dataframe(data):
    is_MPI_mk = data['Action'] == "MPI"
    is_MPI = data[is_MPI_mk].copy(deep=False)
    is_MPI['Action'] = is_MPI['Action'] + "_" + is_MPI['Time']
    is_MPI['Time'] = is_MPI['Extra']
    data.update(is_MPI)
    del data['Extra']
    data.Time = data.Time.astype(float)

def showplots(model_name, data_fields, data_ts):
    # Total component/coupling time
    names = ['component_time', 'coupling_time']
    total_values = [data_ts[-1][1], data_ts[-1][2]]
    plt.bar(names, total_values, width=0.5)
    plt.ylabel('time (s)')
    plt.title(model_name)
    plt.show()

    # Component time step
    data_ts = np.array(data_ts)
    data_ts = np.delete(data_ts, -1, 0)
    ts = data_ts[1:32, 0].astype(float)
    ts_time = data_ts[1:32, 1].astype(float)
    plt.bar(ts, ts_time, width=0.1)
    plt.title(model_name + " timesteps")
    plt.ylabel('time (s)')
    plt.show()

def get_timesteps(data):
    first_coupling_op = data.iloc[0][:]
    coupling_time = []
    timestep_number = 0
    total_component_step = total_component_oasis = 0.0
    for i in range(1, data.shape[0]):
        a = first_coupling_op[0:data.shape[1]-1]
        b = data.iloc[i][0:data.shape[1]-1]
        if a.equals(b):
            last_coupling_op = data.iloc[i-1][:]
            timestep_coupling = last_coupling_op['Time'] - first_coupling_op['Time']
            next_coupling_start = data.iloc[i][:]
            timestep_computation = next_coupling_start['Time'] - last_coupling_op['Time']
            if timestep_number == 0:    # The first ts is giving strange results
                timestep_computation = timestep_coupling = 0
            coupling_time.append([timestep_number, timestep_computation, timestep_coupling])
            total_component_step += timestep_computation
            total_component_oasis += timestep_coupling
            timestep_number += 1
            first_coupling_op = next_coupling_start
    coupling_time.append(['Total', total_component_step, total_component_oasis])
    return coupling_time

start = time.time()
main()
end = time.time()
print("Total time = ", end - start)