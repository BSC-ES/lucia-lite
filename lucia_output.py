import pandas as pd
import sys, glob, os

files_in = []
os.chdir(".")
for file in glob.glob("lucia.*.out"):
    files_in.append(file)

field_frames = []
data_frames = []
head_frames = []
send_frames = receive_frames = []

for file in files_in:

    full_data = pd.read_csv(file, names=["Balance", "Field", "Order", "Action", "Time"], delim_whitespace=True,
                            dtype={'Field': str, 'Order': str, 'Action': str, 'Time': float}, ).iloc[:, 1:]

    is_data = ~full_data['Time'].isna()

    # Separate header from data
    data = full_data[is_data]
    head = full_data[~is_data]

    # DataFrame to store the Fields. Rename cols
    fields_received = head[head['Field'] == 'RC'].drop_duplicates()
    fields_sended = head[head['Field'] == 'SN'].drop_duplicates()
    fields = pd.concat([fields_received, fields_sended])
    fields = fields.rename(index=str, columns={"Field": "Direction", "Order": "Field_id",
                                               "Action": "Fields", "Time": "Destination"})
    fields['Field_id'] = pd.to_numeric(fields['Field_id'])
    if fields.empty:    # We ignore IO servers (or components without any SN/RC field)
        continue
    model_name = head.iloc[1][1]
    fields.insert(0, "Origin", model_name, True)

    head_frames.append(head)
    field_frames.append(fields)
    data_frames.append(data)
    send_frames.append(fields_sended)
    receive_frames.append(fields_received)


# Let's find the field interchanges between components
df = pd.concat(field_frames)
df = df.sort_values(by=['Field_id'])
df = df.reset_index()
for i in range(0, int(df['Field_id'].max())*2, 2):
    df.loc[i, 'Destination'] = df.loc[i+1, 'Origin']
    df.loc[i+1, 'Destination'] = df.loc[i, 'Origin']

for idx, data in enumerate(data_frames):

    first_coupling_op = data[0]
    last_coupling_op = data[2]

    model_name = head_frames[idx].iloc[1][1]
    tmp = head_frames[idx].Order.value_counts()
    num_files = tmp[model_name]
    num_fields = len(field_frames[idx].index)
    fields_id = field_frames[idx].Field_id.unique()

    file_out = model_name + '.csv'

    field_data = []

    time_interp = time_MPI = 0.0
    total_interp = total_MPI = 0.0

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
        start_step = dataf[dataf.duplicated([])]

        # Compute time spent, update totals and save to list field_data
        time_interp = (interp_end['Time'].sum() - interp_ini['Time'].sum()) / num_files
        time_MPI = (MPI_end['Time'].sum() - MPI_ini['Time'].sum()) / num_files
        total_interp += time_interp   # Total model time on interpolation
        total_MPI += time_MPI   # Total model time on MPI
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
