# This file is part of Auto LB Workflow.
#
# Auto LB Workflow is free software: you can redistribute it and/or modify
# it under the terms of the GNU General Public License as published by
# the Free Software Foundation, either version 3 of the License, or
# (at your option) any later version.
#
# Auto LB Workflow is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE. See the
# GNU General Public License for more details.
#
# You should have received a copy of the GNU General Public License
# along with Auto LB Workflow. If not, see <http://www.gnu.org/licenses/>.


import os.path
import sys
import pandas as pd
import numpy as np
import matplotlib.pyplot as plt
import matplotlib.patches as patches
import math
from component_class import Component


# Attach a text label above each bar displaying its height.
def autolabelf(rects, ax):
    for rect in rects:
        height = round(float(rect.get_height()), 2)
        ax.annotate('{}'.format(height),
                    xy=(rect.get_x() + rect.get_width() / 2, height),
                    xytext=(0, 3),  # 3 points vertical offset
                    textcoords="offset points",
                    ha='center', va='bottom')


class Simulation:
    def __init__(self, config, args):
        self.config = config
        self.args = args
        self.standalone_components = []
        self.coupled_components = []
        self.number_coupled_components = None
        self.coupled_component_names = []
        self.total_nprocs = None
        self.first_ts_id = None
        self.last_ts_id = None
        self.number_cpl_ts = None
        self.all_possible_ts = []
        self.ts_ids_to_study = None

        # Performance metrics
        self.coupled_execution_time = None
        self.coupled_execution_cost = None
        self.simulation_length = None
        self.sypd = None
        self.chsy = None
        self.coupling_cost = None

        # Plots
        self.plots_color_map = {
            'Component': 'C0',
            'Interpo': 'C2',
            'Interpolation': 'C2',
            'Waiting': 'C1',
            'Sending': 'C8'
        }

    # Call the read methods for each component. Append the component to the list of components if not ignored
    def read_all_components(self):
        # Read data from each component
        for component_number in range(1, self.config.number_of_components + 1):
            component = Component(component_number, self.config, self.args)
            component.read_data()
            is_ignored = component.name in self.config.components_to_ignore
            is_not_coupled = component.fields.empty

            # Check if the component should be ignored and append it to the list
            if not is_ignored:
                if is_not_coupled:
                    print("Component %s is not coupled." % component.name)
                    self.standalone_components.append(component)
                else:
                    self.coupled_components.append(component)
            else:
                print("Component %s is ignored." % component.name)

        # Get the number of components and their names
        self.number_coupled_components = len(self.coupled_components)
        self.coupled_component_names = [component.name for component in self.coupled_components]
                    
    # The component that communicates more frequently with OASIS is used to check that parameters ignore_init_ts and
    # ignore_end_ts are valid. Then, the first and last coupling steps IDs, and the timestep_ids_to_study of the coupled
    # execution are calculated
    def get_ts_info(self):
        # The number of timesteps of the Simulation is set to the maximum number of timesteps of all components
        most_frequent_coupled_component = max(self.coupled_components, key=lambda c: c.number_ts)
        if most_frequent_coupled_component.number_ts <= (self.config.ignore_init_ts + self.config.ignore_end_ts):
            sys.exit(
                "\nERROR: more coupling steps to ignore than simulated! Check ignore_init_ts and ignore_end_ts values.")
        # Check if the number of coupling steps to analyze is greater than the number of coupling steps executed after
        # ignoring the first and last coupling steps
        if self.config.num_ts_print > most_frequent_coupled_component.number_ts - (
                self.config.ignore_init_ts + self.config.ignore_end_ts):
            sys.exit("\nERROR: More coupling steps to analyze than the ones executed. Try reducing 'num_ts_print'.")

        # Get first and last timestep ids to be analyzed
        self.first_ts_id = most_frequent_coupled_component.ts_ids[self.config.ignore_init_ts]
        self.last_ts_id = most_frequent_coupled_component.ts_ids[-(self.config.ignore_end_ts + 1)]

        # Print the component name, number of timesteps, and the first and last coupling steps to be analyzed
        print("The max number of coupling steps executed is %d by component %s."
              % (most_frequent_coupled_component.number_ts, most_frequent_coupled_component.name))
        print("Only coupling steps between %d and %d (%s , %s) are taken into account for the study. "
              % (self.first_ts_id, self.last_ts_id, pd.to_timedelta(self.first_ts_id, unit='s'),
                 pd.to_timedelta(self.last_ts_id, unit='s')))

        # Delete the first and last coupling steps of the execution from all components
        [component.delete_init_end_ts(self.first_ts_id, self.last_ts_id) for component in
         self.coupled_components]

        # Get number of coupling steps executed (using the Master process) and the coupling step IDS that will be
        # studied in detail
        for component in self.coupled_components:
            valid_ts = component.ts_ids[(component.ts_ids >= self.first_ts_id) & (component.ts_ids <= self.last_ts_id)]
            component.number_cpl_ts = len(valid_ts)
            self.all_possible_ts = list(set(self.all_possible_ts) | set(valid_ts))
        self.all_possible_ts.sort()
        self.ts_ids_to_study = self.all_possible_ts[:self.config.num_ts_print]
        self.number_cpl_ts = len(self.all_possible_ts)

    def get_performance_metrics(self):
        # Get the first and last event times of the coupled execution
        min_event_strt = min([component.data.timer_strt.min() for component in self.coupled_components])
        max_event_stop = max([component.data.timer_stop.max() for component in self.coupled_components])
        self.coupled_execution_time = max_event_stop - min_event_strt

        # Get the first and last coupling steps executed over all components
        first_ts_id = min([component.ts_ids[0] for component in self.coupled_components])
        last_ts_id = max([component.ts_ids[-1] for component in self.coupled_components])
        self.simulation_length = last_ts_id - first_ts_id

        # Get the total number of processes used by all components
        self.total_nprocs = sum([component.nproc for component in self.coupled_components])

        # Get the SYPD and CHSY
        self.sypd = (self.simulation_length / 365) / self.coupled_execution_time
        self.chsy = self.total_nprocs * (24 * self.sypd)

    def main_computation(self):
        # Start main computation
        for component in self.coupled_components:
            data_c = component.data
            field_data_means = []
            acc_time_waiting = pd.Series(0, index=self.all_possible_ts)
            acc_time_sending = pd.Series(0, index=self.all_possible_ts)
            acc_time_interpo = pd.Series(0, index=self.all_possible_ts)

            # Iterate for every field_id
            for field_id in data_c.field_id.unique():
                # Get data from a single field and store it on data_field.
                data_field = data_c[data_c.field_id == field_id]

                # Masks to filter MPI, interpolation, before and after operations
                is_sending = data_field.action == "PUT"  # MPI_put (send)
                is_waiting = data_field.action == "GET"  # MPI_get (receive)
                is_interpo = data_field.action == "MAP"  # interpo (map)

                # Compute time spent, update totals and save to list field_data
                # MEAN
                avg_time_interpo = data_field[is_interpo].groupby(["tsid"])["timer_stop"].mean() - \
                                   data_field[is_interpo].groupby(["tsid"])["timer_strt"].mean()
                avg_time_sending = data_field[is_sending].groupby(["tsid"])["timer_stop"].mean() - \
                                   data_field[is_sending].groupby(["tsid"])["timer_strt"].mean()
                avg_time_waiting = data_field[is_waiting].groupby(["tsid"])["timer_stop"].mean() - \
                                   data_field[is_waiting].groupby(["tsid"])["timer_strt"].mean()

                # Fix the index, so it corresponds to the list of timesteps executed by the component
                avg_time_interpo = avg_time_interpo.reindex(index=self.all_possible_ts, copy=True, fill_value=0)
                avg_time_sending = avg_time_sending.reindex(index=self.all_possible_ts, copy=True, fill_value=0)
                avg_time_waiting = avg_time_waiting.reindex(index=self.all_possible_ts, copy=True, fill_value=0)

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
                    (field_id, avg_time_waiting.sum(), avg_time_interpo.sum(), avg_time_sending.sum(),
                     field_total_cpl_time))

            # Save results to a DataFrame
            component.final_field_results = pd.DataFrame(field_data_means, columns=["Field_id", "Waiting",
                                                                                    "Interpo", "Sending",
                                                                                    "Total"])
            component.get_info_coupling_steps(self.ts_ids_to_study, acc_time_waiting, acc_time_interpo, acc_time_sending)

    def get_component_dependencies(self):
        # (self.coupled_component_names, field_frames, final_field_results, all_component_dependencies, total_dependencies)
        self.dependency_metrics = {}
        for component in self.coupled_components:
            other_components = [x for x in self.coupled_components if x.name not in component.name]
            frames = []
            for to_component in other_components:
                fields_id = set(component.fields.field_id) & set(to_component.fields.field_id)
                if not fields_id:
                    continue
                # Get dependency metrics
                df = component.final_field_results[component.final_field_results.Field_id.isin(fields_id)]
                frame = {
                    'Sending': df.Sending.sum(),
                    'Interpo': df.Interpo.sum(),
                    'Waiting': df.Waiting.sum(),
                    'to_component': to_component.name
                }
                frames.append(frame)
            if frames:
                self.dependency_metrics[component.name] = pd.DataFrame(frames)

            # Access and print each float value independently
            # self.dependency_metrics[component.name] = {}
            # for index, row in component_dependencies.iterrows():
            #     self.dependency_metrics[component.name][index.name] = {}
            #     for column in component_dependencies.columns:
            #         self.dependency_metrics[component.name][index.name][column] = row[column]

    def write_results(self):
        print("\nWriting results...")
        summary_file = os.path.join(self.config.results_path, "summary.txt")
        out_summary = open(summary_file, "w")
        fields_file = os.path.join(self.config.results_path, "oasis_fields.txt")
        out_fields = open(fields_file, "w")
        self.coupled_execution_cost = self.coupled_execution_time / 3600 * self.total_nprocs

        for component in self.coupled_components:
            file_out = os.path.join(self.config.results_path, component.name + ".txt")

            # Write fields used by each component
            out_fields.write("%s fields:\n\n" % component.name)
            component.fields.to_csv(out_fields, float_format='%g', mode="a", index=False)
            out_fields.write("\n--------------------------------\n\n\n")

            # Write the coupling time of each field
            out_file = open(file_out, "w")
            out_file.write("Results for " + component.name + ":\n\n\n")
            out_file.write("Time in interpolation or MPI per field:\n\n")
            component.final_field_results.to_csv(out_file, float_format='%.3f', mode='a')

            component.compute_metrics(self.coupled_execution_time, self.coupled_execution_cost, self.simulation_length)

            # Write the component dependencies #TODO
            file_dependencies = os.path.join(self.config.results_path, component.name + "_dependencies.txt")
            print("Writing dependencies to %s" % file_dependencies)
            with open(file_dependencies, "w") as out_file_dependencies:
                out_file_dependencies.write("=" * 105 + f"\nComponent: {component.name} - Dependency Report\n" +
                                            "=" * 105 + "\n\n")

                dependencies = self.dependency_metrics.get(component.name, None)
                if dependencies is None or dependencies.empty:
                    out_file_dependencies.write("No dependencies recorded for this component.\n")
                    continue  # Skip to next component if no dependencies

                out_file_dependencies.write(
                    f"{'Dependent Component':<25}{'Waiting (s)':<15}{'Interpolation (s)':<20}{'Sending (s)':<15}{'Total (s)':<15}{'Percentual (%)'}\n")
                out_file_dependencies.write("-" * 105 + "\n")

                for to_component, row in dependencies.iterrows():
                    if to_component not in self.dependency_metrics:
                        continue  # Skip if no dependencies recorded for this component

                    waiting = row['Waiting']
                    interpo = row['Interpo']
                    sending = row['Sending']
                    total_coupling_time_to_component = waiting + interpo + sending
                    percentage = (total_coupling_time_to_component / component.total_time_in_cpl) * 100

                    # Print dependencies in a tabular format
                    out_file_dependencies.write(
                        f"{to_component:<25}{waiting:<15.3f}{interpo:<20.3f}{sending:<15.3f}{total_coupling_time_to_component:<15.3f}{percentage:.2f}\n")

                out_file_dependencies.write("\n" + "-" * 105 + "\n")
                out_file_dependencies.write(f"Summary for {component.name}:\n")
                out_file_dependencies.write(f"   - Total Waiting Time: {component.waiting_time:.3f} s\n")
                out_file_dependencies.write(f"   - Total Interpolation Time: {component.interpo_time:.3f} s\n")
                out_file_dependencies.write(f"   - Total Sending Time: {component.sending_time:.3f} s\n")
                out_file_dependencies.write(f"   - Total Time in Coupling: {component.total_time_in_cpl:.3f} s\n")
                out_file_dependencies.write("=" * 105 + "\n\n")
            out_file_dependencies.close()

            # Find the coupling cost
            out_summary.write(component.name)
            out_summary.write("\nNumber of processes: %d" % component.nproc)
            out_summary.write("\nNumber of coupling steps: %d" % component.number_cpl_ts)
            out_summary.write("\nCoupled component execution cost (coupled time (h) * num_proc): %.3f"
                              % component.coupled_execution_cost)
            out_summary.write("\nComponent useful execution time: %.3f (%.2f%%)"
                              % (component.execution_time, component.percentual_execution_time))
            out_summary.write("\nComponent total coupling time: %.3f (%.2f%%)"
                              % (component.total_time_in_cpl, component.percentual_time_in_cpl))
            out_summary.write("\n    ( cpl event:   Time(s) | Cost in core-hours (time(h) * num_proc)  )")
            out_summary.write("\n    - Waiting:       %.3f  |  %.3f " % (component.waiting_time,
                                                                         component.total_waiting_cost))
            out_summary.write("\n    - Interpolation: %.3f  |  %.3f " % (component.interpo_time,
                                                                         component.total_interpo_cost))
            out_summary.write("\n    - Sending:       %.3f  |  %.3f " % (component.sending_time,
                                                                         component.total_sending_cost))

            out_summary.write("\n\n%s partial coupling cost: %.3f%%" % (component.name, component.percentual_cpl_cost))
            out_summary.write("\n%s SYPD: %.3f" % (component.name, component.sypd))
            out_summary.write("\n%s CHSY: %.3f" % (component.name, component.chsy))
            if self.config.method == "minmax":
                out_summary.write("\nMin/Max metrics:")
                out_summary.write(
                    "\n%s Cn: %.3f" % (component.name, component.execution_time + component.interpo_time))
                out_summary.write(
                    "\n%s En: %.3f" % (component.name, component.waiting_time + component.sending_time))
                out_summary.write("\n%s Jitter: %.3f" % (component, component.jitter))
            out_summary.write("\n\n-----------------------------------\n\n")

        out_summary.write(
            "\nHint: try to minimize the coupling event with higher cost among all components if possible\n")
        # Make the sum of the execution_cost of each component in the simulation class
        component_exe_cost = {component.name: component.execution_cost for component in self.coupled_components}
        out_summary.write("\nTotal coupled execution time: %.3f" % self.coupled_execution_time)
        components_execution_cost = sum([component.execution_cost for component in self.coupled_components])
        self.coupling_cost = 1 - components_execution_cost / self.coupled_execution_cost
        out_summary.write("\nTotal coupling cost: %.2f%%" % (self.coupling_cost * 100))
        self.sypd = self.simulation_length / 365 / self.coupled_execution_time
        out_summary.write("\nCoupled SYPD: %.2f" % self.sypd)
        self.chsy = self.total_nprocs * 24 / self.sypd
        out_summary.write("\nCoupled CHSY: %.2f" % self.chsy)
        out_summary.close()

        # Table of results
        l_frames = []
        for component in self.coupled_components:
            frame = {'component_name': component.name, 'nproc': component.nproc, 'number_ts': component.number_cpl_ts,
                     'exec_time': component.execution_time, 'waiting_time': component.waiting_time,
                     'interpo_time': component.interpo_time, 'sending_time': component.sending_time,
                     'sypd': component.sypd, 'chsy': component.chsy, 'cpl_cost': component.percentual_cpl_cost}
            l_frames.append(pd.DataFrame([frame]))

        # Add coupled data
        frame = {'component_name': "Coupled", 'nproc': self.total_nprocs, 'number_ts': self.number_cpl_ts,
                 'exec_time': self.coupled_execution_time,
                 'waiting_time': sum(component.waiting_time for component in self.coupled_components),
                 'interpo_time': sum(component.interpo_time for component in self.coupled_components),
                 'sending_time': sum(component.sending_time for component in self.coupled_components),
                 'sypd': self.sypd, 'chsy': self.chsy, 'cpl_cost': (self.coupling_cost * 100)}

        l_frames.append(pd.DataFrame([frame]))
        table_df = pd.concat(l_frames, axis=0, ignore_index=False)
        table_df[['nproc', 'number_ts']] = table_df[['nproc', 'number_ts']].astype(int)
        table_out = os.path.join(self.config.results_path, "table.csv")
        table_out = open(table_out, mode='w')
        table_df.to_csv(table_out, float_format='%.3f', index=False)
        table_out.close()

        print("\nCoupled SYPD: %.3f" % self.sypd)
        print("Coupled CHSY: %.3f" % self.chsy)
        print("Coupling cost: %.3f%%" % (self.coupling_cost * 100))

    def show_plots(self, _='false'):
        if _ == 'false':
            return
    
        print("\nPlotting results...")
        self._plot_time_per_event()
        self.__plot_dependencies()
        self._plot_stacked_events()
        self._plot_sypd()
        self._plot_chsy()
        self._plot_old_lucia()
        if self.config.num_ts_print > 0:
            self._plot_timesteps()
        # Pie plot with computing cost of each coupling event
        self._plot_pie()
        self._plot_timeline_old()

    def _plot_time_per_event(self):
        fig, ax = plt.subplots(1, self.number_coupled_components, figsize=(self.number_coupled_components * 4, 3), sharey=True)
        for count, component in enumerate(self.coupled_components):
            # Plot time in each event per component
            names = ['Component', 'Interpo', "Waiting", "Sending"]
            colors = [self.plots_color_map[name] for name in names]
            total_values = [component.execution_time, component.interpo_time, component.waiting_time,
                            component.sending_time]
            ax[count].bar(names, total_values, width=0.5, color=colors)
            ax[0].set_ylabel('time (s)')
            ax[count].set_title(component.name)

        fig.tight_layout()
        fig.suptitle('Time spent in each event', y=1.05)
        fig_name = os.path.join(self.config.plots_path, 'time_per_event.png')
        fig.savefig(fig_name, bbox_inches='tight')

    def __plot_dependencies(self):
        """
        Plot dependencies between component pairs.
        """
        print("DEV: PLOT DEPENDENCIES")

        fig, axes = plt.subplots(1, len(self.dependency_metrics.items()), figsize=(3 * len(self.dependency_metrics.items()), 5), sharey=True)

        print(f"self.dependency_metrics.items(): {self.dependency_metrics.items()}")

        # Transform data into a DataFrame for simple plotting
        # df_list = []
        # for comp, dependencies in self.dependency_metrics.items():
        #     for dep, metrics in dependencies.items():
        #         print(f"comp: {comp}, dependencies: {dependencies}, dep: {dep}, metrics: {metrics}")
        #         df_list.append([comp, dep] + list(metrics.values))
        #         print(f"list(metrics.values()) {list(metrics.values)}")
        # print(f"df_list: {df_list}")
        # df = pd.DataFrame(df_list, columns=['Component', 'Dependency', 'Sending', 'Interpolation', 'Waiting'])
        df_list = pd.concat(
            [df.assign(component=key) for key, df in self.dependency_metrics.items()], ignore_index=True)
        df_list = df_list.rename(columns={'component': 'Component', 'to_component': 'Dependency', 'Interpo': 'Interpolation'})
        df = df_list[['Component', 'Dependency', 'Sending', 'Interpolation', 'Waiting']]
        print(f"df: {df}")

        components = df['Component'].unique()
        num_components = len(components)
        cols = min(3, num_components)  # Max 3 per row for better readability
        rows = int(np.ceil(num_components / cols))

        fig, axes = plt.subplots(rows, cols, figsize=(4 * cols, 5 * rows), sharey=True)
        axes = np.array(axes).flatten()  # Flatten in case of a 2D array of subplots

        for ax, comp in zip(axes, components):
            comp_df = df[df['Component'] == comp].set_index('Dependency')

            if comp_df.empty:
                ax.set_visible(False)
                continue
            names = [col for col in comp_df.columns if col != 'Dependency' and col != 'Component']
            colors = [self.plots_color_map[name] for name in names]
            comp_df[names].plot(kind='bar', stacked=True, ax=ax, color=colors)
            ax.set_title(f"Dependencies of {comp}", fontsize=12)
            ax.set_xlabel("Dependent Component", fontsize=10)
            ax.set_ylabel("Time (s)", fontsize=10)
            ax.tick_params(axis='x', rotation=45)

        # Remove any unused subplots (if components < total grid slots)
        for i in range(num_components, len(axes)):
            fig.delaxes(axes[i])

        plt.tight_layout()
        fig_name = os.path.join(self.config.plots_path, 'dependencies.png')
        fig.savefig(
            fname=fig_name,
            bbox_inches='tight'
        )

    def _plot_stacked_events(self):
        # Stacked plot of all components
        fig, ax = plt.subplots(figsize=(self.number_coupled_components * 2, 3))
        ax.set_title("Time spent in each event of OASIS")
        list_total_component_exe_time = [component.execution_time for component in self.coupled_components]
        list_total_component_waiting = [component.waiting_time for component in self.coupled_components]
        list_total_component_interpo = [component.interpo_time for component in self.coupled_components]
        list_total_component_sending = [component.sending_time for component in self.coupled_components]
        ax.bar(self.coupled_component_names, list_total_component_exe_time, width=0.7, color=self.plots_color_map['Component'])
        offset = list(list_total_component_exe_time)
        ax.bar(self.coupled_component_names, list_total_component_waiting, width=0.7, bottom=offset, color=self.plots_color_map['Waiting'])
        offset = [x + y for x, y in zip(offset, list(list_total_component_waiting))]
        ax.bar(self.coupled_component_names, list_total_component_interpo, width=0.7, bottom=offset, color=self.plots_color_map['Interpo'])
        offset = [x + y for x, y in zip(offset, list(list_total_component_interpo))]
        ax.bar(self.coupled_component_names, list_total_component_sending, width=0.7, bottom=offset, color=self.plots_color_map['Sending'])
        ax.legend(labels=['Component', 'Waiting', 'Interpolation', 'Sending'], bbox_to_anchor=(1.05, 1),
                   loc="upper left", borderaxespad=0, prop={'size': 8})
        ax.set_ylabel("Elapsed time (s)")
        fig.tight_layout()
        fig_name = os.path.join(self.config.plots_path, 'stacked_events.png')
        fig.savefig(fig_name, bbox_inches='tight')

    # Plot SYPD
    def _plot_sypd(self):
        colors = ['c'] * self.number_coupled_components + ['b']
        fig4, ax4 = plt.subplots(figsize=(self.number_coupled_components * 2, 3))
        list_component_sypd = [component.sypd for component in self.coupled_components]
        rects1 = ax4.bar(self.coupled_component_names, list_component_sypd, width=0.5, color=colors)
        ax4.set_ylabel("SYPD")
        ax4.set_title("SYPD per component and coupled")
        autolabelf(rects1, ax4)
        fig_name = os.path.join(self.config.plots_path, 'SYPD.png')
        fig4.savefig(fig_name, bbox_inches='tight')

    # Plot CHSY. Coupled deleted since its not a fair comparison
    def _plot_chsy(self):
        fig5, ax5 = plt.subplots(figsize=(self.number_coupled_components * 1.5, 3))
        list_component_chsy = [component.chsy for component in self.coupled_components]
        ax5.bar(self.coupled_component_names, list_component_chsy, width=0.5, color='g')
        ax5.set_ylabel("CHSY")
        ax5.set_title("CHSY per component")
        fig_name = os.path.join(self.config.plots_path, 'CHSY.png')
        fig5.savefig(fig_name, bbox_inches='tight')

    def _plot_old_lucia(self):
        # Old lucia plot
        x = np.arange(self.number_coupled_components)
        width = 0.35
        fig6, ax6 = plt.subplots(figsize=(self.number_coupled_components * 2, 5))
        rects1 = ax6.bar(x - width / 2, [component.calculation_time for component in self.coupled_components], width,
                         label="Calculation time (Cn)", color='g')
        rects2 = ax6.bar(x + width / 2, [component.communication_time for component in self.coupled_components], width,
                         label="Communication time (En)", color='r')
        ax6.set_ylabel("Elapsed time (s)")
        ax6.set_title("OASIS coupled model components\n"
                      "Calculation time (green) vs coupling exchange duration\n"
                      "including the time spent waiting slower models (red)")
        ax6.set_xticks(x)
        ax6.set_xticklabels(self.coupled_component_names)
        ax6.legend(bbox_to_anchor=(0, -0.2), loc="center left", borderaxespad=0)

        autolabelf(rects1, ax6)
        autolabelf(rects2, ax6)
        fig6.tight_layout()
        fig_name = os.path.join(self.config.plots_path, 'oasis.png')
        fig6.savefig(fig_name, bbox_inches='tight')

    def _plot_timesteps(self):
        # Plot pattern
        plot_width = math.ceil(self.config.num_ts_print / 3)
        fig7, ax7 = plt.subplots(self.number_coupled_components, 1,
                                 figsize=(plot_width, self.number_coupled_components * 6),
                                 sharey=True)
        fig8, ax8 = plt.subplots(self.number_coupled_components, 1,
                                 figsize=(plot_width, self.number_coupled_components * 6),
                                 sharey=True)

        for count, component in enumerate(self.coupled_components):
            data_to_print = component.timestep_results
            data_to_print['Time'] = pd.to_timedelta(data_to_print.index, unit='s')

            # Plot component timesteps
            data_to_print.plot(ax=ax7[count], kind='bar', x='Time', y='Component',
                               legend=False, color=self.plots_color_map['Component'], title=component.name)
            ax7[count].set_ylabel("time (s)")
            ax7[count].set_xlabel("cpl step")

            # Plot coupling timesteps
            names = [col for col in data_to_print.columns if col != 'Time']
            colors = [self.plots_color_map[name] for name in names]
            data_to_print.plot.bar(ax=ax8[count], x='Time', stacked=True, legend=False,
                                   color=colors, title=component.name)
            ax8[count].set_ylabel("time (s)")
            ax8[count].set_xlabel("timestep")

        fig7.tight_layout()
        fig7.suptitle('Component time per coupling step', y=1)
        fig_name = os.path.join(self.config.plots_path, 'timesteps.png')
        fig7.savefig(fig_name)
        h, l = ax8[0].get_legend_handles_labels()
        ax8[0].legend(reversed(h), reversed(l), bbox_to_anchor=(0, 1.02), loc="lower left", borderaxespad=0)
        fig8.tight_layout()
        fig8.suptitle('Waiting (MPI_get), component (component_ts) and \ninterpolation + send (interpo) time '
                      'per coupling step', y=1)
        fig_name = os.path.join(self.config.plots_path, 'coupling_steps.png')
        fig8.savefig(fig_name)

    def _plot_pie(self):
        fig9, ax9 = plt.subplots(figsize=(16, 12))
        fig9.suptitle('Computing cost of each coupling event')
        width = 0.3
        cm = plt.get_cmap("tab20c")
        color_map = cm(np.arange(self.number_coupled_components) * 4)
        list_component_cpl_cost = [component.percentual_cpl_cost for component in self.coupled_components]
        pie, _ = ax9.pie(list_component_cpl_cost, radius=1, colors=color_map, labels=self.coupled_component_names)
        plt.setp(pie, width=width, edgecolor='white')
        values = list()
        labels = []
        for component in self.coupled_components:
            values.extend([component.total_waiting_cost, component.total_interpo_cost, component.total_sending_cost])
            labels.extend([component.name + " waiting", component.name + " interpo", component.name + " sending"])
        a = list(np.arange(4 * self.number_coupled_components))
        b = list(np.arange(4 * self.number_coupled_components, step=4))
        color_map = cm(list(set(a) - set(b)))
        plt.legend()
        pie2, _ = ax9.pie(values, radius=1 - width, labeldistance=0.7, colors=color_map, labels=labels)
        plt.setp(pie2, width=width, edgecolor='white')
        plt.legend()

        fig9.tight_layout()
        fig_name = os.path.join(self.config.plots_path, 'core-hours_cpl_event.eps')
        fig9.savefig(fig_name)

    def _plot_timeline(self):
        print("\nPlotting timeline...")
        # Create a colormap for different actions
        color_map = {
            'calculation': 'C0',
            'GET': 'C1',
            'MAP': 'C3',
            'PUT': 'C4'
        }

        # Initialize the plot
        fig, ax1 = plt.subplots(figsize=(20, 9))
        barh_height = 1
        # Initialize the vertical offset
        y_offset = 0

        for component_number, component in enumerate(self.coupled_components):
            df = component.data.copy()

            # Group by process_id
            for pid, group in df.groupby('process_id'):
                group_sorted = group.sort_values(by="timer_strt").reset_index(drop=True)
                prev_end = None
                #if pid > 40:
                #    continue
                print(f"Plotting {component.name} - process_id: {pid}")
                for _, row in group_sorted.iterrows():
                    start = row['timer_strt']
                    stop = row['timer_stop']
                    duration = stop - start
                    action = row['action']
                    color = color_map.get(action, 'C0')  # Default to computation if action not found
                    # Fill in computation gap if there's time between events
                    if prev_end is not None and start > prev_end:
                        comp_start = prev_end
                        comp_duration = start - prev_end
                        ax1.barh(
                            y=y_offset,
                            width=comp_duration,
                            left=comp_start,
                            height=barh_height,
                            color=color_map['calculation'],
                            edgecolor='black',
                            linewidth=0
                        )
                    ax1.barh(
                        y=y_offset,
                        width=duration,
                        left=start,
                        height=barh_height,
                        color=color,
                        edgecolor='black',
                        linewidth=0
                    )

                    # Update the end time for the next event
                    prev_end = max(prev_end or 0, stop)

                # Update the y_offset for the next pid
                y_offset += 1

        ax1.set_xlabel("Time")
        ax1.set_ylabel("Process ID")

        # Create legend
        handles = [plt.Rectangle((0, 0), 1, 1, color=color_map[action]) for action in color_map]
        labels = list(color_map.keys())
        ax1.legend(handles, labels, title="Actions", loc='upper right')
        ax1.set_title("Timeline of Actions per Process ID")
        plt.tight_layout()
        plt.savefig(os.path.join(self.config.plots_path, 'timeline.eps'), bbox_inches='tight')
        plt.show()

    def _plot_timeline_old(self):
        print("\nPlotting timeline...")
        # Create a colormap for different actions
        color_map = {
            'calculation': 'C0',
            'GET': 'C1',
            'MAP': 'C3',
            'PUT': 'C4'
        }

        # Initialize the plot
        fig, ax1 = plt.subplots(figsize=(20, 9))
        # Initialize the vertical offset
        y_offset = 0
        # Accumulator of processes
        acc_nproc = 0
        # Minimum strt_time of all components. Initialize with infinity
        plot_strt_time = -math.inf
        plot_stop_time = math.inf
        # Height used for each line
        barh_height = 1
        barh_margin = 0.5
        space_between_yticks = barh_height + barh_margin
        # Control the position of the component name
        y2_ticks_positioning = []
        for component_number, component in enumerate(self.coupled_components):
            df = component.data[['process_id', 'tsid', 'action', 'timer_strt', 'timer_stop']].copy()
            df = df[df['action'].isin(['GET', 'PUT', 'MAP', 'calculation'])]
            # TODO: Use only timesteps that are going to be studied
            df = df[df['tsid'].isin(self.ts_ids_to_study)]
            # Update the plot start and stop time
            plot_strt_time = max(plot_strt_time, df.timer_strt.min())
            plot_stop_time = min(plot_stop_time, df.timer_stop.max())
            # Define the calculation as the time between any consecutive coupling event
            calculation_rows = pd.DataFrame(columns=df.columns)
            calculation_rows['process_id'] = df['process_id']
            calculation_rows['tsid'] = df['tsid']
            calculation_rows['action'] = 'calculation'
            calculation_rows['timer_strt'] = df['timer_stop']
            calculation_rows['timer_stop'] = df['timer_strt'].shift(-1)
            # Append the calculation rows to the dataframe
            df = pd.concat([df, calculation_rows]).sort_index().reset_index(drop=True)
            df.dropna(inplace=True)  # Drop the last row, which is NaN due to the shift(-1)
            df['duration'] = df['timer_stop'] - df['timer_strt']
            for it, proc in enumerate(df['process_id'].unique()):
                # Get the data for each process_id
                p_df = df[df['process_id'] == proc].iloc[:-1]
                # Create a list of tuples containing 'timer_strt' and 'duration'
                timer_duration_tuples = list(zip(p_df['timer_strt'].values, p_df['duration'].values))
                # Create the mapping between the actions and the colors
                timer_color_map = [color_map[action] for action in p_df['action'].values]
                # Calculate the position of the horizontal bar
                y_position_barh = acc_nproc * space_between_yticks
                # Plot a single horizontal bar for each process_id
                ax1.broken_barh(timer_duration_tuples, (y_position_barh, barh_height), facecolors=timer_color_map)
                # Get the minimum time of each timestep id
                tsid_min_time = p_df.groupby('tsid')['timer_strt'].min()
                # Plot a vertical line for each timestep id
                if proc == 0:
                    for tsid, strt_time in tsid_min_time.items():
                        ax1.vlines(strt_time, y_position_barh, y_position_barh + component.nproc * barh_height, colors='k', linestyles='dashed')
                        # Plot the timestep id
                        if tsid != tsid_min_time.index[0]:
                            ax1.text(strt_time, y_position_barh, tsid, fontsize=8)

                # Increment the counter of processes
                acc_nproc += 1
                # print("y_position_barh: %d" % y_position_barh)

            # Calculate position of the component name
            if component.nproc > 1:
                y2_ticks_positioning.append(y_offset + component.nproc/2 * space_between_yticks)
            else:
                y2_ticks_positioning.append(y_offset + space_between_yticks/2)

            # Calculate position of the new box as the upper position of the last process of this component
            y_offset += component.nproc * space_between_yticks
            # Draw an horizontal line at y_offset
            ax1.hlines(y_offset, plot_strt_time, plot_stop_time, colors='k', linestyles='-')

            print("y_offset: %d" % y_offset)

        # Set the yticks for ax1
        num_labels = 20
        label_step = max(1, self.total_nprocs // num_labels)  # Ensure label_step is at least 1
        label_step = max(1, 5 * round(label_step / 5))  # Round to the nearest multiple of 5
        y_ticks_positioning = [space_between_yticks / 2 + space_between_yticks * n for n in
                               range(0, self.total_nprocs, label_step)]
        ax1.set_yticks(y_ticks_positioning, labels=[f'{n}' for n in range(0, self.total_nprocs, label_step)])

        # Set the yticks for ax2
        ax2 = ax1.twinx()
        ax2.set_yticks(y2_ticks_positioning, labels=[c.name for c in self.coupled_components])

        # Set labels and title
        ax1.set_ylim(0, space_between_yticks * self.total_nprocs)
        ax1.set_xlim(plot_strt_time, plot_stop_time)
        ax2.set_ylim(0, space_between_yticks * self.total_nprocs)
        ax1.set_ylabel('process_id')
        ax1.set_xlabel('time (s)')
        ax1.set_title('Timeline plot')

        # Show the legend
        legend_labels = [plt.Rectangle((plot_strt_time, 0), 1, 1, fc=color_map[action]) for action in color_map]
        legend_texts = list(color_map.keys())
        ax1.legend(legend_labels, legend_texts, bbox_to_anchor=(1, 1.05), loc='upper right', borderaxespad=0,
                   fontsize=10, ncol=4)
        plt.savefig(os.path.join(self.config.plots_path, 'timeline.eps'), bbox_inches='tight')
        plt.show()

        print('Bye')
