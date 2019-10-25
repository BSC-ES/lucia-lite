import pandas as pd
import sys

file_in = str(sys.argv[1])

full_data = pd.read_csv(file_in, names=["Balance", "Field", "Order", "Action", "Time"], delim_whitespace=True).iloc[:, 1:]

time_interp = time_MPI = 0.0

is_data = ~full_data['Time'].isna()

# Separate header from data
data = full_data[is_data]
head = full_data[~is_data]

num_fields = head.iloc[-1][1]
num_fields = int(num_fields)

model = head.loc[[1]]['Order']
tmp = head.Order.value_counts()
num_files = int(tmp[model].values)
file_out = str(model.iloc[0]) + '.csv'

# DataFrame to store the Fields. Rename cols
fields = head.iloc[2:num_fields+1]
fields = fields.rename(index=str, columns={"Field": "Direction", "Order": "Field_id", "Action": "Fields"})

field_data = []
total_interp = 0
total_MPI = 0


# iterate for every field
for field_id in range(1, num_fields+1):
    # Throw data from different fields
    field_mk = data['Field'].astype(int) == field_id
    dataf = data[field_mk]

    # Masks to filter
    is_interp = dataf['Action'] == 'interpo'
    is_before = dataf['Order'] == 'Before'
    interp_ini = dataf[is_interp & is_before]
    interp_end = dataf[is_interp & ~is_before]
    MPI_ini = dataf[~is_interp & is_before]
    MPI_end = dataf[~is_interp & ~is_before]

    # Compute time spent, update totals and save to list field_data
    time_interp = (interp_end['Time'].sum() - interp_ini['Time'].sum()) / num_files
    time_MPI = (MPI_end['Time'].sum() - MPI_ini['Time'].sum()) / num_files
    total_interp += time_interp
    total_MPI += time_MPI
    field_data.append((time_interp, time_MPI, time_MPI+time_interp))

total_data = [[total_interp, total_MPI, total_interp+total_MPI]]

# Create and save results to a DataFrame
df = pd.DataFrame(field_data, columns=["Interpolation", "MPI", "Total"], index=['Field %d' % x for x in range(1, num_fields+1)])
total = pd.DataFrame(total_data, columns=["Interpolation", "MPI", "Total"], index=["Sum"])

final = df.append(total)

# Write to CSV
outF = open(file_out, "w")
outF.write("Results for ")
outF.write(model.iloc[0])
outF.write(":\n\n")
outF.close()
fields.to_csv(file_out, mode="a", encoding='utf-8', sep=' ', index=False)
outF = open(file_out, "a")
outF.write("\n-------------------------\n\n")
outF.close()
final.to_csv(file_out, mode='a', encoding='utf-8', sep=' ')
