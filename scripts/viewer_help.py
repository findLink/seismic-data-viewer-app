"""Bilingual labels, menus, dialogs, dropdown display, and hover help for napari 0.9.2.

Underlying QComboBox item strings are kept intact so napari's currentTextChanged /
setCurrentText callbacks continue receiving canonical enum identifiers; Chinese
dropdown text is rendered non-destructively at the Qt presentation layer.
"""
from qtpy.QtCore import QEvent, QObject, QSignalBlocker, QTimer
from qtpy.QtGui import QAction, QPalette
from qtpy.QtWidgets import (
    QAbstractButton, QApplication, QCheckBox, QComboBox, QDialog, QDockWidget,
    QFormLayout, QGroupBox, QHBoxLayout, QLabel, QMenu, QStyle,
    QStyledItemDelegate, QStyleOptionComboBox, QStylePainter, QTableWidget, QWidget,
)

# (Chinese label, Chinese help, English help)
FIELDS = {
    "opacity": ("不透明度", "控制当前图层的不透明程度。0 完全透明，1 完全不透明；查看标签叠加时可适当降低。", "Layer opacity: 0 is fully transparent, 1 is fully opaque. Reduce it to see seismic through labels."),
    "blending": ("混合方式", "控制图层如何叠加。透明混合支持不透明度叠加，无深度透明不写入三维深度，不透明仅显示顶层，叠加增亮将亮度相加，最小值混合取较小值。", "How this layer blends with layers below: translucent, translucent without depth writing, opaque, additive, or minimum."),
    "auto-contrast": ("自动对比度", "根据振幅自动设置显示范围。“单次”计算一次；“连续”随当前切片更新。仅改变显示，不改变原始数据。", "Automatically choose display contrast. Once updates now; continuous updates as slices change. Original data is unchanged."),
    "contrast limits": ("对比度范围", "映射为最暗和最亮颜色的振幅上下限。范围越窄，反差通常越强。右侧直方图按钮可查看振幅分布。", "Amplitude mapped to the darkest and brightest colors. Narrower ranges usually increase contrast. Use the histogram to inspect the amplitude distribution."),
    "gamma": ("伽马", "调整中间亮度的非线性映射，1 为线性。仅改变显示，不改变振幅数据。", "Adjust nonlinear midtone brightness. 1 is linear. Only the display changes, not amplitude data."),
    "colormap": ("色图", "选择振幅对应的颜色方案。灰度适合常规地震剖面；仅影响显示。", "Choose colors for amplitudes. Grayscale is standard for seismic sections. Only the display changes."),
    "projection mode": ("投影方式", "用于厚切片：将厚度范围内的体素合成为一张图（平均值、最大值、最小值等）。普通单张切片通常无需调整。", "Combine voxels within a thick slice: mean averages, max takes the maximum, min the minimum. Usually irrelevant to a single thin slice."),
    "interpolation": ("插值", "缩放时的显示采样方式。最近邻保持原始像素格，线性或三次插值使画面更平滑。标签始终按离散类别显示。", "Display resampling while zooming: nearest keeps pixel blocks; linear smooths the image. Label categories remain discrete."),
    "depiction": ("显示对象", "三维视图中，“三维体”渲染整个数据体，“三维剖切面”显示体内一张可移动剖切平面。", "3D depiction: volume renders the volume; plane shows a movable plane inside it."),
    "rendering": ("渲染方式", "三维体渲染模式：最大强度投影沿视线取最强振幅，最小强度取最弱，衰减最大强度随深度衰减，透明混合对体数据做半透明叠加，等值面提取指定阈值曲面。", "3D rendering: mip is maximum-intensity projection; minip is minimum; attenuated_mip attenuates deeper signals; translucent blends the volume; iso shows an isosurface."),
    "attenuation": ("衰减", "三维衰减最大强度投影中随深度增加的衰减量。", "Depth attenuation for attenuated maximum-intensity projection in 3D."),
    "iso threshold": ("等值阈值", "三维等值面渲染的强度阈值。", "Intensity threshold for a 3D isosurface."),
    "iso gradient mode": ("等值面梯度", "计算三维等值面法线与光照的梯度方法。", "Gradient method for isosurface normals and lighting."),
    "plane normal": ("平面法向", "设置三维剖切平面的朝向。", "Orientation of the slicing plane in 3D."),
    "plane position": ("平面位置", "设置三维剖切平面的位置。", "Position of the slicing plane in 3D."),
    "plane thickness": ("平面厚度", "设置三维剖切平面的采样厚度。", "Sampling thickness of the slicing plane in 3D."),
    "label": ("标签编号", "当前选中的类别编号。0 为背景；非零值为类别或断层编号。", "Selected category ID. 0 is background; nonzero IDs identify classes or faults."),
    "brush size": ("画笔大小", "标签编辑的画笔直径。查看时可保持平移模式。编辑仅在内存中进行，除非另行保存。", "Label brush diameter. Stay in pan mode for viewing. Edits remain in memory unless saved."),
    "contour": ("轮廓宽度", "0 显示完整标签区域，大于 0 时只显示标签边缘。", "0 fills label regions. Positive values display label outlines."),
    "n edit dimensions": ("编辑维数", "决定标签编辑影响当前二维切片还是三维邻域。", "Whether label editing affects a 2D slice or a 3D neighborhood."),
    "contiguous": ("仅连通区域", "填充时只处理与点击位置相连的区域。", "Restrict filling to the connected region under the cursor."),
    "preserve labels": ("保护现有标签", "编辑时保护已有非背景标签，避免覆盖。", "Protect existing non-background labels from being overwritten."),
    "show selected": ("仅选中标签", "仅显示当前选中的标签编号，隐藏其他类别。", "Show only the selected label ID and hide other categories."),
    "gradient mode": ("梯度方式", "三维标签表面法线的计算方法。", "Method used to calculate normals on 3D label surfaces."),
    "color mode": ("标签配色", "选择标签颜色的分配方式（自动循环或直接映射），不改变标签编号。", "Choose how label colors are assigned, without changing IDs."),
    "resolution": ("分辨率", "多尺度数据的显示分辨率；单尺度数据通常无需调整。", "Display resolution for multiscale data. Usually irrelevant to a single-scale volume."),
    "border color": ("边框颜色", "设置标记点或形状边框的显示颜色。", "Set the border color of point markers or shapes."),
    "face color": ("填充颜色", "设置标记点或形状内部的填充颜色。", "Set the interior fill color of point markers or shapes."),
    "edge color": ("边缘颜色", "设置形状轮廓或向量的线条颜色。", "Set the outline or vector line color."),
    "edge width": ("边缘宽度", "设置形状轮廓或线条的粗细。", "Set the outline or line width."),
    "point size": ("点大小", "控制当前或新建标记点的直径大小。", "Control the diameter of selected or new point markers."),
    "symbol": ("点符号", "选择标记点显示的几何形状。", "Choose the geometric symbol for point markers."),
    "display text": ("显示文字", "开启或关闭标记点／形状旁边的文字标注。", "Show or hide text annotations next to features."),
    "out of slice": ("跨切片显示", "勾选后在相邻切片上按距离缩放显示非当前切片的点或向量。", "Display features from neighboring slices scaled by distance."),
    "shading": ("着色方式", "三维网格表面的光照着色方式。", "Lighting and shading mode for 3D surfaces."),
    "frames per second": ("播放帧率", "自动播放切片时每秒切换的切片数。", "Frames per second during automatic slice playback."),
    "play direction": ("播放方向", "自动播放切片的前进或后退方向。", "Forward or reverse direction for slice playback."),
    "play mode": ("播放模式", "自动播放到达边界后的循环方式。", "Loop behavior when slice playback reaches the end."),
}
FIELDS["n edit dim"] = FIELDS["n edit dimensions"]

# Non-destructive Chinese display names for QComboBox items.
OPTION_ZH = {
    # Blending
    "translucent": "透明混合",
    "translucent_no_depth": "无深度透明",
    "opaque": "不透明",
    "additive": "叠加增亮",
    "minimum": "最小值混合",
    "multiplicative": "正片叠底",
    # Interpolation
    "nearest": "最近邻",
    "linear": "线性插值",
    "cubic": "三次插值",
    "kaiser": "凯泽滤波",
    "spline16": "样条 16",
    "spline36": "样条 36",
    "bessel": "贝塞尔滤波",
    "blackman": "布莱克曼",
    "catrom": "卡特姆-罗姆",
    "gaussian": "高斯平滑",
    "hamming": "汉明滤波",
    "hanning": "汉宁滤波",
    "hermite": "埃尔米特",
    "lanczos": "兰索斯插值",
    "mitchell": "米切尔插值",
    "quadric": "二次插值",
    "sinc": "辛克滤波",
    "custom": "自定义",
    # 3D depiction / rendering / shading / gradient
    "volume": "三维体",
    "plane": "三维剖切面",
    "mip": "最大强度投影",
    "minip": "最小强度投影",
    "attenuated_mip": "衰减最大强度",
    "iso": "等值面",
    "iso_categorical": "分类等值面",
    "average": "平均体渲染",
    "fast": "快速梯度",
    "thorough": "精细梯度",
    "flat": "平面着色",
    "smooth": "平滑着色",
    "none": "无",
    # Projection / rescale / playback / color modes
    "mean": "平均值",
    "max": "最大值",
    "min": "最小值",
    "sum": "累加值",
    "std": "标准差",
    "median": "中位数",
    "all": "全部",
    "auto": "自动",
    "Auto": "自动",
    "direct": "直接配色",
    "cycle": "循环配色",
    "colormap": "按色图映射",
    "once": "单次",
    "continuous": "连续",
    "loop": "循环播放",
    "back and forth": "往返播放",
    "back_and_forth": "往返播放",
    "forward": "正向",
    "reverse": "反向",
    "clobber": "覆盖",
    "rescale_linear": "线性重缩放",
    "rescale_spherical": "球面重缩放",
    "NaN": "空值 (NaN)",
    # Symbols
    "disc": "实心圆",
    "ring": "圆环",
    "square": "正方形",
    "diamond": "菱形",
    "star": "星形",
    "cross": "十字",
    "x": "叉号",
    "vbar": "竖线",
    "hbar": "横线",
    "arrow": "箭头",
    "tailed_arrow": "带尾箭头",
    "triangle_up": "上三角",
    "triangle_down": "下三角",
    # Colormaps
    "gray": "灰度",
    "gray r": "反相灰度",
    "viridis": "翠绿渐变",
    "magma": "岩浆色",
    "inferno": "烈焰色",
    "plasma": "等离子色",
    "turbo": "高对比彩虹",
    "twilight": "暮光循环",
    "twilight shifted": "偏移暮光",
    "fire": "火焰色",
    "ice": "冰蓝色",
    "gist earth": "地形色",
    "hsv": "色相环",
    "PiYG": "粉绿双极",
    "HiLo": "高低极值",
    "red": "纯红",
    "green": "纯绿",
    "blue": "纯蓝",
    "cyan": "青色",
    "magenta": "洋红",
    "yellow": "黄色",
    "bop blue": "荧光蓝",
    "bop orange": "荧光橙",
    "bop purple": "荧光紫",
    "I Blue": "反相蓝",
    "I Bordeaux": "反相酒红",
    "I Forest": "反相森林绿",
    "I Orange": "反相橙",
    "I Purple": "反相紫",
    # Preferences options
    "dark": "深色主题",
    "light": "浅色主题",
    "system": "跟随系统",
    "away": "远离视线",
    "towards": "朝向视线",
    "up": "向上",
    "down": "向下",
    "left": "向左",
    "right": "向右",
    "error": "仅错误",
    "warning": "警告及以上",
    "info": "常规信息",
    "debug": "调试信息",
    "Disabled": "禁用",
    "Enabled": "启用",
    "Enabled if available": "可用时自动启用",
    "Fastest available": "自动选择最快后端",
    "Pure Python": "纯 Python",
    "Pure python": "纯 Python",
    "Numba": "Numba 加速",
    "numba": "Numba 加速",
    "PartSegCore": "PartSegCore 加速",
    "triangle": "Triangle 网格加速",
    "Alt": "Alt / Option 键",
    "Control": "Ctrl 键",
    "Control+Alt": "Ctrl + Alt 键",
    "Control+Shift": "Ctrl + Shift 键",
    "Viewer key bindings": "主视图快捷键",
    "Image layer": "图像图层",
    "Labels layer": "标签图层",
    "Points layer": "点图层",
    "Shapes layer": "形状图层",
    "Surface layer": "曲面图层",
    "Tracks layer": "轨迹图层",
    "Vectors layer": "向量图层",
    "napari builtins": "内置读写器",
    "gradient": "渐变图标",
    "monochrome_filled": "单色实心",
    "monochrome_outline": "单色线框",
    "bermuda": "百慕大",
    "christmas": "节日",
    "halloween": "万圣节",
    "jedi": "绝地",
    "mochi": "麻薯",
    "pierogi": "水饺",
    "pride": "彩虹",
    "round": "圆形",
    "sith": "西斯",
    "workshop": "工坊",
    "uint8": "8位无符号整数 (uint8)",
    "uint16": "16位无符号整数 (uint16)",
    "uint32": "32位无符号整数 (uint32)",
    "uint64": "64位无符号整数 (uint64)",
    "uint": "无符号整数 (uint)",
    "int8": "8位有符号整数 (int8)",
    "int16": "16位有符号整数 (int16)",
    "int32": "32位有符号整数 (int32)",
    "int64": "64位有符号整数 (int64)",
    "int": "有符号整数 (int)",
}


def translate_option(text, language):
    """Return localized display label for a combo-box value without mutating model data."""
    if language != "zh" or not isinstance(text, str):
        return text
    return OPTION_ZH.get(text, text)


def combo_display_text(combo, language):
    """Return the rendered display text for combo's current selection in language."""
    text = combo.currentText()
    if combo.property("seisgen_custom_combo"):
        return text
    return translate_option(text, language)


# Stable prefixes of the original English tooltips.
ICONS = {
    "Move camera": ("平移／缩放视图。拖动移动画面，滚轮缩放；三维视图中拖动可旋转。按住空格可临时使用。", "Pan/zoom. Drag to move, scroll to zoom; in 3D drag to rotate. Hold Space to use temporarily."),
    "Transform": ("变换当前图层的位置、旋转或缩放。Alt/Option + 单击此按钮可重置。查看对齐标签时通常无需使用。", "Transform the layer's position, rotation or scale. Alt/Option-click resets it. Usually unnecessary for aligned labels."),
    "Left click to toggle histogram": ("单击显示／隐藏振幅直方图；右键打开直方图弹窗，辅助调整对比度。", "Click to show/hide the amplitude histogram; right-click for a popup to help set contrast."),
    "Create a new points layer": ("新建点图层，用于标记离散位置。不会自动生成地质标签。", "Create a points layer to mark individual positions. Does not generate geological labels."),
    "Create a new shapes layer": ("新建形状图层，可画线、矩形或多边形。", "Create a shapes layer for lines, rectangles or polygons."),
    "Create a new labels layer": ("新建空白标签图层，用于手工标注。已有标签在下方列表中。", "Create a blank labels layer for manual annotation. Existing labels are listed below."),
    "Delete selected layers": ("从窗口移除选中图层，不会删除磁盘上的原始数据文件。", "Remove selected layers from this window. Original files on disk are not deleted."),
    "Show/Hide IPython console": ("显示／隐藏 Python 控制台，供高级用户执行命令；日常查看无需使用。", "Show/hide the Python console for advanced commands. Not needed for normal viewing."),
    "Toggle 2D/3D view": ("切换二维切片和三维体视图。二维用底部滑块浏览，三维可旋转体数据。", "Toggle 2D slices / 3D volume. Use the slider in 2D and rotate the volume in 3D."),
    "Change order of the visible axes": ("轮换坐标轴，改变切片方向；右键查看轴顺序选项。也可使用右侧剖面下拉框。", "Roll axes to change orientation. Right-click for options, or use the orientation dropdown on the right."),
    "Transpose order of the last two visible axes": ("交换画面中横轴和竖轴。Alt/Option + 单击可旋转显示轴。", "Swap horizontal and vertical displayed axes. Alt/Option-click rotates the displayed axes."),
    "Toggle grid mode": ("开关网格布局，将图层分格显示；关闭后地震和标签重新叠加。", "Toggle a grid of separate layer panels. Turn off to overlay seismic and labels again."),
    "Reset view to original state": ("重置视角和缩放，让数据适合窗口；不会修改数据或重置标签可见性。", "Reset camera and zoom to fit data. Does not change data or label visibility."),
    "hide this panel": ("隐藏此面板；可从顶栏“窗口”菜单或右键其他面板标题栏重新显示。", "Hide this panel; restore it from the Window menu or by right-clicking a panel header."),
    "float this panel": ("将面板独立为浮动窗口；再次点击可停靠回主窗口。", "Float this panel in a separate window; click again to dock."),
    "dock this panel": ("将浮动面板重新停靠回主窗口。", "Dock this floating panel back into the main window."),
    "close this panel": ("关闭此面板。", "Close this panel."),
    "drag to move. double-click toggles floating": ("拖动标题栏可调整停靠位置；双击标题栏可切换浮动／停靠。", "Drag the header to move; double-click to toggle floating."),
    "Current slice for axis": ("当前轴的切片位置序号（可直接输入数字跳转）。", "Current slice index for this axis (type a number to jump)."),
    "Total slices for axis": ("当前轴的最大切片序号。", "Maximum slice index for this axis."),
    "Edit to change axis label": ("点击可编辑此坐标轴的显示名称。", "Click to edit this axis label."),
    "Set the currently selected label": ("将标签编号设为当前最大编号加 1，方便绘制新编号目标。", "Set the selected label ID to the largest used label plus one."),
    "Delete selected points": ("删除当前选中的标记点（快捷键 1 / Delete）。", "Delete selected points (1 / Delete)."),
    "Add points": ("点击画面添加新标记点（快捷键 2 / P）。", "Add points on the canvas (2 / P)."),
    "Select points": ("框选或点击以选中标记点（快捷键 3 / S）。", "Click or drag to select points (3 / S)."),
    "Move to back": ("将选中形状移至底层（快捷键 B）。", "Send selected shapes to back (B)."),
    "Move to front": ("将选中形状移至顶层（快捷键 F）。", "Bring selected shapes to front (F)."),
    "Remove vertex": ("点击形状顶点将其删除（快捷键 1 / X）。", "Click a shape vertex to remove it (1 / X)."),
    "Insert vertex": ("点击形状边缘插入新顶点（快捷键 2 / I）。", "Click a shape edge to insert a vertex (2 / I)."),
    "Delete selected shapes": ("删除当前选中的形状（快捷键 Delete / Backspace）。", "Delete selected shapes (Delete / Backspace)."),
    "Select vertices": ("选中并拖动单个形状顶点（快捷键 4 / D）。", "Select and drag individual shape vertices (4 / D)."),
    "Select shapes": ("选中、移动或缩放整个形状（快捷键 5 / S）。", "Select, move or resize whole shapes (5 / S)."),
    "Add ellipses": ("在画面上绘制椭圆（快捷键 E）。", "Draw ellipses on the canvas (E)."),
    "Add rectangles": ("在画面上绘制矩形（快捷键 R）。", "Draw rectangles on the canvas (R)."),
    "Add polygons lasso": ("自由拖动套索绘制多边形（快捷键 Shift+P）。", "Freehand-draw a polygon lasso (Shift+P)."),
    "Add polygons": ("依次点击顶点绘制多边形（快捷键 P）。", "Click vertices to draw polygons (P)."),
    "Add polylines": ("连续拖动绘制折线路径（快捷键 Shift+L）。", "Freehand-draw polylines (Shift+L)."),
    "Add lines": ("在画面上绘制直线段（快捷键 L）。", "Draw straight line segments (L)."),
    "Add path": ("依次点击节点绘制折线路径（快捷键 T）。", "Click vertices to draw a polyline path (T)."),
    "Right click on button for playback": ("播放／暂停自动浏览切片；右键调整播放方向和帧率。", "Play/pause slice animation. Right-click to set direction and frame rate."),
    "Colorbar": ("显示当前色图的颜色范围。", "Show the current colormap's color range."),
    "Pick": ("拾取标签：点击像素查看并选中其编号。", "Pick a label ID by clicking a pixel."),
    "Paint": ("用画笔绘制当前标签；仅修改内存中的标签，除非另行保存。", "Paint with the selected label ID. Changes stay in memory unless saved."),
    "Fill": ("用当前标签填充区域；仅查看时请切回平移模式。", "Fill a region with the selected ID. Return to pan mode for viewing."),
    "Erase": ("擦除标签为背景 0；仅查看时请切回平移模式。", "Erase labels to background 0. Return to pan mode for viewing."),
    "Shuffle colors": ("重新分配标签颜色，不改变标签编号或数据。", "Shuffle label colors without changing IDs or data."),
    "Activate the label eraser": ("擦除标签为背景 0；仅查看时请保持平移模式。", "Erase labels to background 0. Stay in pan mode for viewing."),
    "Activate the paint brush": ("用当前编号绘制标签；编辑仅在内存中，除非另行保存。", "Paint with the selected ID. Edits stay in memory unless saved."),
    "Activate the polygon tool": ("绘制多边形区域并赋予当前标签编号。", "Draw a polygon region and assign the selected label ID."),
    "Activate the fill bucket": ("用当前编号填充标签区域；仅查看时请保持平移模式。", "Fill a region with the selected ID. Stay in pan mode for viewing."),
    "Preserve existing labels": ("编辑时保护已有非背景标签，避免覆盖。", "Protect existing non-background labels from being overwritten."),
    "Display only selected label": ("仅显示选中的标签编号，隐藏其他类别。", "Show only the selected label ID and hide other categories."),
}

# Menus, submenus, actions, dock titles, and button labels.
TEXT = {
    # Dock & panel titles
    "layer controls": "图层控制",
    "Layer controls": "图层控制",
    "Layer Controls": "图层控制",
    "layer list": "图层列表",
    "Layer list": "图层列表",
    "Layer List": "图层列表",
    "console": "控制台",
    "Console": "控制台",
    "Browse": "数据浏览",
    "Data browser": "数据浏览",
    "Ready": "就绪",
    " activity": " 活动",
    "Activity": "活动",
    "once": "单次",
    "continuous": "连续",
    "oblique": "斜切",
    "new": "新建",
    # Top-level menubar
    "File": "文件",
    "Edit": "编辑",
    "View": "视图",
    "Layers": "图层",
    "Window": "窗口",
    "Plugins": "插件",
    "Help": "帮助",
    "Debug": "调试",
    # File menu & submenus
    "Open File(s)...": "打开文件…",
    "Open Files...": "打开文件…",
    "Open Files as Stack...": "作为序列栈打开…",
    "Open Folder...": "打开文件夹…",
    "Open Sample": "打开示例数据",
    "Open with Plugin": "使用插件打开",
    "IO Utilities": "读写工具",
    "New Image from Clipboard": "从剪贴板新建图像",
    "New Layer": "新建图层",
    "Labels": "标签图层",
    "Points": "点图层",
    "Shapes": "形状图层",
    "Preferences": "偏好设置",
    "Save Selected Layer(s)...": "保存选中图层…",
    "Save Selected Layers...": "保存选中图层…",
    "Save All Layers...": "保存所有图层…",
    "Save Screenshot...": "保存截图…",
    "Save screenshot": "保存截图",
    "Confirm overwrite": "确认覆盖",
    "Save Screenshot with Viewer...": "保存带界面截图…",
    "Copy Screenshot to Clipboard": "复制截图到剪贴板",
    "Copy Screenshot with Viewer to Clipboard": "复制带界面截图到剪贴板",
    "Close Window": "关闭窗口",
    "Restart": "重启查看器",
    "Exit": "退出",
    # View menu & submenus
    "Toggle Full Screen": "切换全屏",
    "Toggle Menubar": "显示／隐藏菜单栏",
    "Toggle Menubar Visibility": "显示／隐藏菜单栏",
    "Toggle Play": "播放／暂停切片动画",
    "Toggle 2D/3D": "切换二维／三维",
    "Toggle 2D/3D Camera": "切换二维／三维视角",
    "Toggle Synced 2D/3D Camera": "同步二维／三维相机",
    "Toggle Console": "显示／隐藏控制台",
    "Toggle Grid": "显示／隐藏网格",
    "Toggle Layer Controls": "显示／隐藏图层控制",
    "Toggle Layer List": "显示／隐藏图层列表",
    "Toggle Layer Tooltips": "显示／隐藏图层悬停信息",
    "Toggle Activity Dock": "显示／隐藏后台活动面板",
    "Toggle Axis Visibility": "显示／隐藏坐标轴",
    "Toggle Dock Widget": "显示／隐藏停靠面板",
    "Reset View": "重置视图",
    "Fit to View": "适应窗口大小",
    "Zoom In": "放大",
    "Zoom Out": "缩小",
    "Camera": "相机视角",
    "Canvas Axes": "画布坐标轴",
    "Scene Axes": "三维场景坐标轴",
    "Scale Bar": "比例尺",
    "Text": "文字叠加",
    "Toggle Canvas Axes": "显示画布坐标轴",
    "Toggle Canvas Axes Arrows": "显示坐标轴箭头",
    "Toggle Canvas Axes Box": "显示坐标轴边框",
    "Toggle Canvas Axes Colored": "彩色坐标轴",
    "Toggle Canvas Axes Dashed": "虚线坐标轴",
    "Toggle Canvas Axes Labels": "显示坐标轴标签",
    "Toggle Scene Axes": "显示三维场景坐标轴",
    "Toggle Scene Axes Arrows": "显示三维轴箭头",
    "Toggle Scene Axes Colored": "彩色三维坐标轴",
    "Toggle Scene Axes Dashed": "虚线三维坐标轴",
    "Toggle Scene Axes Labels": "显示三维轴标签",
    "Toggle Scale Bar": "显示比例尺",
    "Toggle Scale Bar Box": "显示比例尺背景框",
    "Toggle Scale Bar Colored": "彩色比例尺",
    "Toggle Scale Bar Ticks": "显示比例尺刻度",
    # Layers menu & context actions
    "Visualize": "可视化显示",
    "Visualization": "可视化显示",
    "Annotate": "标注",
    "Data": "数据操作",
    "Metadata": "元数据",
    "Layer Type": "转换图层类型",
    "Transform": "几何变换",
    "Measure": "测量",
    "Filter": "滤波处理",
    "Segment": "分割",
    "Track": "追踪",
    "Classify": "分类",
    "Register": "配准",
    "Acquire": "采集",
    "Project": "体投影",
    "Projections": "体投影",
    "max projection": "最大值投影 (max)",
    "min projection": "最小值投影 (min)",
    "mean projection": "平均值投影 (mean)",
    "median projection": "中位数投影 (median)",
    "std projection": "标准差投影 (std)",
    "sum projection": "累加投影 (sum)",
    "Convert data type": "转换数据类型",
    "Convert to int8": "转换为 int8",
    "Convert to int16": "转换为 int16",
    "Convert to int32": "转换为 int32",
    "Convert to int64": "转换为 int64",
    "Convert to uint8": "转换为 uint8",
    "Convert to uint16": "转换为 uint16",
    "Convert to uint32": "转换为 uint32",
    "Convert to uint64": "转换为 uint64",
    "Convert to Labels": "转换为标签图层",
    "Convert to Image": "转换为图像图层",
    "Duplicate Layer": "复制图层",
    "Split Stack": "拆分序列栈",
    "Split RGB": "拆分 RGB 通道",
    "Merge to RGB": "合并为 RGB",
    "Merge to Stack": "合并为序列栈",
    "New layer from selected multiscale level": "从当前多尺度层级新建图层",
    "Toggle visibility": "显示／隐藏图层",
    "Toggle lock": "锁定／解锁图层",
    "Link Layers": "关联选中图层",
    "Unlink Layers": "取消图层关联",
    "Select Linked Layers": "选中已关联图层",
    "Show All Selected Layers": "显示所有选中图层",
    "Hide All Selected Layers": "隐藏所有选中图层",
    "Show All Unselected Layers": "显示所有未选中图层",
    "Hide All Unselected Layers": "隐藏所有未选中图层",
    "Bounding Box": "三维包围盒",
    "Colorbar": "色标条",
    "Border Colorbar": "边框色标条",
    "Face Colorbar": "填充色标条",
    "Name Overlay": "图层名称叠加",
    "Copy scale and transforms": "复制缩放与变换",
    "Copy all to clipboard": "复制全部变换到剪贴板",
    "Copy affine to clipboard": "复制仿射矩阵到剪贴板",
    "Copy rotate to clipboard": "复制旋转变换到剪贴板",
    "Copy scale to clipboard": "复制缩放比例到剪贴板",
    "Copy shear to clipboard": "复制错切变换到剪贴板",
    "Copy translate to clipboard": "复制平移偏移到剪贴板",
    "Copy units to clipboard": "复制单位到剪贴板",
    "Apply scale/transforms from Clipboard": "粘贴剪贴板中的缩放与变换",
    # Plugins, Window & Help menus
    "Install/Uninstall Plugins...": "安装／管理插件…",
    "napari builtins": "内置读写与工具",
    "napari SVG": "SVG 导出插件",
    "Builtin Reader (napari builtins)": "内置读取器",
    "Write Image (napari builtins)": "图像写入器（内置）",
    "Write Labels (napari builtins)": "标签写入器（内置）",
    "Write Points (napari builtins)": "点图层写入器（内置）",
    "Write Shapes (napari builtins)": "形状写入器（内置）",
    "Write Layer Data (napari builtins)": "图层数据写入器（内置）",
    "Write SVG (napari SVG)": "导出 SVG（内置）",
    "Write Labels SVG (napari SVG)": "导出标签 SVG（内置）",
    "Features table widget (napari builtins)": "特征表格面板（内置）",
    "Toggle shape dimensions measurement (napari builtins)": "显示形状尺寸测量（内置）",
    "Command Palette": "命令面板",
    "About napari": "关于 napari",
    "\u200enapari Info": "运行环境信息",
    "napari Info": "运行环境信息",
    "Take a tour": "快速导览",
    "Getting started ↗": "入门指南 ↗",
    "Tutorials ↗": "使用教程 ↗",
    "Tips and Tricks": "实用技巧",
    "Using Layers Guides ↗": "图层使用指南 ↗",
    "Examples Gallery ↗": "示例画廊 ↗",
    "Extend with Plugins ↗": "插件扩展指南 ↗",
    "Release Notes ↗": "版本更新说明 ↗",
    "Report an issue on GitHub ↗": "在 GitHub 反馈问题 ↗",
    "Contribute to napari ↗": "参与 napari 贡献 ↗",
    "napari homepage ↗": "napari 官方网站 ↗",
    "Show logs": "查看运行日志",
    "Welcome": "欢迎页面",
    # Debug menu
    "Performance Trace": "性能追踪",
    "Start Recording...": "开始录制…",
    "Stop Recording...": "停止录制…",
    "Empty": "无可用项",
    # Builtin sample dataset items
    "Astronaut (RGB)": "宇航员 (RGB)",
    "Balls": "球体示例",
    "Balls (3D)": "三维球体",
    "Binary Blobs": "二值斑块",
    "Binary Blobs (3D)": "三维二值斑块",
    "Brain (3D)": "三维脑部核磁",
    "Brick": "砖墙纹理",
    "Cat (RGB)": "猫咪 (RGB)",
    "Cell": "单细胞",
    "Cells (3D, 2Ch)": "三维双通道细胞",
    "Checkerboard": "棋盘格",
    "Clock": "时钟",
    "Coffee (RGB)": "咖啡 (RGB)",
    "Coins": "硬币",
    "Colorwheel (RGB)": "色轮 (RGB)",
    "Eagle": "老鹰",
    "Grass": "草地纹理",
    "Gravel": "砾石纹理",
    "Heat diffusion (4D)": "四维热扩散",
    "Horse": "骏马轮廓",
    "Hubble Deep Field (RGB)": "哈勃深空场 (RGB)",
    "Human Mitosis": "细胞有丝分裂",
    "Immunohistochemistry (RGB)": "免疫组化切片 (RGB)",
    "Kidney (3D, 3Ch)": "三维三通道肾脏",
    "Kidney (3D, RGB)": "三维肾脏 (RGB)",
    "Labeled Faces in the Wild": "人脸数据集",
    "Lily (4Ch)": "四通道百合花",
    "Microaneurysms": "微动脉瘤",
    "Moon": "月球表面",
    "Page": "书页文本",
    "Retina (RGB)": "视网膜 (RGB)",
    "Rocket (RGB)": "火箭 (RGB)",
    "Shepp Logan Phantom": "标准断层体模",
    "Skin (RGB)": "皮肤组织 (RGB)",
}

# Preferences dialog navigation, labels, descriptions, and buttons.
PREFERENCES_TEXT = {
    "Preferences": "偏好设置",
    "Application": "应用程序",
    "Appearance": "外观",
    "Plugins": "插件",
    "Shortcuts": "快捷键",
    "Advanced": "高级",
    "Experimental": "实验性功能",
    "----Plugin Preferences----": "──── 插件设置 ────",
    # Dialog buttons
    "Restore defaults": "恢复默认设置",
    "Cancel": "取消",
    "OK": "确定",
    "Reset font size": "重置默认字号",
    "Restore All Keybindings": "恢复全部默认快捷键",
    "Add": "添加",
    "Browse": "浏览…",
    "Save screenshot": "保存截图",
    "Restore Settings": "恢复默认设置",
    "Restart required": "需要重启生效",
    "Action": "操作",
    "Keybinding": "快捷键",
    "Alternative Keybinding": "备选快捷键",
    "Filename Pattern": "文件名匹配规则",
    "Reader Plugin": "读取插件",
    # Settings field titles & descriptions
    "Save window geometry": "保存窗口尺寸与位置",
    "Save window state": "保存面板停靠布局",
    "Show status bar": "显示底部状态栏",
    "GUI notification level": "界面通知级别",
    "Console notification level": "控制台通知级别",
    "Playback frames per second": "切片自动播放帧率 (FPS)",
    "Playback loop mode": "切片自动播放循环模式",
    "Depth Axis Orientation": "三维深度轴方向",
    "Vertical Axis Orientation": "垂直坐标轴方向",
    "Horizontal Axis Orientation": "水平坐标轴方向",
    "Confirm window or application closing": "关闭窗口前弹出确认提示",
    "Delay to treat button as hold in seconds": "长按按钮触发延迟（秒）",
    "Brush size on mouse move modifiers": "按住修饰键拖动鼠标调节画笔大小",
    "New labels data type": "新建标签图层默认数据类型",
    "Dask cache": "延迟加载缓存 (Dask)",
    "Cache size (GB)": "缓存大小上限 (GB)",
    "Enabled": "启用",
    "Float display precision": "状态栏浮点数显示位数",
    "Theme": "界面主题",
    "Logo variant": "应用徽标样式",
    "Font size": "界面字体大小",
    "Highlight": "悬停高亮样式",
    "Highlight thickness": "高亮线宽",
    "Highlight color": "高亮颜色",
    "Preview": "效果预览",
    "Select the highlight color and thickness to use when hovering over shapes/points.": "设置鼠标悬停在形状或标记点上时的高亮颜色与线条粗细。",
    "Show layer tooltips": "鼠标悬停图层列表时显示详情提示",
    "Update status based on layer": "根据当前选中图层与光标位置更新状态栏读数",
    "Group": "快捷键分组",
    "To edit, double-click the keybinding. To unbind a shortcut, use Backspace or Delete. To set Backspace or Delete, first unbind.": "双击快捷键单元格即可修改；按 Backspace 或 Delete 清除绑定。",
    "Enter a filename pattern to associate with a reader e.g. \"*.tif\" for all TIFF files.  Available readers will be filtered to those compatible with your pattern. Hover over a reader to see what patterns it accepts. \n\nYou can save a preference for a specific folder by listing the folder name with a \"/\" at the end (for example, \"/test_images/\"). \n\nFor documentation on valid filename patterns, see https://docs.python.org/3/library/fnmatch.html": "输入文件名通配符（如“*.tif”）以绑定默认读取插件；文件夹规则请以“/”结尾。悬停在读取器上可查看其支持的格式。",
    "Double-click Labels polygon completion radius (-1 to always complete)": "双击闭合多边形标签的像素半径（-1 表示始终闭合）",
    "Minimum distance threshold of shapes lasso and path tool": "形状套索与路径工具的最小采样间距",
    "Shapes polygon lasso and path RDP epsilon": "形状多边形／套索路径简化阈值 (RDP epsilon)",
    "Full path to a startup script": "启动时自动运行的 Python 脚本路径",
    "Enable fuzzy search in the command palette": "命令面板启用模糊搜索",
    "Similarity threshold (%) for fuzzy search in the command palette": "命令面板模糊搜索匹配度阈值 (%)",
    "Enable autoswapping rendering buffers.": "启用渲染缓冲区自动双缓冲交换",
    "Enable global multisampling.": "启用全局多重采样抗锯齿",
    "Colormap backend to use for Labels layer": "标签图层色图加速后端",
    "Triangulation backend to use for Shapes layer": "形状图层三角剖分加速后端",
    "Render Layers Asynchronously": "异步渲染图层",
    "Synced Camera": "多视图同步相机",
    "Generate GUI layer controls dynamically instead of using premade panels.": "动态生成图层控制面板（替代预置面板）",
    "Grid Stride": "网格步长",
    "Grid Width": "网格列数",
    "Grid Height": "网格行数",
    "Grid Spacing": "网格间距",
}


class LocalizedComboDelegate(QStyledItemDelegate):
    """Render localized QComboBox popup items while keeping underlying model values intact."""
    _seisgen_localized = True

    def __init__(self, help_owner, parent=None):
        super().__init__(parent)
        self._help = help_owner

    def displayText(self, value, locale):
        raw = super().displayText(value, locale)
        return translate_option(raw, self._help.language)


def _wrap_color_delegate(delegate, help_owner):
    """Wrap napari's ColorStyledDelegate so color bars stay intact with localized names."""
    cls = delegate.__class__

    class LocalizedColorDelegate(cls):
        _seisgen_localized = True

        def __init__(self, base_height, owner, parent=None):
            super().__init__(base_height, parent=parent)
            self._help = owner

        def displayText(self, value, locale):
            raw = super().displayText(value, locale)
            return translate_option(raw, self._help.language)

    return LocalizedColorDelegate(getattr(delegate, "base_height", 20), help_owner, delegate.parent())


class LocalizedHelp(QObject):
    """Localize UI chrome, menus, dialogs, and combo-box displays without mutating model callbacks."""

    def __init__(self, viewer, *, on_language_change=None):
        super().__init__(viewer.window._qt_window)
        self.viewer = viewer
        self.root = viewer.window._qt_window
        self.language = "zh"
        self._on_language_change = on_language_change
        self._detached = False
        app = QApplication.instance()
        if app is not None:
            app.installEventFilter(self)
        if hasattr(viewer, "events") and hasattr(viewer.events, "help"):
            viewer.events.help.connect(
                lambda *_a: not self._detached and QTimer.singleShot(0, self._localize_status_hint)
            )
        self.root.destroyed.connect(self._detach_app_filter)

    def _detach_app_filter(self, *_args):
        if self._detached:
            return
        self._detached = True
        app = QApplication.instance()
        if app is not None:
            app.removeEventFilter(self)

    def _notify_language_change(self, language):
        if self._on_language_change is not None:
            self._on_language_change(language)
            return
        controller = getattr(self.viewer, "_seisgen_controller", None)
        if controller is not None and hasattr(controller, "set_language"):
            controller.set_language(language)
        else:
            self.apply(language)

    def _owned_by_root(self, obj):
        parent = obj.parent()
        while parent is not None:
            if parent is self.root:
                return True
            parent = parent.parent()
        return False

    def _iter_owned_dialogs(self):
        dialogs = set(self.root.findChildren(QDialog))
        app = QApplication.instance()
        if app is not None:
            for top in app.topLevelWidgets():
                if isinstance(top, QDialog) and self._owned_by_root(top):
                    dialogs.add(top)
        return dialogs

    def apply(self, language):
        if self._detached:
            return
        self.language = language
        self._localize_forms(self.root)
        for dock in self.root.findChildren(QDockWidget):
            self._hook_dock(dock)
            self._localize_dock(dock)
        for widget in self.root.findChildren(QWidget):
            self._static_widget(widget)
            if isinstance(widget, QComboBox):
                self._localize_combo(widget)
        self._localize_status_hint()
        self._localize_menus_and_actions()
        for dialog in self._iter_owned_dialogs():
            self._localize_dialog(dialog)

    def _localize_forms(self, container):
        for form in container.findChildren(QFormLayout):
            for row in range(form.rowCount()):
                item = form.itemAt(row, QFormLayout.LabelRole)
                label = item.widget() if item else None
                if not isinstance(label, QLabel):
                    continue
                source = label.property("seisgen_source") or label.text()
                label.setProperty("seisgen_source", source)
                key = " ".join(source.lower().rstrip(":： ").split())
                if key in FIELDS:
                    zh, zh_tip, en_tip = FIELDS[key]
                    label.setText(zh + "：" if self.language == "zh" else source)
                    tip = zh_tip if self.language == "zh" else en_tip
                    label.setToolTip(tip)
                    self._field_help(form.itemAt(row, QFormLayout.FieldRole), tip)

    def _localize_menus_and_actions(self):
        menus = set(self.root.findChildren(QMenu))
        menubar = self.root.menuBar()
        if menubar is not None:
            for act in menubar.actions():
                if act.menu() is not None:
                    menus.add(act.menu())
        actions = set(self.root.findChildren(QAction))
        app = QApplication.instance()
        if app is not None:
            actions.update(app.findChildren(QAction))
        queue = list(menus)
        while queue:
            menu = queue.pop()
            self._localize_menu(menu)
            for act in menu.actions():
                actions.add(act)
                sub = act.menu()
                if sub is not None and sub not in menus:
                    menus.add(sub)
                    queue.append(sub)
        for action in actions:
            self._localize_action(action)

    def _hook_dock(self, dock):
        if dock.property("seisgen_dock_hooked"):
            return
        dock.setProperty("seisgen_dock_hooked", True)
        dock.topLevelChanged.connect(lambda *_a, d=dock: not self._detached and self._localize_dock(d))
        dock.dockLocationChanged.connect(lambda *_a, d=dock: not self._detached and self._localize_dock(d))

    def _localize_dock(self, dock):
        source = dock.property("seisgen_title")
        if source is None:
            source = dock.windowTitle()
            if source in TEXT:
                dock.setProperty("seisgen_title", source)
        if source in TEXT:
            dock.setWindowTitle(TEXT[source] if self.language == "zh" else source)
        bar = dock.titleBarWidget()
        if bar is not None:
            for child in [bar, *bar.findChildren(QWidget)]:
                self._static_widget(child)

    def _localize_status_hint(self):
        hint = self.root.findChild(QLabel, "help status")
        if hint is None:
            return
        current = hint.text()
        if not any("\u4e00" <= ch <= "\u9fff" for ch in current):
            hint.setProperty("seisgen_help_raw", current)
        raw = hint.property("seisgen_help_raw") or current
        if self.language != "zh":
            if current != raw:
                hint.setText(raw)
            return
        if not raw:
            return
        translated = raw
        replacements = (
            (" for activate the label eraser", " 橡皮擦除"),
            (" for activate the paint brush", " 画笔涂抹"),
            (" for activate the polygon tool", " 多边形标注"),
            (" for activate the fill bucket", " 区域填充"),
            (" for pick mode", " 拾取标签编号"),
            (" for add polygons lasso", " 套索绘制多边形"),
            (" for add polygons", " 绘制多边形"),
            (" for add polylines", " 绘制折线"),
            (" for add lines", " 绘制直线"),
            (" for add rectangles", " 绘制矩形"),
            (" for add ellipses", " 绘制椭圆"),
            (" for add path", " 绘制路径"),
            (" for select vertices", " 选择顶点"),
            (" for select shapes", " 选择形状"),
            (" for insert vertex", " 插入顶点"),
            (" for remove vertex", " 删除顶点"),
            (" for delete selected points", " 删除选中点"),
            (" for add points", " 添加标记点"),
            (" for select points", " 选择标记点"),
            (" for pan/zoom", " 平移／缩放"),
            (" to pan/zoom", " 平移／缩放"),
            (" for transform", " 几何变换"),
            (" for paint", " 画笔涂抹"),
            (" for fill", " 区域填充"),
            (" for erase", " 橡皮擦除"),
            (" for pick", " 拾取标签"),
            (" for polygon", " 多边形标注"),
            ("use ", "按 "),
            ("hold ", "按住 "),
        )
        for src, dst in replacements:
            translated = translated.replace(src, dst)
        if translated != current:
            hint.setText(translated)

    def _localize_menu_tree(self, menu, seen=None):
        if seen is None:
            seen = set()
        if menu in seen:
            return
        seen.add(menu)
        self._localize_menu(menu)
        for act in menu.actions():
            self._localize_action(act)
            sub = act.menu()
            if sub is not None:
                self._localize_menu_tree(sub, seen)

    def _localize_menu(self, menu):
        source = menu.property("seisgen_menu_source")
        if source is None:
            source = menu.title()
            menu.setProperty("seisgen_menu_source", source)
        key = source.replace("&", "").strip()
        if key in TEXT:
            menu.setTitle(TEXT[key] if self.language == "zh" else source)

    def _localize_action(self, action):
        if action.isSeparator():
            return
        source = action.property("seisgen_source")
        if source is None:
            source = action.text()
            action.setProperty("seisgen_source", source)
        key = source.replace("&", "").strip()
        if key in TEXT:
            blocker = QSignalBlocker(action)
            action.setText(TEXT[key] if self.language == "zh" else source)
            del blocker

    def _localize_combo(self, combo):
        if combo.property("seisgen_custom_combo") or combo.isEditable():
            return
        view = combo.view()
        delegate = view.itemDelegate() if view is not None else combo.itemDelegate()
        if not getattr(delegate, "_seisgen_localized", False):
            if delegate is not None and delegate.__class__.__name__ == "ColorStyledDelegate" and view is not None:
                view.setItemDelegate(_wrap_color_delegate(delegate, self))
            else:
                new_delegate = LocalizedComboDelegate(self, combo)
                if view is not None:
                    view.setItemDelegate(new_delegate)
                else:
                    combo.setItemDelegate(new_delegate)
        combo.update()
        if view is not None and view.viewport() is not None:
            view.viewport().update()

    def _localize_dialog(self, dialog):
        if dialog.__class__.__name__ == "PreferencesDialog":
            self.localize_preferences_dialog(dialog)
            return
        title_source = dialog.property("seisgen_title")
        if title_source is None:
            title_source = dialog.windowTitle()
            dialog.setProperty("seisgen_title", title_source)
        mapped = PREFERENCES_TEXT.get(title_source) or TEXT.get(title_source)
        if mapped:
            dialog.setWindowTitle(mapped if self.language == "zh" else title_source)
        self._localize_forms(dialog)
        for widget in dialog.findChildren(QWidget):
            self._static_widget(widget, extra_map=PREFERENCES_TEXT)
            if isinstance(widget, QComboBox):
                self._localize_combo(widget)

        for table in dialog.findChildren(QTableWidget):
            for col in range(table.columnCount()):
                h_item = table.horizontalHeaderItem(col)
                if h_item is None:
                    continue
                raw = h_item.data(256)
                if raw is None:
                    raw = h_item.text()
                    h_item.setData(256, raw)
                if raw in PREFERENCES_TEXT:
                    h_item.setText(PREFERENCES_TEXT[raw] if self.language == "zh" else raw)

    def localize_preferences_dialog(self, dialog):
        """Localize napari's PreferencesDialog and inject a synced Language selector."""
        title_source = dialog.property("seisgen_title")
        if title_source is None:
            title_source = dialog.windowTitle() or "Preferences"
            dialog.setProperty("seisgen_title", title_source)
        dialog.setWindowTitle("偏好设置" if self.language == "zh" else title_source)

        self._inject_preferences_language_row(dialog)

        nav = getattr(dialog, "_list", None)
        if nav is not None:
            for i in range(nav.count()):
                item = nav.item(i)
                raw = item.data(256)
                if raw is None:
                    raw = item.text()
                    item.setData(256, raw)
                if raw in PREFERENCES_TEXT:
                    item.setText(PREFERENCES_TEXT[raw] if self.language == "zh" else raw)

        for widget in dialog.findChildren(QWidget):
            self._static_widget(widget, extra_map=PREFERENCES_TEXT)
            if isinstance(widget, QComboBox):
                self._localize_combo(widget)

        for table in dialog.findChildren(QTableWidget):
            for col in range(table.columnCount()):
                h_item = table.horizontalHeaderItem(col)
                if h_item is None:
                    continue
                raw = h_item.data(256)
                if raw is None:
                    raw = h_item.text()
                    h_item.setData(256, raw)
                if raw in PREFERENCES_TEXT:
                    h_item.setText(PREFERENCES_TEXT[raw] if self.language == "zh" else raw)

        lang_row = dialog.findChild(QWidget, "seisgen_pref_language_row")
        if lang_row is not None:
            lbl = lang_row.findChild(QLabel, "seisgen_pref_language_label")
            desc = lang_row.findChild(QLabel, "seisgen_pref_language_desc")
            box = lang_row.findChild(QComboBox, "seisgen_pref_language")
            if lbl is not None:
                lbl.setText("界面语言" if self.language == "zh" else "Language")
            if desc is not None:
                desc.setText(
                    "切换软件菜单、设置与控制面板的显示语言（立即生效）。"
                    if self.language == "zh"
                    else "Switch display language for menus, settings, and controls (applies immediately)."
                )
            if box is not None:
                blocker = QSignalBlocker(box)
                box.setCurrentIndex(0 if self.language == "zh" else 1)
                del blocker

    def _inject_preferences_language_row(self, dialog):
        if dialog.findChild(QWidget, "seisgen_pref_language_row") is not None:
            return
        stack = getattr(dialog, "_stack", None)
        nav = getattr(dialog, "_list", None)
        if stack is None or nav is None:
            return
        target_index = 0
        for i in range(nav.count()):
            raw = nav.item(i).data(256) or nav.item(i).text()
            if raw in ("Appearance", "外观"):
                target_index = i
                break
        page = stack.widget(target_index)
        inner = page.widget() if hasattr(page, "widget") else page
        if inner is None or inner.layout() is None:
            return

        row = QWidget(inner)
        row.setObjectName("seisgen_pref_language_row")
        layout = QHBoxLayout(row)
        layout.setContentsMargins(4, 6, 4, 10)
        label = QLabel(row)
        label.setObjectName("seisgen_pref_language_label")
        combo = QComboBox(row)
        combo.setObjectName("seisgen_pref_language")
        combo.setProperty("seisgen_custom_combo", True)
        combo.addItems(["中文", "English"])
        combo.setCurrentIndex(0 if self.language == "zh" else 1)
        desc = QLabel(row)
        desc.setObjectName("seisgen_pref_language_desc")
        desc.setWordWrap(True)
        layout.addWidget(label, 1)
        layout.addWidget(combo, 1)
        layout.addWidget(desc, 2)

        def _changed(index):
            lang = "zh" if index == 0 else "en"
            if lang != self.language:
                self._notify_language_change(lang)
            self.localize_preferences_dialog(dialog)

        combo.currentIndexChanged.connect(_changed)
        inner.layout().insertWidget(0, row)

    def _field_help(self, item, tip):
        if not item:
            return
        if item.widget():
            for w in [item.widget(), *item.widget().findChildren(QWidget)]:
                if w.property("seisgen_original_tip") is None:
                    w.setProperty("seisgen_original_tip", w.toolTip())
                w.setProperty("seisgen_field_tip", tip)
                w.setToolTip(tip)
        elif item.layout():
            for i in range(item.layout().count()):
                self._field_help(item.layout().itemAt(i), tip)

    def _static_widget(self, widget, *, extra_map=None):
        if widget.objectName().startswith("seisgen_pref_language"):
            return
        panel = self.root.findChild(QWidget, "seisgen_control_panel")
        if panel is not None and (widget is panel or panel.isAncestorOf(widget)):
            return
        lookup = extra_map or {}
        if isinstance(widget, (QLabel, QAbstractButton, QCheckBox, QGroupBox)):
            getter = widget.title if isinstance(widget, QGroupBox) else widget.text
            setter = widget.setTitle if isinstance(widget, QGroupBox) else widget.setText
            source = widget.property("seisgen_source")
            if source is None:
                source = getter()
                if source in lookup or source in TEXT:
                    widget.setProperty("seisgen_source", source)
            mapped = lookup.get(source) or TEXT.get(source)
            if mapped is not None:
                setter(mapped if self.language == "zh" else source)
        if isinstance(widget, QDockWidget):
            source = widget.property("seisgen_title")
            if source is None:
                source = widget.windowTitle()
                if source in TEXT:
                    widget.setProperty("seisgen_title", source)
            if source in TEXT:
                widget.setWindowTitle(TEXT[source] if self.language == "zh" else source)
        source_tip = widget.property("seisgen_original_tip")
        if source_tip is None:
            source_tip = widget.toolTip()
            widget.setProperty("seisgen_original_tip", source_tip)
        field_tip = widget.property("seisgen_field_tip")
        if field_tip is not None:
            widget.setToolTip(field_tip)
        for prefix, values in ICONS.items():
            if source_tip.startswith(prefix):
                widget.setToolTip(values[0 if self.language == "zh" else 1])
                break
        if source_tip in lookup:
            widget.setToolTip(lookup[source_tip] if self.language == "zh" else source_tip)

    def eventFilter(self, obj, event):
        if self._detached:
            return False
        etype = event.type()
        if (
            etype == QEvent.Type.Paint
            and self.language == "zh"
            and isinstance(obj, QComboBox)
            and not obj.isEditable()
            and not obj.property("seisgen_custom_combo")
        ):
            raw = obj.currentText()
            translated = translate_option(raw, self.language)
            if translated != raw:
                painter = QStylePainter(obj)
                painter.setPen(obj.palette().color(QPalette.ColorRole.Text))
                opt = QStyleOptionComboBox()
                obj.initStyleOption(opt)
                opt.currentText = translated
                painter.drawComplexControl(QStyle.ComplexControl.CC_ComboBox, opt)
                painter.drawControl(QStyle.ControlElement.CE_ComboBoxLabel, opt)
                painter.end()
                return True
            return False
        if etype == QEvent.Type.Show:
            if isinstance(obj, QMenu):
                self._localize_menu_tree(obj)
            elif isinstance(obj, QDialog) and self._owned_by_root(obj):
                self._localize_dialog(obj)
                def _deferred_polish(d=obj):
                    if self._detached:
                        return
                    try:
                        import shiboken6
                        if not shiboken6.isValid(d):
                            return
                    except ImportError:
                        pass
                    self._localize_dialog(d)
                QTimer.singleShot(0, _deferred_polish)
            elif isinstance(obj, QDockWidget) and (obj.parent() is self.root or self.root.isAncestorOf(obj)):
                self._hook_dock(obj)
                self._localize_dock(obj)
            elif isinstance(obj, QWidget) and obj.objectName() == "QtCustomTitleBar":
                for child in [obj, *obj.findChildren(QWidget)]:
                    self._static_widget(child)
            elif isinstance(obj, QWidget) and self.root.isAncestorOf(obj):
                if isinstance(obj, QComboBox):
                    self._localize_combo(obj)
                else:
                    self._static_widget(obj)
        elif etype == QEvent.Type.ToolTip and isinstance(obj, QWidget):
            self._static_widget(obj)
        return False
