"""Windowed executable entry point for the offline viewer."""
import json
import os
from pathlib import Path
import sys
import traceback

os.environ['QT_API'] = 'pyside6'
# The console uses multiprocessing; PyInstaller must divert child processes
# before parsing the application CLI or constructing another GUI.
if __name__ == '__main__':
    import multiprocessing
    multiprocessing.freeze_support()


def smoke(output, directory=None):
    import numpy as np
    from scripts.view_napari import build_viewer, load_run, runtime_tools
    from scripts.viewer_paths import notices_path
    from qtpy.QtCore import QEventLoop, QSettings, QTimer
    from qtpy.QtWidgets import QApplication
    from napari_svg import napari_write_image
    from xml.etree import ElementTree
    import tempfile

    report = {'runtime': runtime_tools().prepare_runtime(), 'checks': [], 'passed': False}
    viewer = None
    try:
        with tempfile.TemporaryDirectory(prefix='seisgen-smoke-') as tmp:
            root = Path(directory) if directory else Path(tmp)
            if directory:
                data, labels = load_run(root)
            else:
                data = np.linspace(-1, 1, 9*11*13, dtype=np.float32).reshape(9, 11, 13)
                labels = {'fault_id': np.zeros(data.shape, np.uint16),
                          'layer_id': np.ones(data.shape, np.uint8)}
                labels['fault_id'][:, 5, :] = 1
            settings = QSettings(str(Path(tmp)/'settings.ini'), QSettings.IniFormat)
            viewer = build_viewer(root, data, labels, show=True, settings=settings)
            controller = viewer._seisgen_controller
            QApplication.processEvents()
            report['shape'] = list(data.shape)
            for language in ('zh', 'en'):
                controller.set_language(language)
                for direction in range(3):
                    controller.set_orientation(direction)
                    viewer.dims.set_current_step(direction, data.shape[direction]//3)
                    QApplication.processEvents()
                report['checks'].append(language+' slices/labels/tooltips')
            for key in ('fault_id', 'layer_id'):
                if key in controller.layers:
                    layer = controller.layers[key]
                    layer.visible = not layer.visible
                    layer.opacity = 0.5
            # Use the shipped background import paths, including independently
            # located labels, rather than only constructing layers directly.
            import_root = Path(tmp)/'independent imports'
            import_root.mkdir()
            data_path = import_root/'任意数据.npy'
            mask_root = Path(tmp)/'separate labels'
            mask_root.mkdir()
            mask_path = mask_root/'strata.npz'
            small = np.zeros((6, 8, 10), np.float32)
            np.save(data_path, small)
            np.savez(mask_path, layer_id=np.ones(small.shape, np.uint8))

            def wait_for_import(start):
                loop = QEventLoop()
                timer = QTimer()
                timer.setSingleShot(True)
                timer.timeout.connect(loop.quit)
                controller.loaded.connect(loop.quit)
                controller.load_failed.connect(loop.quit)
                try:
                    start()
                    timer.start(15000)
                    if controller.loading:
                        loop.exec()
                    assert not controller.loading, 'Import did not finish'
                finally:
                    timer.stop()
                    controller.loaded.disconnect(loop.quit)
                    controller.load_failed.disconnect(loop.quit)

            wait_for_import(lambda: controller.open_data_file(data_path))
            assert set(controller.layers) == {'seismic'}
            imported_image = controller.layers['seismic']
            viewer.dims.set_current_step(1, 2)
            before = viewer.dims.current_step
            wait_for_import(lambda: controller.open_label_file(mask_path))
            assert controller.layers['seismic'] is imported_image
            assert viewer.dims.current_step == before
            assert controller.layers['layer_id'].data.shape == small.shape
            assert controller.layers['layer_id'].visible
            report['checks'].append('independent data/label imports preserve current view')
            bool_path = mask_root/'binary fault.npz'
            bool_mask = np.zeros(small.shape, bool)
            bool_mask[1, 2, 3] = True
            np.savez(bool_path, arr_0=bool_mask)
            wait_for_import(lambda: controller.open_label_file(
                bool_path, key='arr_0', kind='fault_id'))
            bool_layer = controller.layers['fault_id']
            assert bool_layer.data.dtype == np.uint8
            assert bool_layer.data[1, 2, 3] == 1 and bool_layer.data.sum() == 1
            assert bool_layer.data.flags.writeable
            bool_layer.paint((0, 0, 0), 3)
            assert bool_layer.data[0, 0, 0] == 3
            report['checks'].append('boolean mask labels become editable integer IDs')
            # Resume the full-volume export checks using the original input.
            controller.replace_data(root, data, labels)
            image = controller.layers['seismic']
            from napari.layers import Image
            sliced = Image(np.asarray(data[:, data.shape[1]//2, :]), rgb=False)
            array, metadata, _ = sliced.as_layer_data_tuple()
            path = str(Path(tmp)/'export.svg')
            napari_write_image(path, array, metadata)
            assert ElementTree.parse(path).find('.//{http://www.w3.org/2000/svg}image') is not None
            report['checks'].append('SVG export without lxml')
            import npe2
            assert npe2.PluginManager.instance().get_manifest('napari') is not None
            sliced.save(str(Path(tmp)/'builtin.tif'))
            import tifffile
            assert tifffile.imread(Path(tmp)/'builtin.tif').shape == array.shape
            report['checks'].append('built-in reader/writer plugin')
            # Exercise 3D rendering without risking GPU limits on a full 400-cube.
            controller.replace_data(Path(tmp), np.zeros((12, 14, 16), np.float32),
                                    {'fault_id': np.ones((12, 14, 16), np.uint16)})
            viewer.dims.ndisplay = 3
            QApplication.processEvents()
            screenshot = viewer.screenshot(canvas_only=True)
            assert screenshot.ndim == 3 and screenshot.size > 0
            report['checks'].append('3D volume render')
            viewer.dims.ndisplay = 2
            png_path = controller.export_png(Path(tmp)/'smoke.capture.v1')
            assert png_path == Path(tmp)/'smoke.capture.v1.png' and png_path.read_bytes()[:8] == b'\x89PNG\r\n\x1a\n'
            report['checks'].append('canvas PNG export')
            viewer.add_points(np.array([[1, 2, 3]]))
            viewer.add_shapes([np.array([[1, 2], [2, 4], [4, 2]])], ndim=2, shape_type='polygon')
            controller.layers['fault_id'].paint((1, 2, 3), 7)
            assert controller.layers['fault_id'].data[1, 2, 3] == 7
            report['checks'].append('points/shapes/label editing')
            console = viewer.window._qt_viewer.console
            assert console is not None
            console.kernel_manager.kernel.shell.run_cell('seisgen_smoke_result = 6 * 7')
            assert console.kernel_manager.kernel.shell.user_ns['seisgen_smoke_result'] == 42
            report['checks'].append('interactive console execution')
            assert notices_path().is_file(), str(notices_path())
            report['checks'].append('bundled licenses')
            report['qt_modules'] = sorted(n for n in sys.modules if n.startswith('PySide6.Qt'))
            report['passed'] = True
    except Exception:
        report['error'] = traceback.format_exc()
    finally:
        if viewer is not None:
            viewer.close()
            QApplication.processEvents()
        Path(output).write_text(json.dumps(report, indent=2), encoding='utf-8')
    return 0 if report['passed'] else 1


def main():
    if '--smoke-test' in sys.argv:
        index = sys.argv.index('--smoke-test')
        output = sys.argv[index+1]
        directory = sys.argv[index+2] if len(sys.argv) > index+2 else None
        return smoke(output, directory)
    from scripts.view_napari import main as run
    run()
    return 0


if __name__ == '__main__':
    try:
        raise SystemExit(main())
    except Exception:
        details = traceback.format_exc()
        from PySide6.QtWidgets import QApplication, QMessageBox
        app = QApplication.instance() or QApplication(sys.argv)
        from scripts.viewer_brand import NAME_ZH
        QMessageBox.critical(None, NAME_ZH, details)
        raise SystemExit(1)
