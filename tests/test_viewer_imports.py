"""Independent NumPy data/label files keep the viewer's volume contract."""
from pathlib import Path
import tempfile
import unittest

import numpy as np
from scripts import view_napari


class ImportFilesTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.data = np.arange(24, dtype=np.float32).reshape(2, 3, 4)

    def test_arbitrary_npy_filename_is_a_data_volume(self):
        path = self.root / '任意数据 volume.npy'
        np.save(path, self.data)
        self.assertTrue(hasattr(view_napari, 'load_data_file'), 'Independent data import is missing')
        np.testing.assert_array_equal(view_napari.load_data_file(path), self.data)

    def test_npz_named_or_single_array_and_explicit_selection(self):
        self.assertTrue(hasattr(view_napari, 'load_data_file'), 'Independent data import is missing')
        path = self.root / 'volume.npz'
        np.savez(path, custom=self.data)
        np.testing.assert_array_equal(view_napari.load_data_file(path), self.data)
        np.savez(path, first=self.data, second=self.data + 3)
        with self.assertRaisesRegex(ValueError, 'array|key|select'):
            view_napari.load_data_file(path)
        np.testing.assert_array_equal(view_napari.load_data_file(path, key='second'), self.data + 3)

    def test_data_rejects_non_volume_and_complex_arrays(self):
        self.assertTrue(hasattr(view_napari, 'load_data_file'), 'Independent data import is missing')
        for array in (np.zeros((2, 3)), np.zeros((0, 3, 4)), np.zeros((2, 3, 4), complex)):
            path = self.root / 'bad.npy'
            np.save(path, array)
            with self.assertRaises(ValueError):
                view_napari.load_data_file(path)

    def test_labels_can_come_from_a_different_folder_and_be_assigned_a_kind(self):
        self.assertTrue(hasattr(view_napari, 'load_label_file'), 'Independent label import is missing')
        other = self.root / '另一个文件夹'
        other.mkdir()
        path = other / 'mask.npy'
        mask = np.ones((2, 3, 4), np.uint16)
        np.save(path, mask)
        labels = view_napari.load_label_file(path, self.data.shape, kind='layer_id')
        self.assertEqual(set(labels), {'layer_id'})
        np.testing.assert_array_equal(labels['layer_id'], mask)

    def test_standard_label_archive_imports_both_types(self):
        self.assertTrue(hasattr(view_napari, 'load_label_file'), 'Independent label import is missing')
        path = self.root / 'custom-label-name.npz'
        np.savez(path, fault_id=np.ones((2, 3, 4), np.uint16),
                 layer_id=np.full((2, 3, 4), 2, np.uint8), metadata='ignored')
        labels = view_napari.load_label_file(path, self.data.shape)
        self.assertEqual(set(labels), {'fault_id', 'layer_id'})
        np.testing.assert_array_equal(labels['layer_id'], np.full((2, 3, 4), 2))

    def test_custom_label_archive_uses_selected_array(self):
        self.assertTrue(hasattr(view_napari, 'load_label_file'), 'Independent label import is missing')
        path = self.root / 'mask.npz'
        np.savez(path, one=np.ones((2, 3, 4), np.uint8), two=np.full((2, 3, 4), 7, np.uint8))
        labels = view_napari.load_label_file(path, self.data.shape, key='two', kind='fault_id')
        np.testing.assert_array_equal(labels['fault_id'], np.full((2, 3, 4), 7))

    def test_boolean_masks_become_binary_integer_label_ids(self):
        self.assertTrue(hasattr(view_napari, 'load_label_file'), 'Independent label import is missing')
        mask = np.zeros((2, 3, 4), bool)
        mask[0, 1, 2] = True
        mask[:, 2, :] = True
        path = self.root / 'binary fault.npz'
        np.savez(path, arr_0=mask)
        labels = view_napari.load_label_file(path, self.data.shape, key='arr_0', kind='fault_id')
        self.assertEqual(set(labels), {'fault_id'})
        self.assertEqual(labels['fault_id'].dtype, np.uint8)
        self.assertTrue(labels['fault_id'].flags.writeable)
        np.testing.assert_array_equal(labels['fault_id'], mask.astype(np.uint8))

        standard = self.root / 'labels.npz'
        strata = np.full(self.data.shape, 300, np.uint16)
        np.savez(standard, fault_id=mask, layer_id=strata)
        both = view_napari.load_label_file(standard, self.data.shape)
        self.assertEqual(both['fault_id'].dtype, np.uint8)
        self.assertEqual(both['layer_id'].dtype, np.uint16)
        np.testing.assert_array_equal(both['fault_id'], mask.astype(np.uint8))
        np.testing.assert_array_equal(both['layer_id'], strata)

    def test_readonly_boolean_npy_becomes_writable_without_editing_source(self):
        path = self.root / 'readonly mask.npy'
        mask = np.zeros((2, 3, 4), bool)
        mask[1, 1, 1] = True
        np.save(path, mask)
        labels = view_napari.load_label_file(path, self.data.shape, kind='layer_id')
        loaded = labels['layer_id']
        self.assertEqual(loaded.dtype, np.uint8)
        self.assertTrue(loaded.flags.writeable)
        loaded[0, 0, 0] = 5
        np.testing.assert_array_equal(np.load(path), mask)

    def test_readonly_integer_npy_becomes_writable_without_editing_source(self):
        path = self.root / 'readonly ids.npy'
        ids = np.full((2, 3, 4), 3, np.int16)
        np.save(path, ids)
        labels = view_napari.load_label_file(path, self.data.shape, kind='layer_id')
        loaded = labels['layer_id']
        self.assertEqual(loaded.dtype, np.int16)
        self.assertTrue(loaded.flags.writeable)
        loaded[0, 0, 0] = 9
        np.testing.assert_array_equal(np.load(path), ids)

    def test_folder_import_accepts_boolean_standard_labels(self):
        np.savez(self.root / 'seis.npz', seismic=self.data)
        mask = np.zeros(self.data.shape, bool)
        mask[0, 0, 0] = True
        np.savez(self.root / 'labels.npz', fault_id=mask)
        data, labels = view_napari.load_run(self.root)
        np.testing.assert_array_equal(data, self.data)
        self.assertEqual(labels['fault_id'].dtype, np.uint8)
        np.testing.assert_array_equal(labels['fault_id'], mask.astype(np.uint8))

    def test_boolean_seismic_data_is_still_rejected(self):
        path = self.root / 'boolean volume.npy'
        np.save(path, np.zeros((2, 3, 4), bool))
        with self.assertRaisesRegex(ValueError, 'real'):
            view_napari.load_data_file(path)

    def test_bad_shape_float_negative_or_unknown_label_kind_is_rejected(self):
        self.assertTrue(hasattr(view_napari, 'load_label_file'), 'Independent label import is missing')
        path = self.root / 'bad.npy'
        for array in (np.zeros((4, 3, 2), np.uint8), np.zeros((2, 3, 4), float),
                      np.full((2, 3, 4), -1, np.int16), np.zeros((4, 3, 2), bool),
                      np.zeros((2, 3), bool)):
            np.save(path, array)
            with self.assertRaises(ValueError):
                view_napari.load_label_file(path, self.data.shape)
        np.save(path, np.zeros((2, 3, 4), np.uint8))
        with self.assertRaises(ValueError):
            view_napari.load_label_file(path, self.data.shape, kind='unknown')

    def test_folder_import_still_loads_optional_standard_labels(self):
        np.savez(self.root / 'seis.npz', seismic=self.data)
        np.savez(self.root / 'labels.npz', fault_id=np.ones((2, 3, 4), np.uint16))
        data, labels = view_napari.load_run(self.root)
        np.testing.assert_array_equal(data, self.data)
        self.assertIn('fault_id', labels)


if __name__ == '__main__':
    unittest.main()
