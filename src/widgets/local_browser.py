"""本地文件浏览面板。"""

from __future__ import annotations

import os

from PyQt6.QtCore import QDir, QIdentityProxyModel, QModelIndex, Qt, QUrl, pyqtSignal
from PyQt6.QtGui import QDesktopServices, QFileSystemModel
from PyQt6.QtWidgets import (
    QAbstractItemView,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QVBoxLayout,
    QWidget,
)
from qfluentwidgets import (
    Action,
    BodyLabel,
    IconWidget,
    InfoBar,
    InfoBarPosition,
    LineEdit,
    RoundMenu,
    SimpleCardWidget,
    TransparentToolButton,
    TreeView,
    qconfig,
)
from qfluentwidgets import (
    FluentIcon as FIF,
)

from src.app.theme import apply_table_header_style
from src.utils.helpers import open_in_explorer
from src.widgets.common import install_tooltip


class _HeaderProxyModel(QIdentityProxyModel):
    """只改表头文字的代理模型（QFileSystemModel 的表头跟随系统语言）。"""

    _HEADERS = {0: '名称', 1: '大小', 3: '修改时间'}

    def headerData(self, section, orientation, role=Qt.ItemDataRole.DisplayRole):  # noqa: N802
        if (
            orientation == Qt.Orientation.Horizontal
            and role == Qt.ItemDataRole.DisplayRole
            and section in self._HEADERS
        ):
            return self._HEADERS[section]
        return super().headerData(section, orientation, role)


class LocalBrowserPane(SimpleCardWidget):
    """左侧：本机文件列表，支持拖拽到打印机面板。"""

    uploadRequested = pyqtSignal(list)

    def __init__(self, start_dir: str | None = None, parent: QWidget | None = None):
        super().__init__(parent)
        self._current = ''
        self._build_ui()
        self.navigate(start_dir or os.path.expanduser('~'))

    # ------------------------------------------------------------------ 构建

    def _build_ui(self) -> None:
        self.setObjectName('localPane')
        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 10, 12, 10)
        layout.setSpacing(8)

        header = QHBoxLayout()
        header.setSpacing(4)
        icon = IconWidget(FIF.HOME, self)
        icon.setFixedSize(16, 16)
        header.addWidget(icon)
        header.addWidget(BodyLabel('本地电脑', self))
        header.addStretch(1)
        self.btn_up = self._tool_button(FIF.UP, '上一级', self.go_up)
        self.btn_refresh = self._tool_button(FIF.SYNC, '刷新', self.refresh)
        self.btn_open = self._tool_button(FIF.FOLDER, '在资源管理器中打开', self._open_current)
        for button in (self.btn_up, self.btn_refresh, self.btn_open):
            header.addWidget(button)
        layout.addLayout(header)

        self.pathEdit = LineEdit(self)
        self.pathEdit.setPlaceholderText('输入本地路径后回车')
        self.pathEdit.setClearButtonEnabled(False)
        self.pathEdit.returnPressed.connect(self._on_path_entered)
        layout.addWidget(self.pathEdit)

        self.model = QFileSystemModel(self)
        self.model.setFilter(QDir.Filter.AllDirs | QDir.Filter.Files | QDir.Filter.Drives | QDir.Filter.NoDotAndDotDot)
        self.model.setReadOnly(True)

        self.proxy = _HeaderProxyModel(self)
        self.proxy.setSourceModel(self.model)

        self.tree = TreeView(self)
        self.tree.setModel(self.proxy)
        self.tree.setFrameShape(QFrame.Shape.NoFrame)
        self.tree.setRootIsDecorated(False)
        self.tree.setExpandsOnDoubleClick(False)
        self.tree.setUniformRowHeights(True)
        self.tree.setSortingEnabled(False)
        self.tree.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.tree.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.tree.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.tree.setDragEnabled(True)
        self.tree.setDragDropMode(QAbstractItemView.DragDropMode.DragOnly)
        self.tree.setDefaultDropAction(Qt.DropAction.CopyAction)
        self.tree.doubleClicked.connect(self._on_double_clicked)
        self.tree.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.tree.customContextMenuRequested.connect(self._show_menu)

        tree_header = self.tree.header()
        tree_header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        tree_header.setSectionResizeMode(1, QHeaderView.ResizeMode.Fixed)
        tree_header.setSectionResizeMode(3, QHeaderView.ResizeMode.Fixed)
        self.tree.setColumnWidth(1, 88)
        self.tree.setColumnWidth(3, 132)
        self.tree.setColumnHidden(2, True)
        apply_table_header_style(tree_header)
        qconfig.themeChanged.connect(lambda: apply_table_header_style(self.tree.header()))
        layout.addWidget(self.tree, 1)

    def _tool_button(self, icon, tip: str, slot) -> TransparentToolButton:
        button = TransparentToolButton(icon, self)
        button.setFixedSize(30, 30)
        install_tooltip(button, tip)
        button.clicked.connect(slot)
        return button

    # ------------------------------------------------------------------ 导航

    def current_dir(self) -> str:
        return self._current

    def navigate(self, path: str) -> bool:
        path = os.path.abspath(os.path.expanduser(path))
        if not os.path.isdir(path):
            return False
        self._current = path
        self.model.setRootPath(path)
        self.tree.setRootIndex(self.proxy.mapFromSource(self.model.index(path)))
        self.pathEdit.setText(path)
        self.pathEdit.setCursorPosition(0)
        self.btn_up.setEnabled(os.path.dirname(path) not in (path, ''))
        return True

    def go_up(self) -> None:
        if not self._current:
            return
        parent = os.path.dirname(self._current)
        if parent and parent != self._current:
            self.navigate(parent)

    def refresh(self) -> None:
        if self._current:
            self.navigate(self._current)

    def _open_current(self) -> None:
        if self._current:
            open_in_explorer(self._current)

    def _on_path_entered(self) -> None:
        text = self.pathEdit.text().strip()
        if not self.navigate(text):
            InfoBar.warning(
                title='路径不可用',
                content=f'找不到文件夹：{text}',
                parent=self.window(),
                position=InfoBarPosition.TOP_RIGHT,
                duration=2500,
            )
            self.pathEdit.setText(self._current)

    def _on_double_clicked(self, index: QModelIndex) -> None:
        path = self._path_of(index)
        if os.path.isdir(path):
            self.navigate(path)
        else:
            QDesktopServices.openUrl(QUrl.fromLocalFile(path))

    # ------------------------------------------------------------------ 选择

    def _path_of(self, index: QModelIndex) -> str:
        return self.model.filePath(self.proxy.mapToSource(index))

    def selected_paths(self) -> list[str]:
        indexes = self.tree.selectionModel().selectedRows(0) if self.tree.selectionModel() else []
        return [self._path_of(index) for index in indexes]

    def _show_menu(self, pos) -> None:
        paths = self.selected_paths()
        menu = RoundMenu(parent=self.tree)

        upload_action = Action(FIF.UP, '上传到打印机', self)
        upload_action.setEnabled(bool(paths))
        upload_action.triggered.connect(lambda: self.uploadRequested.emit(paths))
        menu.addAction(upload_action)

        menu.addSeparator()
        open_action = Action(FIF.DOCUMENT, '打开', self)
        open_action.setEnabled(bool(paths))
        open_action.triggered.connect(lambda: self._open_paths(paths))
        menu.addAction(open_action)

        copy_action = Action(FIF.COPY, '复制路径', self)
        copy_action.setEnabled(bool(paths))
        copy_action.triggered.connect(lambda: self._copy_paths(paths))
        menu.addAction(copy_action)

        menu.exec(self.tree.viewport().mapToGlobal(pos))

    @staticmethod
    def _open_paths(paths: list[str]) -> None:
        for path in paths:
            if os.path.isdir(path):
                open_in_explorer(path)
            else:
                QDesktopServices.openUrl(QUrl.fromLocalFile(path))

    def _copy_paths(self, paths: list[str]) -> None:
        if not paths:
            return
        from PyQt6.QtWidgets import QApplication

        QApplication.clipboard().setText('\n'.join(paths))
