import shutil
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

import xarray as xr

from component_class import Component
from config_class import LuciaConfig


REPO_ROOT = Path(__file__).resolve().parents[1]
NETCDF_FIXTURE = REPO_ROOT / 'data_new_lucia_lite'
ASCII_FIXTURE = REPO_ROOT / 'data_spoc_example'


def make_args(data_path, component_nthreads=None):
    return SimpleNamespace(
        data_path=str(data_path),
        component_nthreads=component_nthreads or [],
        method='average',
        ignore_init_ts=0,
        ignore_end_ts=0,
        num_ts_print=4,
        components_to_ignore=[],
        toy_model='false',
        generate_plots='false',
    )


class ThreadMetadataTests(unittest.TestCase):
    def copy_netcdf_fixture(self, destination, add_thread_attribute=False):
        destination.mkdir()
        for source in NETCDF_FIXTURE.glob('timeline_*.nc'):
            target = destination / source.name
            if source.name == 'timeline_OpenIFS.nc' and add_thread_attribute:
                with xr.open_dataset(source, decode_times=False) as dataset:
                    modified = dataset.load()
                modified.attrs['nthreads'] = 8
                modified.to_netcdf(target)
            else:
                shutil.copy2(source, target)

    def test_netcdf_thread_attribute_is_ignored(self):
        with tempfile.TemporaryDirectory() as temporary:
            data_path = Path(temporary) / 'netcdf'
            self.copy_netcdf_fixture(data_path, add_thread_attribute=True)
            args = make_args(data_path)
            config = LuciaConfig(args)
            config.check_data_path_get_lucia_version()

            component = Component(4, config, args)
            component.read_data()

            self.assertEqual(component.name, 'OpenIFS')
            self.assertEqual(component.nthreads, 1)

    def test_external_thread_count_applies_to_netcdf_and_ascii(self):
        with tempfile.TemporaryDirectory() as temporary:
            netcdf_path = Path(temporary) / 'netcdf'
            self.copy_netcdf_fixture(netcdf_path)
            netcdf_args = make_args(netcdf_path, ['OpenIFS=4'])
            netcdf_config = LuciaConfig(netcdf_args)
            netcdf_config.check_data_path_get_lucia_version()

            netcdf_component = Component(4, netcdf_config, netcdf_args)
            netcdf_component.read_data()
            self.assertEqual(netcdf_component.nthreads, 4)

            ascii_path = Path(temporary) / 'ascii'
            shutil.copytree(ASCII_FIXTURE, ascii_path)
            ascii_args = make_args(ascii_path, ['ocean_component=2'])
            ascii_config = LuciaConfig(ascii_args)
            ascii_config.check_data_path_get_lucia_version()

            ascii_component = Component(1, ascii_config, ascii_args)
            ascii_component.read_data()
            self.assertEqual(ascii_component.name, 'ocean_component')
            self.assertEqual(ascii_component.nthreads, 2)
            self.assertFalse(set(ascii_component.data['action']) & {'MPI_put', 'MPI_get', 'interpo'})
            self.assertFalse(set(ascii_component.fields['kind']) & {'SN', 'RC'})

    def test_invalid_and_unknown_thread_values_are_rejected(self):
        with self.assertRaisesRegex(SystemExit, 'positive integer'):
            LuciaConfig(make_args(NETCDF_FIXTURE, ['OpenIFS=0']))
        with self.assertRaisesRegex(SystemExit, 'duplicate'):
            LuciaConfig(make_args(NETCDF_FIXTURE, ['OpenIFS=2', 'OpenIFS=4']))

        config = LuciaConfig(make_args(NETCDF_FIXTURE, ['missing=2']))
        with self.assertRaisesRegex(SystemExit, 'unknown components: missing'):
            config.validate_component_nthreads(['OpenIFS', 'oceanx'])


if __name__ == '__main__':
    unittest.main()
