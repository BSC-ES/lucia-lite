import xarray as xr
import pandas as pd
import numpy as np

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