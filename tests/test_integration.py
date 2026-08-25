import csv
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from config_class import LuciaConfig
from simulation_class import Simulation


REPO_ROOT = Path(__file__).resolve().parents[1]
YAC_FIXTURE = REPO_ROOT / 'tests' / 'fixtures' / 'yac_trace'
OASIS_FIXTURE = REPO_ROOT / 'data_spoc_example'
TABLE_HEADER = (
    'component_name,nproc,nthreads,ncores,number_ts,exec_time,waiting_time,'
    'interpo_time,sending_time,sypd,chsy,cpl_cost\n'
)
OASIS_TABLE = TABLE_HEADER + (
    'ocean_component,4,1,4,25,19.729,5.928,0.099,0.001,11.998,8.001,11.702\n'
    'atmos_component,4,1,4,38,25.737,0.002,0.018,0.001,9.197,10.438,0.039\n'
    'Coupled,8,1,8,38,25.757,5.930,0.117,0.001,9.190,20.892,11.742\n'
)


def make_args(data_path, component_nthreads=None):
    return SimpleNamespace(
        data_path=str(data_path),
        coupler='yac',
        component_nthreads=component_nthreads or [],
        method='average',
        ignore_init_ts=0,
        ignore_end_ts=0,
        num_ts_print=4,
        components_to_ignore=[],
        toy_model='false',
        generate_plots='false',
    )


class LuciaIntegrationTests(unittest.TestCase):
    def run_lucia(self, data_path, coupler=None, extra_args=None):
        command = [sys.executable, str(REPO_ROOT / 'lucia_lite_v2.py')]
        if coupler is not None:
            command.extend(['--coupler', coupler])
        command.extend([
            '--data_path', str(data_path), 'average', '0', '0',
            '4' if coupler == 'yac' else '5', '--generate_plots', 'false'
        ])
        command.extend(extra_args or [])
        return subprocess.run(
            command, cwd=REPO_ROOT, text=True, capture_output=True, check=False
        )

    def copy_yac_fixture(self, destination):
        shutil.copytree(YAC_FIXTURE, destination)

    def copy_nested_yac_fixture(self, destination):
        raw = destination / 'raw'
        shutil.copytree(YAC_FIXTURE, raw)
        for trace_file in raw.iterdir():
            trace_file.write_text(trace_file.read_text().replace('v0.1.1', 'v0.1.2'))

    def copy_oasis_fixture(self, destination):
        destination.mkdir()
        for timeline in OASIS_FIXTURE.glob('timeline_*.nc'):
            shutil.copy2(timeline, destination)

    def read_table(self, data_path):
        return (data_path / 'lucia_lite_results' / 'table.csv').read_text()

    def test_oasis_default_and_explicit_coupler_preserve_table(self):
        with tempfile.TemporaryDirectory() as temporary:
            temporary = Path(temporary)
            default_data = temporary / 'default'
            explicit_data = temporary / 'explicit'
            self.copy_oasis_fixture(default_data)
            self.copy_oasis_fixture(explicit_data)

            default_run = self.run_lucia(default_data)
            explicit_run = self.run_lucia(explicit_data, coupler='oasis')

            self.assertEqual(default_run.returncode, 0, default_run.stderr + default_run.stdout)
            self.assertEqual(explicit_run.returncode, 0, explicit_run.stderr + explicit_run.stdout)
            self.assertEqual(self.read_table(default_data), OASIS_TABLE)
            self.assertEqual(self.read_table(explicit_data), OASIS_TABLE)

    def test_yac_generates_compatible_table(self):
        with tempfile.TemporaryDirectory() as temporary:
            data_path = Path(temporary) / 'trace'
            self.copy_yac_fixture(data_path)
            result = self.run_lucia(data_path, coupler='yac')

            self.assertEqual(result.returncode, 0, result.stderr + result.stdout)
            self.assertIn('interpo_time is reported as 0', result.stdout)
            self.assertIn('skipping dependency inference', result.stdout)
            table = self.read_table(data_path)
            self.assertTrue(table.startswith(TABLE_HEADER))

            with (data_path / 'lucia_lite_results' / 'table.csv').open(newline='') as table_file:
                rows = {row['component_name']: row for row in csv.DictReader(table_file)}
            self.assertEqual(set(rows), {'atmos', 'ocean', 'Coupled'})
            self.assertEqual((rows['atmos']['nproc'], rows['atmos']['number_ts']), ('4', '9'))
            self.assertEqual((rows['ocean']['nproc'], rows['ocean']['number_ts']), ('4', '5'))
            self.assertEqual((rows['Coupled']['nproc'], rows['Coupled']['number_ts']), ('8', '9'))
            self.assertEqual(rows['atmos']['interpo_time'], '0.000')
            self.assertEqual(rows['ocean']['interpo_time'], '0.000')

    def test_yac_v012_dataset_root_uses_raw_subdirectory(self):
        with tempfile.TemporaryDirectory() as temporary:
            data_path = Path(temporary) / 'trace-set'
            self.copy_nested_yac_fixture(data_path)
            result = self.run_lucia(data_path, coupler='yac')

            self.assertEqual(result.returncode, 0, result.stderr + result.stdout)
            self.assertTrue((data_path / 'lucia_lite_results' / 'table.csv').is_file())
            self.assertFalse((data_path / 'raw' / 'lucia_lite_results').exists())

    def test_yac_normalization_and_metric_aggregation(self):
        config = LuciaConfig(make_args(YAC_FIXTURE))
        config.check_data_path_get_lucia_version()
        simulation = Simulation(config, make_args(YAC_FIXTURE))
        simulation.read_all_components()
        simulation.get_ts_info()
        simulation.get_performance_metrics()
        simulation.main_computation()

        components = {component.name: component for component in simulation.coupled_components}
        self.assertEqual(simulation.simulation_length, 28800)
        self.assertAlmostEqual(
            components['atmos'].final_field_results.Waiting.sum(), 0.000018052, places=12)
        self.assertAlmostEqual(
            components['atmos'].final_field_results.Sending.sum(), 0.00004074975, places=12)
        self.assertAlmostEqual(
            components['ocean'].final_field_results.Waiting.sum(), 0.00002911475, places=12)
        self.assertAlmostEqual(
            components['ocean'].final_field_results.Sending.sum(), 0.000030363, places=12)
        self.assertEqual(components['atmos'].final_field_results.Interpo.sum(), 0)
        self.assertEqual(components['ocean'].final_field_results.Interpo.sum(), 0)

    def test_yac_thread_overrides(self):
        with tempfile.TemporaryDirectory() as temporary:
            data_path = Path(temporary) / 'trace'
            self.copy_yac_fixture(data_path)
            result = self.run_lucia(
                data_path,
                coupler='yac',
                extra_args=['--component_nthreads', 'ocean=2', 'atmos=4'],
            )
            self.assertEqual(result.returncode, 0, result.stderr + result.stdout)
            with (data_path / 'lucia_lite_results' / 'table.csv').open(newline='') as table_file:
                rows = {row['component_name']: row for row in csv.DictReader(table_file)}
            self.assertEqual((rows['atmos']['nthreads'], rows['atmos']['ncores']), ('4', '16'))
            self.assertEqual((rows['ocean']['nthreads'], rows['ocean']['ncores']), ('2', '8'))
            self.assertEqual(rows['Coupled']['ncores'], '24')

    def assert_invalid_yac(self, mutate, expected_message):
        with tempfile.TemporaryDirectory() as temporary:
            data_path = Path(temporary) / 'trace'
            self.copy_yac_fixture(data_path)
            mutate(data_path)
            config = LuciaConfig(make_args(data_path))
            with self.assertRaisesRegex(SystemExit, expected_message):
                config.check_data_path_get_lucia_version()

    def test_yac_validation_rejects_invalid_trace_sets(self):
        def remove_metadata(path):
            (path / 'trace_metadata.json').unlink()

        def remove_column(path):
            trace = path / 'atmos_r4.csv'
            trace.write_text(trace.read_text().replace('\tduration\n', '\n', 1))

        def remove_rank(path):
            (path / 'ocean_r0.csv').unlink()

        def mismatch_rank(path):
            (path / 'ocean_r0.csv').rename(path / 'ocean_r8.csv')

        def invalidate_datetime(path):
            trace = path / 'atmos_r4.csv'
            trace.write_text(trace.read_text().replace(
                '2000-01-01T00:00:00.000', 'not-a-datetime', 1))

        def set_stride(path):
            metadata_path = path / 'trace_metadata.json'
            metadata = json.loads(metadata_path.read_text())
            metadata['trace_stride'] = 2
            metadata_path.write_text(json.dumps(metadata))

        cases = [
            (remove_metadata, 'must contain trace_metadata.json'),
            (remove_column, 'is missing columns: duration'),
            (remove_rank, 'expected 8 YAC rank CSV files, found 7'),
            (mismatch_rank, 'filename/content rank mismatch'),
            (invalidate_datetime, 'invalid YAC coupling value'),
            (set_stride, 'trace_stride must be 1'),
        ]
        for mutate, message in cases:
            with self.subTest(message=message):
                self.assert_invalid_yac(mutate, message)

    def test_yac_parent_directory_and_unknown_thread_override_are_rejected(self):
        with tempfile.TemporaryDirectory() as temporary:
            parent = Path(temporary)
            self.copy_yac_fixture(parent / 'trace')
            config = LuciaConfig(make_args(parent))
            with self.assertRaisesRegex(SystemExit, 'must be the trace-set directory'):
                config.check_data_path_get_lucia_version()

        config = LuciaConfig(make_args(YAC_FIXTURE, ['missing=2']))
        with self.assertRaisesRegex(SystemExit, 'unknown YAC components: missing'):
            config.check_data_path_get_lucia_version()

    def test_tracked_launcher_runs_yac(self):
        with tempfile.TemporaryDirectory() as temporary:
            data_path = Path(temporary) / 'trace'
            self.copy_yac_fixture(data_path)
            environment = os.environ.copy()
            environment['PATH'] = str(Path(sys.executable).parent) + os.pathsep + environment['PATH']
            result = subprocess.run([
                str(REPO_ROOT / 'post_lucia.sh'), '--coupler', 'yac',
                '--data-path', str(data_path), '--component-nthreads', 'atmos=2'
            ], cwd=REPO_ROOT, env=environment, text=True, capture_output=True, check=False)
            self.assertEqual(result.returncode, 0, result.stderr + result.stdout)
            self.assertTrue((data_path / 'lucia_lite_results' / 'table.csv').is_file())
            self.assertIn('Coupler: yac', (data_path / 'lucia_logs.out').read_text())


if __name__ == '__main__':
    unittest.main()
