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

import csv
import glob
import json
import os
import re
import sys
from datetime import datetime
from decimal import Decimal, InvalidOperation


# Class to hold the configuration of the script
class LuciaConfig:
    def __init__(self, args):
        self.lucia_version = None
        self.number_of_components = 0
        self.coupler = getattr(args, 'coupler', 'oasis')
        self.component_nthreads = self._parse_component_nthreads(
            getattr(args, 'component_nthreads', []))
        self.yac_component_files = {}
        self.yac_file_metadata = {}
        self.yac_metadata = {}
        self.yac_datetime_origin = None
        self.yac_trace_path = None
        # Paths
        self.data_path = os.path.normpath(args.data_path)
        self.results_path = os.path.abspath(os.path.normpath(os.path.join(self.data_path, "lucia_lite_results")))
        self.plots_path = os.path.abspath(os.path.normpath(os.path.join(self.data_path, "lucia_lite_plots")))
        # Arguments
        self.method = args.method
        self.ignore_init_ts = args.ignore_init_ts
        self.ignore_end_ts = args.ignore_end_ts
        self.num_ts_print = args.num_ts_print
        self.components_to_ignore = args.components_to_ignore

    @staticmethod
    def _parse_component_nthreads(overrides):
        parsed = {}
        for override in overrides:
            component, separator, value = override.partition('=')
            if not separator or not component or not value:
                sys.exit("\nERROR: component_nthreads values must use COMPONENT=THREADS.")
            if component in parsed:
                sys.exit("\nERROR: duplicate component_nthreads override for %s." % component)
            try:
                threads = int(value)
            except ValueError:
                sys.exit("\nERROR: thread count for %s must be a positive integer." % component)
            if threads <= 0:
                sys.exit("\nERROR: thread count for %s must be a positive integer." % component)
            parsed[component] = threads
        return parsed

    # Check that data_path contains input for the selected coupler and discover components.
    def check_data_path_get_lucia_version(self):
        if not os.path.exists(self.data_path):
            sys.exit("\nERROR: data_path does not exist. Check the path and try again.")
        if not os.path.isdir(self.data_path):
            sys.exit("\nERROR: data_path must be a directory.")

        if self.coupler == 'yac':
            self._check_yac_data_path()
        else:
            self._check_oasis_data_path()

    def _check_oasis_data_path(self):
        if self.component_nthreads:
            sys.exit("\nERROR: component_nthreads is only supported with --coupler yac.")

        lucia_files = glob.glob(os.path.join(self.data_path, "lucia.??.000000"))
        timeline_files = glob.glob(os.path.join(self.data_path, "timeline_*.nc"))

        if len(lucia_files) < 2 and len(timeline_files) < 2:
            sys.exit("\nERROR: data_path does not contain lucia.??.000000 or timeline_*.nc files. "
                     "Check the path and try again.")

        if len(lucia_files) >= 2:
            self.lucia_version = 1
            self.number_of_components = len(lucia_files)
        elif len(timeline_files) >= 2:
            self.lucia_version = 2
            self.number_of_components = len(timeline_files)

    def _check_yac_data_path(self):
        # A YAC PAK dataset may be passed directly or as a parent directory
        # containing its raw/ trace files. Keep data_path as the output root.
        trace_path = self.data_path
        metadata_path = os.path.join(trace_path, 'trace_metadata.json')
        if not os.path.isfile(metadata_path):
            raw_path = os.path.join(self.data_path, 'raw')
            raw_metadata_path = os.path.join(raw_path, 'trace_metadata.json')
            if os.path.isfile(raw_metadata_path):
                trace_path = raw_path
                metadata_path = raw_metadata_path
            else:
                trace_sets = glob.glob(os.path.join(self.data_path, '*', 'trace_metadata.json'))
                if len(trace_sets) == 1:
                    sys.exit("\nERROR: YAC data_path must be the trace-set directory or dataset root. Try: %s"
                             % os.path.dirname(trace_sets[0]))
                sys.exit("\nERROR: YAC data_path must contain trace_metadata.json or raw/trace_metadata.json.")

        try:
            with open(metadata_path) as metadata_file:
                metadata = json.load(metadata_file, parse_float=Decimal)
        except (OSError, ValueError) as error:
            sys.exit("\nERROR: could not read YAC trace_metadata.json: %s" % error)

        required_metadata = {'yac_pak_version', 'yac_version', 'mpi_size', 'trace_stride', 'init_epoch_sec'}
        missing_metadata = required_metadata - set(metadata)
        if missing_metadata:
            sys.exit("\nERROR: YAC trace_metadata.json is missing: %s"
                     % ', '.join(sorted(missing_metadata)))
        supported_versions = {'v0.1.1', 'v0.1.2'}
        if metadata['yac_pak_version'] not in supported_versions:
            sys.exit("\nERROR: unsupported YAC trace format %s; expected one of %s."
                     % (metadata['yac_pak_version'], ', '.join(sorted(supported_versions))))
        try:
            mpi_size = int(metadata['mpi_size'])
            trace_stride = int(metadata['trace_stride'])
            init_epoch = Decimal(metadata['init_epoch_sec'])
        except (InvalidOperation, TypeError, ValueError):
            sys.exit("\nERROR: invalid numeric value in YAC trace_metadata.json.")
        if mpi_size <= 0:
            sys.exit("\nERROR: YAC mpi_size must be a positive integer.")
        if not init_epoch.is_finite():
            sys.exit("\nERROR: YAC init_epoch_sec must be finite.")
        if trace_stride != 1:
            sys.exit("\nERROR: YAC trace_stride must be 1 to derive complete process counts.")

        input_files = sorted(glob.glob(os.path.join(trace_path, '*_r*.csv')))
        if not input_files:
            sys.exit("\nERROR: YAC trace directory contains no rank CSV files.")
        # v0.1.2 records the MPI world size. The example dataset deliberately
        # has no YAC file for two non-component world ranks, so component
        # process counts are derived from the observed rank files.
        if len(input_files) != mpi_size:
            if metadata['yac_pak_version'] == 'v0.1.1':
                sys.exit("\nERROR: expected %d YAC rank CSV files, found %d."
                         % (mpi_size, len(input_files)))
            print("WARNING: YAC metadata declares %d MPI ranks but %d rank CSV files were found; "
                  "using observed component ranks." % (mpi_size, len(input_files)))

        required_columns = {
            'rank', 'field', 'component', 'grid', 'type', 'put_idx',
            'datetime', 'action', 'tstart', 'tend', 'duration'
        }
        component_files = {}
        file_metadata = {}
        found_ranks = set()
        coupled_components = set()
        datetimes = []

        for input_file in input_files:
            match = re.fullmatch(r'(.+)_r(\d+)\.csv', os.path.basename(input_file))
            if not match:
                sys.exit("\nERROR: invalid YAC rank filename: %s" % os.path.basename(input_file))
            filename_component, filename_rank = match.group(1), int(match.group(2))
            comments = {}
            table_lines = []
            with open(input_file, newline='') as trace_file:
                for line in trace_file:
                    if line.startswith('#'):
                        key, separator, value = line[1:].strip().partition('=')
                        if separator:
                            comments[key] = value
                    else:
                        table_lines.append(line)

            required_comments = {
                'yac_pak_version', 'wtime_ref', 'epoch_ref', 'flush_duration_s', 'trace_stride'
            }
            missing_comments = required_comments - set(comments)
            if missing_comments:
                sys.exit("\nERROR: %s is missing trace metadata: %s"
                         % (os.path.basename(input_file), ', '.join(sorted(missing_comments))))
            if comments['yac_pak_version'] != metadata['yac_pak_version']:
                sys.exit("\nERROR: inconsistent yac_pak_version in %s." % os.path.basename(input_file))
            try:
                file_stride = int(comments['trace_stride'])
                wtime_ref = Decimal(comments['wtime_ref'])
                epoch_ref = Decimal(comments['epoch_ref'])
                flush_duration = Decimal(comments['flush_duration_s'])
            except (InvalidOperation, TypeError, ValueError):
                sys.exit("\nERROR: invalid rank metadata in %s." % os.path.basename(input_file))
            if not all(value.is_finite() for value in (wtime_ref, epoch_ref, flush_duration)):
                sys.exit("\nERROR: non-finite rank metadata in %s." % os.path.basename(input_file))
            if file_stride != trace_stride:
                sys.exit("\nERROR: inconsistent trace_stride in %s." % os.path.basename(input_file))

            reader = csv.DictReader(table_lines, delimiter='\t')
            if reader.fieldnames is None or required_columns - set(reader.fieldnames):
                missing = required_columns - set(reader.fieldnames or [])
                sys.exit("\nERROR: %s is missing columns: %s"
                         % (os.path.basename(input_file), ', '.join(sorted(missing))))
            rows = list(reader)
            if not rows:
                sys.exit("\nERROR: YAC rank file is empty: %s" % os.path.basename(input_file))

            try:
                content_ranks = {int(row['rank']) for row in rows}
            except ValueError:
                sys.exit("\nERROR: invalid rank value in %s." % os.path.basename(input_file))
            if content_ranks != {filename_rank}:
                sys.exit("\nERROR: filename/content rank mismatch in %s." % os.path.basename(input_file))
            if filename_rank in found_ranks:
                sys.exit("\nERROR: duplicate YAC trace for rank %d." % filename_rank)
            found_ranks.add(filename_rank)

            if filename_rank not in set(range(mpi_size)):
                sys.exit("\nERROR: rank %d in %s is outside mpi_size=%d."
                         % (filename_rank, os.path.basename(input_file), mpi_size))
            components = {row['component'] for row in rows if row['component']}
            if components != {filename_component}:
                sys.exit("\nERROR: filename/content component mismatch in %s."
                         % os.path.basename(input_file))

            for row in rows:
                if row['type'] not in {'GET', 'PUT', 'MAP'}:
                    continue
                coupled_components.add(filename_component)
                if not row['datetime']:
                    sys.exit("\nERROR: missing coupling datetime in %s." % os.path.basename(input_file))
                try:
                    datetimes.append(datetime.fromisoformat(row['datetime']))
                    timer_start = Decimal(row['tstart'])
                    timer_stop = Decimal(row['tend'])
                    duration = Decimal(row['duration'])
                except (InvalidOperation, TypeError, ValueError):
                    sys.exit("\nERROR: invalid YAC coupling value in %s." % os.path.basename(input_file))
                if not timer_start.is_finite() or not timer_stop.is_finite() or not duration.is_finite():
                    sys.exit("\nERROR: non-finite YAC coupling value in %s." % os.path.basename(input_file))
                if timer_stop < timer_start or duration < 0:
                    sys.exit("\nERROR: negative YAC coupling duration in %s." % os.path.basename(input_file))
                if abs((timer_stop - timer_start) - duration) > Decimal('0.000000001'):
                    sys.exit("\nERROR: inconsistent YAC coupling duration in %s."
                             % os.path.basename(input_file))

            component_files.setdefault(filename_component, []).append(input_file)
            file_metadata[input_file] = {'epoch_ref': epoch_ref}

        if len(component_files) < 2:
            sys.exit("\nERROR: YAC trace must contain at least two components.")
        if not datetimes:
            sys.exit("\nERROR: YAC trace does not contain GET, PUT, or MAP events.")
        if len(coupled_components) < 2:
            sys.exit("\nERROR: YAC trace must contain coupling events for at least two components.")

        unknown_overrides = set(self.component_nthreads) - set(component_files)
        if unknown_overrides:
            sys.exit("\nERROR: component_nthreads contains unknown YAC components: %s"
                     % ', '.join(sorted(unknown_overrides)))

        self.lucia_version = 3
        self.number_of_components = len(component_files)
        self.yac_trace_path = trace_path
        self.yac_component_files = {
            component: sorted(files) for component, files in sorted(component_files.items())
        }
        self.yac_file_metadata = file_metadata
        self.yac_metadata = metadata
        self.yac_metadata['init_epoch_sec'] = init_epoch
        try:
            self.yac_datetime_origin = min(datetimes)
        except TypeError:
            sys.exit("\nERROR: YAC coupling datetimes use inconsistent timezones.")


    # Create directories where outputs will be stored. Skip if they already exist
    def create_output_directories(self):
        os.makedirs(self.results_path, exist_ok=True)
        os.makedirs(self.plots_path, exist_ok=True)

    # Print the arguments used
    def print_args(self):
        # Print the current path
        print("The current path is: %s" % os.getcwd())

        # Print the selected coupler and input reader
        print("Coupler: %s" % self.coupler)
        print("Lucia reader version: %s" % self.lucia_version)

        # Print the number of components
        print("Number of components: %d" % self.number_of_components)

        # Specify if what method you want to use (string): "average" (default) or "minmax"
        print("Method used: %s" % self.method)

        # Specify the number of coupling steps that will be considered as init and end, therefore, ignored for the study
        # Natural number
        print(
            "Removing first %i and last %i coupling steps of the execution" % (self.ignore_init_ts, self.ignore_end_ts))

        # Number of coupling steps to print for NEMO and IFS (hint: use between 32 and 128)
        # Natural number
        print("%d timesteps will be analysed" % self.num_ts_print)

        # Print the components that will not be taken into account for the analysis
        print("Ignoring components: ", self.components_to_ignore)
