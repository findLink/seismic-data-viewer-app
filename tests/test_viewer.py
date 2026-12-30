"""GUI regressions: run with the viewer's NumPy/napari/Qt dependencies."""
import tempfile
import unittest
from importlib.util import find_spec
from pathlib import Path
from unittest.mock import patch

import numpy as np
from scripts.view_napari import build_viewer, load_run

GUI_AVAILABLE = all(find_spec(name) is not None for name in ("napari", "qtpy", "PySide6"))
if GUI_AVAILABLE:
    from qtpy.QtCore import QEventLoop, QSettings, QTimer
    from qtpy.QtWidgets import QApplication, QLabel, QMessageBox


@unittest.skipUnless(GUI_AVAILABLE, "Install the viewer's napari/Qt dependencies for GUI tests")
class ViewerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from scripts.view_napari import runtime_tools
        runtime_tools().prepare_runtime()

    def test_runtime_uses_pyside6(self):
        import qtpy
        self.assertEqual(qtpy.API_NAME, "PySide6")
        self.assertIsNone(find_spec("PyQt6"))
        self.assertIsNone(find_spec("PySide6.QtCharts"))

    def test_viewer_name_follows_language_after_data_replacement(self):
        c = self.make_viewer()
        c.set_language('zh')
        self.assertIn('地震数据查看器', self.viewer.title)
        c.set_language('en')
        self.assertIn('Seismic Data Viewer', self.viewer.title)
        c.replace_data(self.root / 'second volume', self.volume, self.labels)
        self.assertIn('Seismic Data Viewer', self.viewer.title)
        self.assertIn('second volume', self.viewer.title)
        c.set_language('zh')
        self.assertIn('地震数据查看器', self.viewer.title)
        self.assertIn('second volume', self.viewer.title)

    def test_xml_xslt_and_svg_export_after_resource_removal(self):
        from xml.etree import ElementTree
        from napari.layers import Image
        from napari_svg import napari_write_image
        if find_spec('lxml') is not None:
            from lxml import etree
            self.assertIsNone(find_spec("lxml.isoschematron"))
            document = etree.XML(b'<root><value>7</value></root>')
            self.assertEqual(document.xpath('string(value)'), '7')
            transform = etree.XSLT(etree.XML(b'''<xsl:stylesheet version="1.0"
            xmlns:xsl="http://www.w3.org/1999/XSL/Transform">
            <xsl:template match="/"><out><xsl:value-of select="root/value"/></out></xsl:template>
            </xsl:stylesheet>'''))
            self.assertEqual(transform(document).getroot().text, '7')
        layer = Image(self.volume[:, 3, :], rgb=False)
        data, metadata, _ = layer.as_layer_data_tuple()
        path = str(self.root / 'export.svg')
        self.assertEqual(napari_write_image(path, data, metadata), path)
        svg = ElementTree.parse(path)
        self.assertIsNotNone(svg.find('.//{http://www.w3.org/2000/svg}image'))

    def test_license_notice_button_language_and_local_path(self):
        c = self.make_viewer()
        c.set_language("en")
        self.assertIn("Third-party", c.licenses_button.text())
        with patch("scripts.viewer_ui.QDesktopServices.openUrl", return_value=True) as open_url:
            c.show_licenses()
        self.assertTrue(open_url.call_args.args[0].toLocalFile().endswith("THIRD_PARTY_NOTICES.txt"))
        c.set_language("zh")
        self.assertIn("第三方", c.licenses_button.text())

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.settings = QSettings(str(self.root / "preferences.ini"), QSettings.IniFormat)
        self.volume = np.arange(5 * 7 * 9, dtype=np.float32).reshape(5, 7, 9)
        self.labels = {"fault_id": np.ones(self.volume.shape, np.uint16)}
        self.viewer = None

    def tearDown(self):
        if self.viewer is not None:
            self.viewer.close()
        if GUI_AVAILABLE and QApplication.instance():
            QApplication.processEvents()
        self.temp.cleanup()

    def make_viewer(self):
        self.viewer = build_viewer(self.root, self.volume, self.labels,
                                   show=False, settings=self.settings)
        return self.viewer._seisgen_controller

    def test_language_switch_preserves_coordinates_visibility_and_enum_values(self):
        c = self.make_viewer()
        self.viewer.dims.set_current_step(1, 2)
        c.layers["fault_id"].visible = False
        controls = self.viewer.window._qt_viewer.controls.widgets[c.layers["seismic"]]
        blend = controls._opacity_blending_controls.blend_combobox
        blend.setCurrentIndex(1)
        before = (self.viewer.dims.current_step, c.layers["seismic"].blending)
        for language in ("en", "zh", "en", "zh"):
            c.set_language(language)
            self.assertEqual(before, (self.viewer.dims.current_step,
                                      c.layers["seismic"].blending))
            self.assertFalse(c.layers["fault_id"].visible)
        self.assertEqual(c.layers["seismic"].name, "地震")
        opacity = next(x for x in controls.findChildren(QLabel) if x.text() == "不透明度：")
        self.assertIn("透明", opacity.toolTip())
        c.set_language("en")
        self.assertEqual(c.layers["seismic"].name, "Seismic")
        self.assertIn("opacity", opacity.text())
        self.assertIn("transparent", opacity.toolTip())

    def test_reopen_replaces_volume_and_shortcuts_follow_new_layers(self):
        c = self.make_viewer()
        changed = np.zeros((3, 4, 8), np.float32)
        c.replace_data(self.root / "second", changed,
                       {"layer_id": np.ones(changed.shape, np.uint8)})
        self.assertEqual(len(self.viewer.layers), 2)
        self.assertEqual(c.layers["seismic"].data.shape, changed.shape)
        self.assertEqual(self.viewer.dims.current_step, (1, 2, 4))
        self.assertNotIn("fault_id", c.layers)
        binding = next(k for k in self.viewer.keymap if str(k).lower() == "l")
        self.viewer.keymap[binding](self.viewer)
        self.assertTrue(c.layers["layer_id"].visible)

    def test_invalid_folder_keeps_current_volume(self):
        c = self.make_viewer()
        old = c.layers["seismic"]
        bad = self.root / "bad"
        bad.mkdir()
        np.save(bad / "seis.npy", self.volume)
        np.savez(bad / "labels.npz", fault_id=np.ones((2, 2, 2), np.uint16))
        with self.assertRaisesRegex(ValueError, "shape|!="):
            load_run(bad)
        self.assertIs(c.layers["seismic"], old)

    def test_unlabelled_npy_folder_and_saved_language(self):
        np.save(self.root / "seis.npy", self.volume)
        volume, labels = load_run(self.root)
        np.testing.assert_array_equal(volume, self.volume)
        self.assertEqual(labels, {})
        c = self.make_viewer()
        c.set_language("en")
        self.assertEqual(self.settings.value("language"), "en")

    def test_icon_help_in_both_languages_and_after_3d_switch(self):
        c = self.make_viewer()
        buttons = self.viewer.window._qt_viewer.viewerButtons
        for lang, word in (("en", "3D"), ("zh", "三维")):
            c.set_language(lang)
            self.viewer.dims.ndisplay = 3
            QApplication.processEvents()
            self.assertIn(word, buttons.ndisplayButton.toolTip())
            self.assertTrue(buttons.gridViewButton.toolTip())
            self.viewer.dims.ndisplay = 2

    def wait_for_load(self, controller):
        loop = QEventLoop()
        controller.loaded.connect(loop.quit)
        controller.load_failed.connect(loop.quit)
        timeout = QTimer()
        timeout.setSingleShot(True)
        timeout.timeout.connect(loop.quit)
        timeout.start(10000)
        loop.exec()
        self.assertFalse(controller.loading, "Background loader did not finish")

    def test_folder_selection_and_background_loading(self):
        c = self.make_viewer()
        other = self.root / "其他数据 other folder"
        other.mkdir()
        data = np.zeros((3, 6, 11), np.float32)
        np.savez(other / "seis.npz", seismic=data)
        np.savez(other / "labels.npz", layer_id=np.ones(data.shape, np.uint8))
        with patch("scripts.viewer_ui.QFileDialog.getExistingDirectory", return_value=str(other)):
            c.choose_directory()
        self.wait_for_load(c)
        self.assertEqual(c.directory, other)
        self.assertEqual(c.layers["seismic"].data.shape, data.shape)
        self.assertEqual(c.settings.value("last_directory"), str(other))

    def test_background_error_keeps_data_and_cancel_does_nothing(self):
        c = self.make_viewer()
        old = c.layers["seismic"]
        with patch("scripts.viewer_ui.QFileDialog.getExistingDirectory", return_value=""):
            c.choose_directory()
        self.assertIs(c.layers["seismic"], old)
        with patch.object(QMessageBox, "warning") as warning:
            c.open_directory(self.root / "missing")
            self.wait_for_load(c)
        self.assertTrue(warning.called)
        self.assertIs(c.layers["seismic"], old)
        self.assertTrue(c.open_button.isEnabled())

    def test_independent_data_then_labels_preserve_slice_and_image_settings(self):
        c = self.make_viewer()
        data_path = self.root / 'new volume.npy'
        label_path = self.root / 'separate mask.npy'
        np.save(data_path, self.volume)
        np.save(label_path, np.full(self.volume.shape, 4, np.uint16))
        self.assertTrue(hasattr(c, 'choose_data_file'), 'Data file chooser is missing')
        with patch('scripts.viewer_ui.QFileDialog.getOpenFileName', return_value=(str(data_path), '')):
            c.choose_data_file()
        self.wait_for_load(c)
        self.assertEqual(set(c.layers), {'seismic'})
        image = c.layers['seismic']
        image.contrast_limits = (3, 14)
        self.viewer.dims.set_current_step(1, 2)
        before = (self.viewer.dims.current_step, tuple(image.contrast_limits))
        with patch('scripts.viewer_ui.QFileDialog.getOpenFileName', return_value=(str(label_path), '')), \
                patch('scripts.viewer_ui.QInputDialog.getItem', return_value=('Strata', True)):
            c.set_language('en')
            c.choose_label_file()
        self.wait_for_load(c)
        self.assertIs(c.layers['seismic'], image)
        self.assertEqual((self.viewer.dims.current_step, tuple(image.contrast_limits)), before)
        self.assertEqual(set(c.layers), {'seismic', 'layer_id'})
        self.assertTrue(c.layers['layer_id'].visible)
        self.assertIn('separate mask', c.path_label.text())
        c.layers['layer_id'].paint((1, 2, 3), 7)
        self.assertEqual(c.layers['layer_id'].data[1, 2, 3], 7)

    def test_boolean_fault_mask_imports_and_supports_label_editing(self):
        c = self.make_viewer()
        path = self.root / 'binary fault.npz'
        mask = np.zeros(self.volume.shape, bool)
        mask[1:3, 2, :] = True
        np.savez(path, arr_0=mask)
        with patch('scripts.viewer_ui.QFileDialog.getOpenFileName', return_value=(str(path), '')), \
                patch('scripts.viewer_ui.QInputDialog.getItem', return_value=('Faults', True)):
            c.set_language('en')
            c.choose_label_file()
        self.wait_for_load(c)
        faults = c.layers['fault_id']
        self.assertEqual(faults.data.dtype, np.uint8)
        self.assertTrue(faults.data.flags.writeable)
        np.testing.assert_array_equal(faults.data, mask.astype(np.uint8))
        faults.paint((0, 0, 0), 5)
        self.assertEqual(faults.data[0, 0, 0], 5)
        np.testing.assert_array_equal(np.load(path)['arr_0'], mask)

    def test_replace_data_normalizes_boolean_labels_for_editing(self):
        c = self.make_viewer()
        data = np.zeros((3, 4, 6), np.float32)
        mask = np.zeros(data.shape, bool)
        mask[1, 2, 3] = True
        c.replace_data(self.root / 'boolean api volume', data, {'fault_id': mask})
        faults = c.layers['fault_id']
        self.assertEqual(faults.data.dtype, np.uint8)
        self.assertTrue(faults.data.flags.writeable)
        np.testing.assert_array_equal(faults.data, mask.astype(np.uint8))
        faults.paint((0, 0, 0), 2)
        self.assertEqual(faults.data[0, 0, 0], 2)
        self.assertFalse(mask[0, 0, 0])

    def test_invalid_label_file_preserves_existing_layers_and_controls(self):
        c = self.make_viewer()
        path = self.root / 'bad mask.npy'
        np.save(path, np.ones((2, 2, 2), np.uint8))
        before = dict(c.layers)
        self.assertTrue(hasattr(c, 'open_label_file'), 'Label file import is missing')
        with patch.object(QMessageBox, 'warning'):
            c.open_label_file(path)
            self.wait_for_load(c)
        self.assertEqual(c.layers, before)
        self.assertTrue(c.data_button.isEnabled())
        self.assertTrue(c.label_button.isEnabled())

    def test_import_controls_language_cancel_and_labels_require_data(self):
        self.viewer = build_viewer(show=False, settings=self.settings)
        c = self.viewer._seisgen_controller
        self.assertTrue(hasattr(c, 'label_button'), 'Label import control is missing')
        self.assertFalse(c.label_button.isEnabled())
        for language, data_word, label_word in [('zh', '数据', '标签'), ('en', 'data', 'labels')]:
            c.set_language(language)
            self.assertIn(data_word, c.data_button.text())
            self.assertIn(label_word, c.label_button.text())
            self.assertTrue(c.data_button.toolTip())
            self.assertTrue(c.label_button.toolTip())
        with patch('scripts.viewer_ui.QFileDialog.getOpenFileName', return_value=('', '')):
            c.choose_data_file()
        self.assertFalse(c.loading)
        self.assertFalse(c.layers)

    def test_npz_array_selection_and_cancel_keep_the_previous_volume(self):
        c = self.make_viewer()
        path = self.root / 'multiple arrays.npz'
        np.savez(path, first=self.volume, second=self.volume + 8)
        old = c.layers['seismic']
        with patch('scripts.viewer_ui.QFileDialog.getOpenFileName', return_value=(str(path), '')), \
                patch('scripts.viewer_ui.QInputDialog.getItem', return_value=('', False)):
            c.choose_data_file()
        self.assertIs(c.layers['seismic'], old)
        self.assertFalse(c.loading)
        with patch('scripts.viewer_ui.QFileDialog.getOpenFileName', return_value=(str(path), '')), \
                patch('scripts.viewer_ui.QInputDialog.getItem', return_value=('second', True)):
            c.choose_data_file()
        self.wait_for_load(c)
        np.testing.assert_array_equal(c.layers['seismic'].data, self.volume + 8)

    def test_label_only_replacement_keeps_other_labels_and_user_layers(self):
        c = self.make_viewer()
        other = self.viewer.add_points(np.array([[1, 2, 3]]))
        faults = c.layers['fault_id']
        faults.visible = False
        path = self.root / 'strata.npz'
        np.savez(path, layer_id=np.full(self.volume.shape, 3, np.uint8))
        c.open_label_file(path)
        self.wait_for_load(c)
        self.assertIs(c.layers['fault_id'], faults)
        self.assertFalse(faults.visible)
        self.assertIn(other, self.viewer.layers)
        strata = c.layers['layer_id']
        strata.visible = False
        strata.opacity = .2
        np.savez(path, layer_id=np.full(self.volume.shape, 8, np.uint8))
        c.open_label_file(path)
        self.wait_for_load(c)
        self.assertFalse(c.layers['layer_id'].visible)
        self.assertEqual(c.layers['layer_id'].opacity, .2)
        np.testing.assert_array_equal(c.layers['layer_id'].data, np.full(self.volume.shape, 8))

    def test_all_menus_and_dropdown_displays_localize_and_restore_english(self):
        from scripts.viewer_help import combo_display_text, translate_option
        c = self.make_viewer()
        c.set_language("zh")
        menubar = self.viewer.window._qt_window.menuBar()
        menus = [a.menu() for a in menubar.actions() if a.menu() is not None]
        menu_titles = [m.title().replace("&", "") for m in menus]
        for expected in ("文件", "视图", "图层", "窗口", "插件", "帮助"):
            self.assertIn(expected, menu_titles)
        file_menu = next(m for m in menus if m.title().replace("&", "") == "文件")
        file_items = [a.text().replace("&", "") for a in file_menu.actions() if not a.isSeparator()]
        self.assertIn("保存截图…", file_items)
        self.assertIn("偏好设置", file_items)
        controls = self.viewer.window._qt_viewer.controls.widgets[c.layers["seismic"]]
        blend = controls._opacity_blending_controls.blend_combobox
        self.assertEqual(blend.currentText(), "translucent")
        self.assertEqual(combo_display_text(blend, "zh"), "透明混合")
        blend.setCurrentText("opaque")
        self.assertEqual(c.layers["seismic"].blending, "opaque")
        self.assertEqual(combo_display_text(blend, "zh"), "不透明")
        c.set_language("en")
        en_titles = [m.title().replace("&", "") for m in menus]
        for expected in ("File", "View", "Layers", "Window", "Plugins", "Help"):
            self.assertIn(expected, en_titles)
        en_file_items = [a.text().replace("&", "") for a in file_menu.actions() if not a.isSeparator()]
        self.assertIn("Save Screenshot...", en_file_items)
        self.assertIn("Preferences", en_file_items)
        self.assertEqual(combo_display_text(blend, "en"), "opaque")
        self.assertEqual(translate_option("nearest", "zh"), "最近邻")
        self.assertEqual(translate_option("nearest", "en"), "nearest")

    def test_preferences_dialog_localizes_fields_and_syncs_language_selector(self):
        from napari._qt.dialogs.preferences_dialog import PreferencesDialog
        from qtpy.QtWidgets import QComboBox
        c = self.make_viewer()
        c.set_language("zh")
        dlg = PreferencesDialog(parent=self.viewer.window._qt_window)
        c.help.localize_preferences_dialog(dlg)
        try:
            self.assertEqual(dlg.windowTitle(), "偏好设置")
            nav_items = [dlg._list.item(i).text() for i in range(dlg._list.count())]
            self.assertIn("应用程序", nav_items)
            self.assertIn("外观", nav_items)
            lang_box = dlg.findChild(QComboBox, "seisgen_pref_language")
            self.assertIsNotNone(lang_box)
            self.assertEqual(lang_box.currentIndex(), 0)
            lang_box.setCurrentIndex(1)
            self.assertEqual(c.language, "en")
            self.assertEqual(dlg.windowTitle(), "Preferences")
            en_nav = [dlg._list.item(i).text() for i in range(dlg._list.count())]
            self.assertIn("Application", en_nav)
            self.assertIn("Appearance", en_nav)
        finally:
            dlg.close()

    def test_english_mode_has_no_residual_chinese_in_panel_labels(self):
        c = self.make_viewer()
        c.set_language("en")
        for widget in c.panel.findChildren(QLabel):
            self.assertFalse(
                any("\u4e00" <= ch <= "\u9fff" for ch in widget.text()),
                widget.text(),
            )

    def test_quick_checkboxes_slice_readout_and_center_button_sync_with_viewer(self):
        c = self.make_viewer()
        self.assertTrue(c.fault_checkbox.isEnabled())
        self.assertTrue(c.fault_checkbox.isChecked())
        self.assertFalse(c.strata_checkbox.isEnabled())
        c.fault_checkbox.setChecked(False)
        self.assertFalse(c.layers["fault_id"].visible)
        c.toggle_label("fault_id")
        self.assertTrue(c.fault_checkbox.isChecked())
        self.viewer.dims.set_current_step(1, 0)
        self.assertIn("0", c.slice_label.text())
        c.center_current_slice()
        self.assertEqual(self.viewer.dims.current_step[1], self.volume.shape[1] // 2)
        self.viewer.layers.remove(c.layers["fault_id"])
        self.assertFalse(c.fault_checkbox.isEnabled())
        self.assertFalse(c.fault_checkbox.isChecked())

    def test_export_png_button_state_cancel_auto_extension_and_valid_file(self):
        empty_viewer = build_viewer(show=False, settings=self.settings)
        try:
            empty_ctrl = empty_viewer._seisgen_controller
            self.assertFalse(empty_ctrl.export_png_button.isEnabled())
        finally:
            empty_viewer.close()
        c = self.make_viewer()
        self.assertTrue(c.export_png_button.isEnabled())
        self.assertTrue(c.default_export_filename().endswith(".png"))
        with patch("scripts.viewer_ui.QFileDialog.getSaveFileName", return_value=("", "")):
            self.assertIsNone(c.choose_export_png())
        target_no_ext = self.root / "slice_capture"
        with patch("scripts.viewer_ui.QFileDialog.getSaveFileName", return_value=(str(target_no_ext), "")):
            saved = c.choose_export_png()
        self.assertEqual(saved, self.root / "slice_capture.png")
        self.assertTrue(saved.is_file())
        self.assertEqual(saved.read_bytes()[:8], b"\x89PNG\r\n\x1a\n")

    def test_drag_and_drop_loads_valid_paths_and_rejects_invalid_without_losing_data(self):
        c = self.make_viewer()
        old = c.layers["seismic"]
        bad_txt = self.root / "notes.txt"
        bad_txt.write_text("not seismic", encoding="utf-8")
        with patch.object(QMessageBox, "warning") as warn:
            self.assertFalse(c.handle_dropped_paths([bad_txt]))
        self.assertTrue(warn.called)
        self.assertIs(c.layers["seismic"], old)
        new_vol = np.ones((4, 6, 8), dtype=np.float32)
        good_npy = self.root / "dropped.npy"
        np.save(good_npy, new_vol)
        with patch("scripts.viewer_ui.QInputDialog.getItem", return_value=("Seismic data", True)):
            c.set_language("en")
            self.assertTrue(c.handle_dropped_paths([good_npy]))
        self.wait_for_load(c)
        self.assertEqual(c.layers["seismic"].data.shape, (4, 6, 8))

    def test_export_png_preserves_dotted_filenames(self):
        c = self.make_viewer()
        saved = c.export_png(self.root / "line_1.2")
        self.assertEqual(saved, self.root / "line_1.2.png")
        self.assertTrue(saved.is_file())

    def test_drop_event_defers_handling_asynchronously(self):
        from qtpy.QtCore import QMimeData, QPointF, Qt, QUrl
        from qtpy.QtGui import QDropEvent
        c = self.make_viewer()
        mime = QMimeData()
        target = self.root / "async_drop.npy"
        np.save(target, np.zeros((3, 4, 5), np.float32))
        mime.setUrls([QUrl.fromLocalFile(str(target))])
        drop = QDropEvent(
            QPointF(10, 10), Qt.DropAction.CopyAction, mime,
            Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier,
        )
        calls = []
        with patch.object(c, "handle_dropped_paths", side_effect=lambda p: calls.append(p)):
            handled = c.eventFilter(self.viewer.window._qt_window, drop)
            self.assertTrue(handled)
            self.assertEqual(calls, [], "handle_dropped_paths must not block synchronously inside Drop")
            QApplication.processEvents()
            self.assertEqual(calls, [[target]])

    def test_child_dialogs_deleted_dialogs_and_preference_table_headers(self):
        import shiboken6
        from napari._qt.dialogs.preferences_dialog import PreferencesDialog
        from qtpy.QtWidgets import QDialog, QTableWidget
        c = self.make_viewer()
        c.set_language("zh")
        child_dlg = QDialog(self.viewer.window._qt_viewer)
        child_dlg.setWindowTitle("Save screenshot")
        child_dlg.show()
        QApplication.processEvents()
        self.assertEqual(child_dlg.windowTitle(), "保存截图")
        child_dlg.close()

        transient = QDialog(self.viewer.window._qt_viewer)
        transient.setWindowTitle("Save screenshot")
        transient.show()
        shiboken6.delete(transient)
        QApplication.processEvents()

        pref = PreferencesDialog(parent=self.viewer.window._qt_window)
        c.help.localize_preferences_dialog(pref)
        try:
            headers_zh = [
                t.horizontalHeaderItem(i).text()
                for t in pref.findChildren(QTableWidget)
                for i in range(t.columnCount())
                if t.horizontalHeaderItem(i) and t.horizontalHeaderItem(i).text()
            ]
            self.assertIn("操作", headers_zh)
            self.assertIn("快捷键", headers_zh)
            c.set_language("en")
            headers_en = [
                t.horizontalHeaderItem(i).text()
                for t in pref.findChildren(QTableWidget)
                for i in range(t.columnCount())
                if t.horizontalHeaderItem(i) and t.horizontalHeaderItem(i).text()
            ]
            self.assertIn("Action", headers_en)
            self.assertIn("Keybinding", headers_en)
        finally:
            pref.close()

    def test_closed_controller_ignores_late_layer_button_updates(self):
        import shiboken6
        c = self.make_viewer()
        c.closed = True
        shiboken6.delete(c.open_button)
        c._on_layers_changed()
        c._update_import_buttons()

    def test_window_menu_toggles_data_browser_and_dock_has_no_destructive_close_button(self):
        from qtpy.QtCore import Qt
        from qtpy.QtTest import QTest
        self.viewer = build_viewer(
            self.root, self.volume, self.labels,
            show=True, settings=self.settings, language="zh",
        )
        c = self.viewer._seisgen_controller
        QApplication.processEvents()
        tb = c.dock.titleBarWidget()
        self.assertFalse(hasattr(tb, "close_button"), "Data browser must not have a destructive close button")

        # Real mouse click on eye (hide) button hides panel without destroying it
        QTest.mouseClick(tb.hide_button, Qt.MouseButton.LeftButton)
        QApplication.processEvents()
        self.assertFalse(c.dock.isVisible())

        # Still present in QMainWindow dock popup menu
        popup = self.viewer.window._qt_window.createPopupMenu()
        popup_titles = [a.text().replace("&", "") for a in popup.actions() if a.text()]
        self.assertIn("数据浏览", popup_titles)

        # Present and functional in top-bar 窗口 (Window) menu
        win_menu = self.viewer.window.window_menu
        win_menu.aboutToShow.emit()
        browse_act = next(
            (a for a in win_menu.actions() if a.text().replace("&", "") == "数据浏览"),
            None,
        )
        self.assertIsNotNone(browse_act, "数据浏览 missing from 窗口 menu")
        self.assertFalse(browse_act.isChecked())
        browse_act.trigger()
        QApplication.processEvents()
        self.assertTrue(c.dock.isVisible())
        win_menu.aboutToShow.emit()
        self.assertTrue(browse_act.isChecked())

        # Real mouse click on float button preserves Chinese title and localized tooltip
        ctrl_dock = self.viewer.window._qt_viewer.dockLayerControls
        QTest.mouseClick(ctrl_dock.titleBarWidget().float_button, Qt.MouseButton.LeftButton)
        QApplication.processEvents()
        self.assertEqual(ctrl_dock.titleBarWidget().title.text(), "图层控制")
        self.assertNotIn("dock this panel", ctrl_dock.titleBarWidget().float_button.toolTip())
        QTest.mouseClick(ctrl_dock.titleBarWidget().float_button, Qt.MouseButton.LeftButton)
        QApplication.processEvents()
        self.assertEqual(ctrl_dock.titleBarWidget().title.text(), "图层控制")

    def test_mouse_simulation_across_controls_context_menus_and_layer_toolbars(self):
        from napari._app_model.constants import MenuId
        from napari._qt._qapp_model import build_qmodel_menu
        from qtpy.QtCore import Qt
        from qtpy.QtTest import QTest
        from qtpy.QtWidgets import QAbstractButton, QPushButton, QScrollArea
        self.viewer = build_viewer(
            self.root, self.volume,
            {"fault_id": np.ones(self.volume.shape, np.uint8),
             "layer_id": np.zeros(self.volume.shape, np.uint8)},
            show=True, settings=self.settings, language="zh",
        )
        c = self.viewer._seisgen_controller
        QApplication.processEvents()

        scroll = c.panel.findChild(QScrollArea)
        self.assertEqual(scroll.horizontalScrollBarPolicy(), Qt.ScrollBarPolicy.ScrollBarAlwaysOff)

        # Mouse clicks on quick controls
        QTest.mouseClick(c.fault_checkbox, Qt.MouseButton.LeftButton)
        QApplication.processEvents()
        self.assertFalse(c.layers["fault_id"].visible)
        QTest.mouseClick(c.strata_checkbox, Qt.MouseButton.LeftButton)
        QApplication.processEvents()
        self.assertTrue(c.layers["layer_id"].visible)
        self.viewer.dims.set_current_step(1, 0)
        QTest.mouseClick(c.center_slice_button, Qt.MouseButton.LeftButton)
        QApplication.processEvents()
        self.assertEqual(self.viewer.dims.current_step[1], self.volume.shape[1] // 2)

        # Recursive localization of nested right-click context submenus
        ctx_menu = build_qmodel_menu(MenuId.LAYERLIST_CONTEXT, parent=self.viewer.window._qt_window)
        ctx_menu.show()
        QApplication.processEvents()
        nested_texts = [
            sub_act.text()
            for act in ctx_menu.actions() if act.menu()
            for sub_act in act.menu().actions() if not sub_act.isSeparator()
        ]
        ctx_menu.close()
        self.assertIn("转换为 uint8", nested_texts)
        self.assertIn("最大值投影 (max)", nested_texts)

        # Labels 'new' button & Points/Shapes mode tooltips localize and revert
        self.viewer.layers.selection.active = c.layers["fault_id"]
        QApplication.processEvents()
        lbl_ctrl = self.viewer.window._qt_viewer.controls.widgets[c.layers["fault_id"]]
        btn_texts = [b.text() for b in lbl_ctrl.findChildren(QPushButton)]
        self.assertIn("新建", btn_texts)
        pts = self.viewer.add_points(np.array([[1, 2, 3]]))
        self.viewer.layers.selection.active = pts
        QApplication.processEvents()
        pts_ctrl = self.viewer.window._qt_viewer.controls.widgets[pts]
        self.assertTrue(any("添加新标记点" in b.toolTip() for b in pts_ctrl.findChildren(QAbstractButton)))
        self.assertFalse(any("Add points" in b.toolTip() for b in pts_ctrl.findChildren(QAbstractButton)))
        c.set_language("en")
        QApplication.processEvents()
        self.assertIn("new", [b.text() for b in lbl_ctrl.findChildren(QPushButton)])
        self.assertTrue(any("Add points" in b.toolTip() for b in pts_ctrl.findChildren(QAbstractButton)))


if __name__ == "__main__":
    unittest.main()
