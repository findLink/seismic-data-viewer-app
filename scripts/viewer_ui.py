"""Independent file/folder imports, drag-and-drop, quick controls, PNG export and background loading."""
from pathlib import Path

import numpy as np
from qtpy.QtCore import (
    QEvent, QObject, QRunnable, QSettings, QSignalBlocker, QThreadPool, QTimer, Qt, QUrl, Signal,
)
from qtpy.QtWidgets import (
    QCheckBox, QComboBox, QFileDialog, QGroupBox, QHBoxLayout, QInputDialog,
    QLabel, QMessageBox, QProgressBar, QPushButton, QScrollArea, QVBoxLayout, QWidget,
)
from qtpy.QtGui import QDesktopServices, QIcon, QKeySequence, QShortcut

if __package__:
    from .viewer_help import LocalizedHelp
    from .view_napari import load_run, load_data_file, load_label_file, validate_labels
    from .viewer_brand import display_name
    from .viewer_paths import asset_path
else:
    from viewer_help import LocalizedHelp
    from view_napari import load_run, load_data_file, load_label_file, validate_labels
    from viewer_brand import display_name
    from viewer_paths import asset_path


class LoadSignals(QObject):
    loaded = Signal(object, object, object)
    failed = Signal(str)


class LoadTask(QRunnable):
    def __init__(self, path, *, mode='folder', key=None, kind='fault_id', shape=None):
        super().__init__()
        self.path = Path(path)
        self.mode, self.key, self.kind, self.shape = mode, key, kind, shape
        self.signals = LoadSignals()

    def run(self):
        try:
            if self.mode == 'folder':
                seismic, labels = load_run(self.path)
            elif self.mode == 'data':
                seismic, labels = load_data_file(self.path, self.key), {}
            else:
                seismic = None
                labels = load_label_file(self.path, self.shape, key=self.key, kind=self.kind)
        except Exception as exc:
            self.signals.failed.emit(str(exc))
        else:
            self.signals.loaded.emit(self.path, seismic, labels)


class ViewerController(QObject):
    loaded = Signal()
    load_failed = Signal(str)
    ORDERS = ((0, 2, 1), (1, 2, 0), (2, 0, 1))

    def __init__(self, viewer, *, settings=None, language=None):
        super().__init__(viewer.window._qt_window)
        self.viewer = viewer
        viewer._seisgen_controller = self
        qt_window = self.viewer.window._qt_window
        qt_window.setWindowIcon(QIcon(str(asset_path('app-icon.png'))))
        self.settings = settings if settings is not None else QSettings("seisgen", "viewer")
        self.language = language or str(self.settings.value("language", "zh"))
        if self.language not in ("zh", "en"):
            self.language = "zh"
        self.layers = {}
        self.directory = None
        self.data_path = None
        self.label_paths = {}
        self.loading = False
        self.task = None
        self.closed = False
        qt_window.destroyed.connect(self._closed)
        self.help = LocalizedHelp(viewer, on_language_change=self.set_language)
        self.help_timer = QTimer(self)
        self.help_timer.setSingleShot(True)
        self.help_timer.timeout.connect(self.refresh_help)

        self.panel = QWidget()
        self.panel.setObjectName("seisgen_control_panel")
        self.panel.setMinimumWidth(285)
        self.panel.setMaximumWidth(400)
        outer_layout = QVBoxLayout(self.panel)
        outer_layout.setContentsMargins(6, 6, 6, 6)
        outer_layout.setSpacing(8)

        scroll = QScrollArea(self.panel)
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        content = QWidget(scroll)
        layout = QVBoxLayout(content)
        layout.setContentsMargins(2, 2, 2, 2)
        layout.setSpacing(10)

        # Top language selector bar
        lang_row = QHBoxLayout()
        self.language_label = QLabel()
        self.language_combo = QComboBox()
        self.language_combo.setProperty("seisgen_custom_combo", True)
        self.language_combo.addItems(["中文", "English"])
        lang_row.addWidget(self.language_label)
        lang_row.addWidget(self.language_combo, 1)
        layout.addLayout(lang_row)

        # Group 1: Data & Labels import
        self.import_group = QGroupBox()
        import_layout = QVBoxLayout(self.import_group)
        import_layout.setSpacing(6)
        file_btn_row = QHBoxLayout()
        self.data_button = QPushButton()
        self.label_button = QPushButton()
        file_btn_row.addWidget(self.data_button)
        file_btn_row.addWidget(self.label_button)
        import_layout.addLayout(file_btn_row)
        self.open_button = QPushButton()
        import_layout.addWidget(self.open_button)
        self.progress = QProgressBar()
        self.progress.setRange(0, 0)
        self.progress.hide()
        import_layout.addWidget(self.progress)
        self.path_label = QLabel()
        self.path_label.setWordWrap(True)
        self.path_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        import_layout.addWidget(self.path_label)
        layout.addWidget(self.import_group)

        # Group 2: View & Layer quick controls
        self.view_group = QGroupBox()
        view_layout = QVBoxLayout(self.view_group)
        view_layout.setSpacing(6)
        self.orientation_label = QLabel()
        view_layout.addWidget(self.orientation_label)
        self.orientation = QComboBox()
        self.orientation.setProperty("seisgen_custom_combo", True)
        self.orientation.addItems(["", "", ""])
        self.orientation.setCurrentIndex(1)
        view_layout.addWidget(self.orientation)

        slice_row = QHBoxLayout()
        self.slice_label = QLabel()
        self.center_slice_button = QPushButton()
        slice_row.addWidget(self.slice_label, 1)
        slice_row.addWidget(self.center_slice_button)
        view_layout.addLayout(slice_row)

        layer_toggle_row = QHBoxLayout()
        self.fault_checkbox = QCheckBox()
        self.strata_checkbox = QCheckBox()
        layer_toggle_row.addWidget(self.fault_checkbox)
        layer_toggle_row.addWidget(self.strata_checkbox)
        view_layout.addLayout(layer_toggle_row)

        camera_row = QHBoxLayout()
        self.ndisplay_button = QPushButton()
        self.reset_view_button = QPushButton()
        camera_row.addWidget(self.ndisplay_button)
        camera_row.addWidget(self.reset_view_button)
        view_layout.addLayout(camera_row)
        layout.addWidget(self.view_group)

        # Group 3: Export & Instructions
        self.export_group = QGroupBox()
        export_layout = QVBoxLayout(self.export_group)
        export_layout.setSpacing(6)
        self.export_png_button = QPushButton()
        export_layout.addWidget(self.export_png_button)
        self.instructions = QLabel()
        self.instructions.setWordWrap(True)
        export_layout.addWidget(self.instructions)
        self.licenses_button = QPushButton()
        export_layout.addWidget(self.licenses_button)
        layout.addWidget(self.export_group)

        layout.addStretch()
        scroll.setWidget(content)
        outer_layout.addWidget(scroll)

        from napari._qt.widgets.qt_viewer_dock_widget import QtViewerDockWidget
        self.dock = QtViewerDockWidget(
            viewer.window._qt_viewer,
            self.panel,
            name="Data browser",
            area="right",
            close_btn=False,
            add_vertical_stretch=False,
        )
        self.dock.destroyOnClose = self.dock.hide
        viewer.window._add_viewer_dock_widget(self.dock)
        viewer.window._wrapped_dock_widgets[self.dock.name] = self.dock
        self._register_window_menu_action()

        # Connect UI signals
        self.open_button.clicked.connect(self.choose_directory)
        self.data_button.clicked.connect(self.choose_data_file)
        self.label_button.clicked.connect(self.choose_label_file)
        self.language_combo.currentIndexChanged.connect(
            lambda index: self.set_language(("zh", "en")[index]))
        self.orientation.currentIndexChanged.connect(self.set_orientation)
        self.center_slice_button.clicked.connect(self.center_current_slice)
        self.fault_checkbox.toggled.connect(lambda checked: self._set_label_visible("fault_id", checked))
        self.strata_checkbox.toggled.connect(lambda checked: self._set_label_visible("layer_id", checked))
        self.ndisplay_button.clicked.connect(self.toggle_ndisplay)
        self.reset_view_button.clicked.connect(lambda: self.viewer.reset_view())
        self.export_png_button.clicked.connect(self.choose_export_png)
        self.licenses_button.clicked.connect(self.show_licenses)

        self.shortcut_bindings()
        self._enable_drag_and_drop()

        # Napari builds layer controls lazily; refresh help & quick state after viewer events.
        viewer.layers.selection.events.active.connect(self.schedule_help)
        viewer.layers.events.inserted.connect(self._on_layers_changed)
        viewer.layers.events.removed.connect(self._on_layers_changed)
        viewer.dims.events.ndisplay.connect(self._on_view_changed)
        viewer.dims.events.current_step.connect(self._update_slice_readout)
        viewer.dims.events.order.connect(self._update_slice_readout)

        self.set_language(self.language)
        self._update_import_buttons()

    def _register_window_menu_action(self):
        from app_model.types import Action, ToggleRule
        from napari._app_model import get_app_model
        from napari._app_model.constants import MenuGroup, MenuId
        from napari._qt.qt_main_window import Window

        app = get_app_model()
        cmd_id = "seisgen.window.toggle_data_browser"
        if cmd_id in app.commands:
            return

        def _toggle_data_browser(window: Window) -> None:
            ctrl = getattr(window._qt_viewer.viewer, "_seisgen_controller", None)
            if ctrl is not None and ctrl.dock is not None:
                visible = not ctrl.dock.isVisible()
                ctrl.dock.setVisible(visible)
                if visible:
                    ctrl.dock.raise_()
                    ctrl.dock.setFocus()

        def _is_data_browser_visible(window: Window) -> bool:
            ctrl = getattr(window._qt_viewer.viewer, "_seisgen_controller", None)
            return bool(ctrl is not None and ctrl.dock is not None and ctrl.dock.isVisible())

        app.register_action(
            Action(
                id=cmd_id,
                title="Data browser",
                toggled=ToggleRule(get_current=_is_data_browser_visible),
                callback=_toggle_data_browser,
                menus=[{"id": MenuId.MENUBAR_WINDOW, "group": MenuGroup.NAVIGATION}],
                status_tip="Toggle data browser panel",
            )
        )

    def _enable_drag_and_drop(self):
        targets = [self.viewer.window._qt_window, self.panel]
        qt_viewer = getattr(self.viewer.window, "_qt_viewer", None)
        if qt_viewer is not None:
            targets.append(qt_viewer)
        for widget in targets:
            widget.setAcceptDrops(True)
            widget.installEventFilter(self)

    def eventFilter(self, obj, event):
        if self.closed:
            return False
        etype = event.type()
        if etype in (QEvent.Type.DragEnter, QEvent.Type.DragMove):
            mime = event.mimeData()
            if mime is not None and mime.hasUrls() and any(u.isLocalFile() for u in mime.urls()):
                event.acceptProposedAction()
                return True
        elif etype == QEvent.Type.Drop:
            mime = event.mimeData()
            if mime is not None and mime.hasUrls():
                paths = [Path(u.toLocalFile()) for u in mime.urls() if u.isLocalFile()]
                if paths:
                    event.acceptProposedAction()
                    QTimer.singleShot(0, lambda p=paths: not self.closed and self.handle_dropped_paths(p))
                    return True
        return False

    def t(self, zh, en):
        return zh if self.language == "zh" else en

    def set_language(self, language):
        self.language = language
        source = self.data_path or self.directory
        self.viewer.title = display_name(language) + (' — ' + source.name if source else '')
        self.settings.setValue("language", language)
        blocker = QSignalBlocker(self.language_combo)
        self.language_combo.setCurrentIndex(0 if language == "zh" else 1)
        del blocker

        self.language_label.setText(self.t("界面语言", "Language"))
        self.language_combo.setToolTip(self.t(
            "切换软件菜单、下拉项与控制面板语言，无需重新加载数据。",
            "Switch language for menus, dropdowns and controls without reloading data."))

        self.import_group.setTitle(self.t("数据与标签", "Data & labels"))
        self.open_button.setText(self.t("选择整组数据文件夹…", "Choose data folder…"))
        self.open_button.setToolTip(self.t(
            "选择包含 seis.npz 或 seis.npy 的目录；labels.npz 中的标签会自动叠加。也可直接将文件夹拖入窗口。",
            "Choose a folder containing seis.npz or seis.npy; labels.npz is overlaid automatically. You can also drag a folder into the window."))
        self.data_button.setText(self.t("导入数据…", "Import data…"))
        self.data_button.setToolTip(self.t(
            "单独选择三维 .npy 或 .npz 数据；文件名不限。导入新数据会清除之前的标签。",
            "Choose a 3D .npy or .npz data file with any name. Importing new data clears previous labels."))
        self.label_button.setText(self.t("导入标签…", "Import labels…"))
        self.label_button.setToolTip(self.t(
            "先导入数据，再选择形状一致的非负整数或布尔掩膜标签文件。labels.npz 自动识别断层和地层；单个数组可指定标签类型。",
            "Import data first, then choose nonnegative integer or boolean-mask labels with the same shape. Standard NPZ keys identify faults/strata; single arrays can be assigned a label type."))

        self.view_group.setTitle(self.t("视图与图层快捷控制", "View & layer controls"))
        self.orientation_label.setText(self.t("剖面方向", "Slice orientation"))
        orientations = self.t(
            ("固定 X：Y–Z 剖面 (1)", "固定 Y：X–Z 剖面 (2)", "固定 Z：X–Y 切片 (3)"),
            ("Fixed X: Y–Z section (1)", "Fixed Y: X–Z section (2)", "Fixed Z: X–Y slice (3)"))
        blocker = QSignalBlocker(self.orientation)
        for i, text in enumerate(orientations):
            self.orientation.setItemText(i, text)
        del blocker
        self.orientation.setToolTip(self.t(
            "选择切片方向，再拖动底部滑块浏览位置（快捷键 1 / 2 / 3）。",
            "Choose an orientation, then move the bottom slider to browse slices (shortcuts 1 / 2 / 3)."))

        self.center_slice_button.setText(self.t("居中", "Center"))
        self.center_slice_button.setToolTip(self.t(
            "将当前剖面方向跳回数据体中心切片。",
            "Jump the active slice axis back to the center of the volume."))
        self.fault_checkbox.setText(self.t("断层 (F)", "Faults (F)"))
        self.fault_checkbox.setToolTip(self.t(
            "显示或隐藏断层标签图层（快捷键 F）。",
            "Show or hide the faults label layer (shortcut F)."))
        self.strata_checkbox.setText(self.t("地层 (L)", "Strata (L)"))
        self.strata_checkbox.setToolTip(self.t(
            "显示或隐藏地层标签图层（快捷键 L）。",
            "Show or hide the strata label layer (shortcut L)."))
        self.reset_view_button.setText(self.t("重置视角", "Reset view"))
        self.reset_view_button.setToolTip(self.t(
            "重置缩放与相机位置，使剖面或三维体适应当前窗口。",
            "Reset zoom and camera so the slice or volume fits the window."))

        self.export_group.setTitle(self.t("导出与说明", "Export & help"))
        self.export_png_button.setText(self.t("导出当前画面 (PNG)…", "Export view (PNG)…"))
        self.export_png_button.setToolTip(self.t(
            "将当前画布显示的地震剖面或三维视图（含已开启的标签叠加）导出为高清 PNG 图片。",
            "Export the current seismic canvas (including visible label overlays) as a PNG image."))

        self.instructions.setText(self.t(
            "• 支持将 .npy / .npz 或数据文件夹直接拖入窗口打开\n"
            "• 底部滑块切换切片；左侧“图层控制”调节色图与不透明度\n"
            "• 快捷键：1 / 2 / 3 切剖面，F 断层，L 地层\n"
            "• 鼠标悬停任意按钮或参数可查看详细说明（坐标为数组索引，Z 为采样点）",
            "• Drag & drop .npy / .npz files or a data folder directly into the window\n"
            "• Use the bottom slider to browse slices; adjust colormap & opacity on the left\n"
            "• Shortcuts: 1 / 2 / 3 orientation, F faults, L strata\n"
            "• Hover over any control for details (coordinates are array indices; Z is sample index)"))

        self.dock.setWindowTitle(self.t("数据浏览", "Data browser"))
        bar = self.dock.titleBarWidget()
        if bar is not None and hasattr(bar, "title"):
            bar.title.setText(self.t("数据浏览", "Data browser"))
        self.licenses_button.setText(self.t("第三方许可…", "Third-party licenses…"))
        self.licenses_button.setToolTip(self.t(
            "查看依赖软件的许可、版权声明及 LGPL 库替换说明。",
            "Read dependency licenses, copyright notices and LGPL library replacement instructions."))

        names = self.t({"seismic": "地震", "fault_id": "断层", "layer_id": "地层"},
                       {"seismic": "Seismic", "fault_id": "Faults", "layer_id": "Strata"})
        axes = self.t(("X / 横向", "Y / 测线", "Z / 采样点"),
                      ("X / crossline", "Y / inline", "Z / sample"))
        for key, layer in self.layers.items():
            if layer in self.viewer.layers:
                layer.name = names[key]
                layer.axis_labels = axes

        self.update_path_label()
        self._update_slice_readout()
        self._sync_layer_controls()
        self.help.apply(language)
        self.schedule_help()

    def _on_layers_changed(self, event=None):
        if self.closed:
            return
        self._update_import_buttons()
        self._sync_layer_controls()
        self._update_slice_readout()
        self.schedule_help()

    def _on_view_changed(self, event=None):
        if self.closed:
            return
        self._update_slice_readout()
        self._sync_layer_controls()
        self.schedule_help()

    def _has_seismic(self):
        image = self.layers.get('seismic')
        return image is not None and image in self.viewer.layers

    def _update_slice_readout(self, event=None):
        if self.closed:
            return
        is_3d = self.viewer.dims.ndisplay == 3
        self.ndisplay_button.setText(self.t(
            "返回二维剖面" if is_3d else "切换三维视图",
            "Back to 2D slice" if is_3d else "Switch to 3D"))
        self.ndisplay_button.setToolTip(self.t(
            "在二维切片浏览与三维体渲染之间切换。",
            "Switch between 2D slice browsing and 3D volume rendering."))
        has_data = self._has_seismic()
        self.ndisplay_button.setEnabled(has_data and not self.loading)
        self.reset_view_button.setEnabled(has_data and not self.loading)
        self.orientation.setEnabled(has_data and not self.loading)
        self.center_slice_button.setEnabled(has_data and not is_3d and not self.loading)
        if not has_data:
            self.slice_label.setText(self.t("当前切片：未加载", "Slice: none"))
            return
        if is_3d:
            self.slice_label.setText(self.t("当前视图：三维体渲染", "View: 3D volume"))
            return
        shape = self.layers["seismic"].data.shape
        axis = self.viewer.dims.order[0] if len(self.viewer.dims.order) >= 3 else 1
        axis_name = ("X", "Y", "Z")[axis] if axis < 3 else str(axis)
        step = self.viewer.dims.current_step[axis] if axis < len(self.viewer.dims.current_step) else 0
        total = max(0, shape[axis] - 1) if axis < len(shape) else 0
        self.slice_label.setText(
            self.t(f"当前切片：{axis_name} = {step} / {total}",
                   f"Slice: {axis_name} = {step} / {total}"))

    def _sync_layer_controls(self, event=None):
        if self.closed:
            return
        for kind, checkbox in (("fault_id", self.fault_checkbox), ("layer_id", self.strata_checkbox)):
            layer = self.layers.get(kind)
            present = layer is not None and layer in self.viewer.layers
            blocker = QSignalBlocker(checkbox)
            checkbox.setEnabled(present and not self.loading)
            checkbox.setChecked(bool(present and layer.visible))
            del blocker

    def _set_label_visible(self, kind, visible):
        layer = self.layers.get(kind)
        if layer is not None and layer in self.viewer.layers:
            layer.visible = bool(visible)
        self._sync_layer_controls()

    def center_current_slice(self):
        if not self._has_seismic() or self.viewer.dims.ndisplay == 3:
            return
        shape = self.layers["seismic"].data.shape
        axis = self.viewer.dims.order[0] if len(self.viewer.dims.order) >= 3 else 1
        if axis < len(shape):
            self.viewer.dims.set_current_step(axis, shape[axis] // 2)
        self._update_slice_readout()

    def toggle_ndisplay(self):
        if not self._has_seismic():
            return
        self.viewer.dims.ndisplay = 2 if self.viewer.dims.ndisplay == 3 else 3
        self._update_slice_readout()

    def default_export_filename(self):
        source = self.data_path or self.directory
        stem = source.stem if source is not None else "seismic_view"
        if not self._has_seismic():
            return f"{stem}.png"
        if self.viewer.dims.ndisplay == 3:
            return f"{stem}_3D.png"
        axis = self.viewer.dims.order[0] if len(self.viewer.dims.order) >= 3 else 1
        sec = ("YZ", "XZ", "XY")[axis] if axis < 3 else "slice"
        axis_name = ("X", "Y", "Z")[axis] if axis < 3 else "D"
        step = self.viewer.dims.current_step[axis] if axis < len(self.viewer.dims.current_step) else 0
        return f"{stem}_{sec}_{axis_name}{step}.png"

    @staticmethod
    def _normalize_png_path(path):
        target = Path(path)
        if target.suffix.lower() != ".png":
            target = target.with_name(target.name + ".png")
        return target

    def choose_export_png(self):
        if self.loading or self.closed or not self._has_seismic():
            return None
        default_dir = Path(str(self.settings.value(
            "last_export_directory",
            self.directory or (Path.home() / "Documents"))))
        suggested = default_dir / self.default_export_filename()
        path, _ = QFileDialog.getSaveFileName(
            self.viewer.window._qt_window,
            self.t("导出当前画面 (PNG)", "Export current view (PNG)"),
            str(suggested),
            self.t("PNG 图片 (*.png)", "PNG image (*.png)"))
        if not path:
            return None
        normalized = self._normalize_png_path(path)
        if normalized != Path(path) and normalized.exists():
            reply = QMessageBox.question(
                self.viewer.window._qt_window,
                self.t("确认覆盖", "Confirm overwrite"),
                self.t(f"“{normalized.name}”已存在，是否替换？",
                       f"\"{normalized.name}\" already exists. Replace it?"),
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No)
            if reply != QMessageBox.StandardButton.Yes:
                return None
        try:
            return self.export_png(normalized)
        except Exception as exc:
            QMessageBox.warning(
                self.viewer.window._qt_window,
                self.t("导出失败", "Export failed"),
                self.t("无法写入 PNG 图片：\n", "Could not save PNG image:\n") + str(exc))
            return None

    def export_png(self, path):
        from napari.utils.io import imsave
        target = self._normalize_png_path(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        image = self.viewer.screenshot(canvas_only=True, flash=False)
        imsave(str(target), image)
        self.settings.setValue("last_export_directory", str(target.parent))
        self.viewer.status = self.t(f"已导出 PNG：{target.name}", f"Exported PNG: {target.name}")
        return target

    def handle_dropped_paths(self, paths):
        if self.loading or self.closed or not paths:
            return False
        first = Path(paths[0])
        if first.is_dir():
            self.open_directory(first)
            return True
        if first.is_file() and first.suffix.lower() in (".npy", ".npz"):
            try:
                if self._has_seismic():
                    options = self.t(
                        ["作为新地震数据（清除旧标签）", "作为标签叠加到当前数据"],
                        ["Seismic data", "Labels overlay"])
                    choice, ok = QInputDialog.getItem(
                        self.viewer.window._qt_window,
                        self.t("导入拖入的文件", "Import dropped file"),
                        self.t(f"选择“{first.name}”的导入方式：", f"Import \"{first.name}\" as:"),
                        options, 0, False)
                    if not ok:
                        return False
                    if options.index(choice) == 1:
                        return self._open_selected_label_path(first)
                return self._open_selected_data_path(first)
            except Exception as exc:
                self._failed(str(exc))
                return False
        self._failed(self.t(
            f"不支持的文件或路径：{first.name}（请拖入 .npy / .npz 文件或包含 seis.npz 的文件夹）",
            f"Unsupported file or path: {first.name} (drop a .npy / .npz file or a data folder)"))
        return False

    def schedule_help(self, event=None):
        if not self.closed:
            self.help_timer.start(0)

    def refresh_help(self):
        if not self.closed and hasattr(self.viewer.window, "_qt_window"):
            self.help.apply(self.language)
            # Layer list uses a custom painted delegate, not checkbox widgets.
            self.viewer.window._qt_viewer.layers.setToolTip(self.t(
                "点击眼睛显示／隐藏图层；单击名称选中图层；双击名称可重命名；右键打开更多图层操作。",
                "Click an eye to show/hide a layer; click a name to select; double-click to rename; right-click for more actions."))

    def update_path_label(self):
        if self.loading:
            self.path_label.setText(self.t("正在读取数据，请稍候…", "Loading data, please wait…"))
        elif self.directory is None or not self._has_seismic():
            self.path_label.setText(self.t(
                "请选择或拖入 .npy / .npz 数据文件，或打开整组数据文件夹。",
                "Import or drop a .npy / .npz data file, or choose a data folder."))
            self.path_label.setToolTip('')
        else:
            shape = " × ".join(map(str, self.layers["seismic"].data.shape))
            source = self.data_path or self.directory
            lines = [self.t("数据：", "Data: ") + source.name, self.t("维度：", "Shape: ") + shape]
            names = self.t({'fault_id': '断层：', 'layer_id': '地层：'},
                           {'fault_id': 'Faults: ', 'layer_id': 'Strata: '})
            lines += [names[key] + path.name for key, path in self.label_paths.items()
                      if key in self.layers and self.layers[key] in self.viewer.layers]
            self.path_label.setText('\n'.join(lines))
            self.path_label.setToolTip('\n'.join(str(p) for p in dict.fromkeys([source, *self.label_paths.values()])))

    def choose_directory(self):
        initial = str(self.settings.value("last_directory", Path.home() / "Documents"))
        path = QFileDialog.getExistingDirectory(
            self.viewer.window._qt_window,
            self.t("选择生成数据文件夹", "Choose a generated data folder"), initial)
        if path:
            self.open_directory(Path(path))

    def _choose_file(self, labels=False):
        initial = str(self.settings.value('last_label_directory' if labels else 'last_directory',
                                          self.directory or (Path.home() / "Documents")))
        path, _ = QFileDialog.getOpenFileName(
            self.viewer.window._qt_window,
            self.t('导入标签' if labels else '导入数据', 'Import labels' if labels else 'Import data'),
            initial, self.t('NumPy 文件 (*.npy *.npz)', 'NumPy files (*.npy *.npz)'))
        return Path(path) if path else None

    def _select_array(self, path, *, labels=False):
        """Return (key, auto-labels); a None flag means the user cancelled."""
        if path.suffix.lower() != '.npz':
            return None, False
        with np.load(path, allow_pickle=False) as archive:
            keys = archive.files
        if not keys:
            raise ValueError('The NPZ file contains no arrays.')
        if labels and any(key in keys for key in ('fault_id', 'layer_id')):
            return None, True
        if len(keys) == 1:
            return keys[0], False
        key, ok = QInputDialog.getItem(
            self.viewer.window._qt_window, self.t('选择数组', 'Select array'),
            self.t('NPZ 中的数组字段：', 'Array key in the NPZ file:'), keys,
            keys.index('seismic') if 'seismic' in keys else 0, False)
        return (key, False) if ok else (None, None)

    def _open_selected_data_path(self, path):
        key, standard = self._select_array(path)
        if standard is None:
            return False
        self.open_data_file(path, key=key)
        return True

    def _open_selected_label_path(self, path):
        key, standard = self._select_array(path, labels=True)
        if standard is None:
            return False
        kind = 'fault_id'
        if not standard:
            choices = self.t(['断层', '地层'], ['Faults', 'Strata'])
            selected, ok = QInputDialog.getItem(
                self.viewer.window._qt_window, self.t('标签类型', 'Label type'),
                self.t('此数组代表：', 'This array represents:'), choices, 0, False)
            if not ok:
                return False
            kind = ('fault_id', 'layer_id')[choices.index(selected)]
        self.open_label_file(path, key=key, kind=kind)
        return True

    def choose_data_file(self):
        if self.loading or self.closed:
            return
        path = self._choose_file()
        if path is None:
            return
        try:
            self._open_selected_data_path(path)
        except Exception as exc:
            self._failed(str(exc))

    def choose_label_file(self):
        if self.loading or self.closed or not self.label_button.isEnabled():
            return
        path = self._choose_file(labels=True)
        if path is None:
            return
        try:
            self._open_selected_label_path(path)
        except Exception as exc:
            self._failed(str(exc))

    def show_licenses(self):
        if __package__:
            from .viewer_paths import notices_path
        else:
            from viewer_paths import notices_path
        path = notices_path()
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))

    def open_directory(self, directory):
        self._start_load(LoadTask(directory))

    def open_data_file(self, path, *, key=None):
        self._start_load(LoadTask(path, mode='data', key=key))

    def open_label_file(self, path, *, key=None, kind='fault_id'):
        if not self._has_seismic():
            return
        image = self.layers['seismic']
        self._start_load(LoadTask(path, mode='labels', key=key, kind=kind, shape=image.data.shape))

    def _update_import_buttons(self, event=None):
        if self.closed:
            return
        self.open_button.setEnabled(not self.loading)
        self.data_button.setEnabled(not self.loading)
        has_data = self._has_seismic()
        self.label_button.setEnabled(not self.loading and has_data)
        self.export_png_button.setEnabled(not self.loading and has_data)
        self._sync_layer_controls()
        self._update_slice_readout()

    def _start_load(self, task):
        if self.loading or self.closed:
            return
        self.loading = True
        self._update_import_buttons()
        self.progress.show()
        self.update_path_label()
        self.task = task
        self.task.signals.loaded.connect(self._loaded)
        self.task.signals.failed.connect(self._failed)
        QThreadPool.globalInstance().start(self.task)

    def _finish_loading(self):
        self.loading = False
        self._update_import_buttons()
        self.progress.hide()
        self.task = None
        self.update_path_label()

    def _loaded(self, path, seismic, labels):
        if self.closed or not hasattr(self.viewer.window, "_qt_window"):
            return
        try:
            if self.task.mode == 'labels':
                self.replace_labels(path, labels)
            elif self.task.mode == 'data':
                self.replace_data(path.parent, seismic, labels, data_path=path)
            else:
                data_path = path / ('seis.npz' if (path / 'seis.npz').exists() else 'seis.npy')
                self.replace_data(path, seismic, labels, data_path=data_path,
                                  label_paths={key: path / 'labels.npz' for key in labels})
        except Exception as exc:
            self._failed(str(exc))
            return
        self._finish_loading()
        self.loaded.emit()

    def _failed(self, message):
        if self.closed or not hasattr(self.viewer.window, "_qt_window"):
            return
        self._finish_loading()
        self.load_failed.emit(message)
        QMessageBox.warning(
            self.viewer.window._qt_window,
            self.t("无法导入", "Could not import"),
            self.t("请选择有效的三维 NumPy 数据。标签需为形状一致的非负整数或布尔掩膜。当前内容已保留。\n\n详细原因：\n",
                   "Choose valid 3D NumPy data. Labels must be nonnegative integers or boolean masks matching the data shape. Current contents are preserved.\n\nDetails:\n") + message)

    def _attach_label_visibility(self, layer):
        layer.events.visible.connect(self._sync_layer_controls)

    def replace_data(self, directory, seismic, labels, *, data_path=None, label_paths=None):
        from napari.layers import Image, Labels
        labels = validate_labels(labels, seismic.shape)
        sample = seismic[::max(1, seismic.shape[0] // 64),
                         ::max(1, seismic.shape[1] // 64), :]
        limit = float(np.nanpercentile(np.abs(sample), 99))
        if not np.isfinite(limit) or limit <= 0:
            limit = 1.0
        new = {"seismic": Image(seismic, name="Seismic", colormap="gray", rgb=False,
                                contrast_limits=(-limit, limit))}
        for key, array in labels.items():
            layer = Labels(array, name=key, opacity=.65 if key == "fault_id" else .3,
                           visible=key == "fault_id")
            self._attach_label_visibility(layer)
            new[key] = layer
        previous = list(self.viewer.layers)
        try:
            self.viewer.layers.clear()
            self.viewer.layers.extend(new.values())
        except Exception:
            self.viewer.layers.clear()
            self.viewer.layers.extend(previous)
            raise
        self.layers = new
        self.directory = Path(directory)
        self.data_path = Path(data_path) if data_path else None
        self.label_paths = dict(label_paths or {})
        self.viewer.dims.current_step = tuple(n // 2 for n in seismic.shape)
        self.set_orientation(self.orientation.currentIndex())
        self.viewer.layers.selection.active = new["seismic"]
        self.settings.setValue("last_directory", str(self.directory))
        self.set_language(self.language)
        self._update_import_buttons()

    def replace_labels(self, path, labels):
        from napari.layers import Labels
        labels = validate_labels(labels, self.layers['seismic'].data.shape)
        new = {}
        for key, array in labels.items():
            old = self.layers.get(key)
            layer = Labels(array, name=key,
                           opacity=old.opacity if old is not None else (.65 if key == 'fault_id' else .3),
                           visible=old.visible if old is not None else True)
            self._attach_label_visibility(layer)
            new[key] = layer
        previous = list(self.viewer.layers)
        steps = self.viewer.dims.current_step
        try:
            self.viewer.layers.extend(new.values())
            for key in new:
                old = self.layers.get(key)
                if old is not None and old in self.viewer.layers:
                    self.viewer.layers.remove(old)
        except Exception:
            self.viewer.layers.clear()
            self.viewer.layers.extend(previous)
            raise
        self.layers.update(new)
        self.label_paths.update({key: Path(path) for key in new})
        self.viewer.dims.current_step = steps
        self.settings.setValue('last_label_directory', str(Path(path).parent))
        self.set_language(self.language)
        self._sync_layer_controls()

    def set_orientation(self, index):
        if self.layers and self._has_seismic():
            self.viewer.dims.ndisplay = 2
            self.viewer.dims.order = self.ORDERS[index]
            self.viewer.reset_view()
            self._update_slice_readout()

    def shortcut_bindings(self):
        self.shortcuts = []
        for index, key in enumerate(("1", "2", "3")):
            def select_view(v, i=index):
                self.orientation.setCurrentIndex(i)
                self.set_orientation(i)
            self.viewer.bind_key(key, select_view, overwrite=True)
            shortcut = QShortcut(QKeySequence(key), self.viewer.window._qt_window)
            shortcut.activated.connect(lambda i=index: self.set_orientation_from_key(i))
            self.shortcuts.append(shortcut)
        for key, kind in (("f", "fault_id"), ("l", "layer_id")):
            def toggle(v, label_kind=kind):
                self.toggle_label(label_kind)
            self.viewer.bind_key(key, toggle, overwrite=True)
            shortcut = QShortcut(QKeySequence(key.upper()), self.viewer.window._qt_window)
            shortcut.activated.connect(lambda k=kind: self.toggle_label(k))
            self.shortcuts.append(shortcut)

    def set_orientation_from_key(self, index):
        self.orientation.setCurrentIndex(index)
        self.set_orientation(index)

    def toggle_label(self, kind):
        layer = self.layers.get(kind)
        if layer is not None and layer in self.viewer.layers:
            layer.visible = not layer.visible
            self._sync_layer_controls()

    def _closed(self, event=None):
        self.closed = True
