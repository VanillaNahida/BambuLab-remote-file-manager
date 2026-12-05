"""打印机文件浏览面板。"""

from __future__ import annotations

import posixpath

from PyQt6.QtCore import QModelIndex, QSize, Qt, pyqtSignal
from PyQt6.QtGui import QKeySequence, QShortcut, QStandardItem, QStandardItemModel
from PyQt6.QtWidgets import QAbstractItemView, QFrame, QHBoxLayout, QHeaderView, QStackedWidget, QVBoxLayout, QWidget
from qfluentwidgets import (
    Action,
    BodyLabel,
    CaptionLabel,
    IconWidget,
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

from src.app.theme import TEXT_SECONDARY, apply_table_header_style
from src.utils.helpers import format_timestamp, human_size
from src.widgets.common import Placeholder, file_icon, install_tooltip

COL_NAME = 0
COL_SIZE = 1
COL_TIME = 2


class _RemoteTree(TreeView):
    """接受从本地面板拖来的文件。"""

    filesDropped = pyqtSignal(list)

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setAcceptDrops(True)
        self.setDragDropMode(QAbstractItemView.DragDropMode.DropOnly)
        self.setDropIndicatorShown(True)

    def dragEnterEvent(self, event) -> None:  # noqa: N802
        if event.mimeData().hasUrls():
            event.acceptProposedAction()
        else:
            super().dragEnterEvent(event)

    def dragMoveEvent(self, event) -> None:  # noqa: N802
        if event.mimeData().hasUrls():
            event.acceptProposedAction()
        else:
            super().dragMoveEvent(event)

    def dropEvent(self, event) -> None:  # noqa: N802
        mime = event.mimeData()
        if mime.hasUrls():
            paths = [url.toLocalFile() for url in mime.urls() if url.isLocalFile()]
            if paths:
                self.filesDropped.emit(paths)
                event.acceptProposedAction()
                return
        super().dropEvent(event)


class RemoteBrowserPane(SimpleCardWidget):
    """右侧：打印机存储上的文件列表。"""

    enterRequested = pyqtSignal(str)
    downloadRequested = pyqtSignal(list)
    deleteRequested = pyqtSignal(list)
    renameRequested = pyqtSignal(dict)
    newFolderRequested = pyqtSignal()
    refreshRequested = pyqtSignal()
    uploadDropped = pyqtSignal(list)
    uploadFilesRequested = pyqtSignal()
    uploadFolderRequested = pyqtSignal()
    openDownloadDirRequested = pyqtSignal()

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self._path = '/'
        self._connected = False
        self._single_mode = False
        self._entries: list[dict] = []
        self._build_ui()

    # ------------------------------------------------------------------ 构建

    def _build_ui(self) -> None:
        self.setObjectName('remotePane')
        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 10, 12, 10)
        layout.setSpacing(8)

        header = QHBoxLayout()
        header.setSpacing(4)
        icon = IconWidget(FIF.PRINT, self)
        icon.setFixedSize(16, 16)
        header.addWidget(icon)
        header.addWidget(BodyLabel('打印机存储', self))

        self.selLabel = CaptionLabel('', self)
        self.selLabel.setTextColor(*TEXT_SECONDARY)
        self.selLabel.setVisible(False)
        header.addSpacing(6)
        header.addWidget(self.selLabel)
        header.addStretch(1)

        self.btn_up = self._tool_button(FIF.UP, '上一级', self.go_up)
        self.btn_refresh = self._tool_button(FIF.SYNC, '刷新列表 (F5)', lambda: self.refreshRequested.emit())
        self.btn_upload = self._tool_button(FIF.SEND, '上传文件 / 文件夹', self._show_upload_menu)
        self.btn_download = self._tool_button(FIF.DOWNLOAD, '下载选中项', self._emit_download)
        self.btn_new_folder = self._tool_button(FIF.FOLDER_ADD, '新建文件夹', lambda: self.newFolderRequested.emit())
        self.btn_rename = self._tool_button(FIF.EDIT, '重命名（单个）', self._emit_rename)
        self.btn_delete = self._tool_button(FIF.DELETE, '删除选中项 (Delete)', self._emit_delete)
        for button in (
            self.btn_up,
            self.btn_refresh,
            self.btn_upload,
            self.btn_download,
            self.btn_new_folder,
            self.btn_rename,
            self.btn_delete,
        ):
            header.addWidget(button)
        layout.addLayout(header)

        self.pathEdit = LineEdit(self)
        self.pathEdit.setPlaceholderText('/cache')
        self.pathEdit.setClearButtonEnabled(False)
        self.pathEdit.returnPressed.connect(self._on_path_entered)
        layout.addWidget(self.pathEdit)

        self.model = QStandardItemModel(0, 3, self)
        self.model.setHorizontalHeaderLabels(['名称', '大小', '修改时间'])

        self.tree = _RemoteTree(self)
        self.tree.setModel(self.model)
        self.tree.setFrameShape(QFrame.Shape.NoFrame)
        self.tree.setRootIsDecorated(False)
        self.tree.setUniformRowHeights(True)
        self.tree.setSortingEnabled(False)
        self.tree.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.tree.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.tree.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.tree.doubleClicked.connect(self._on_double_clicked)
        self.tree.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.tree.customContextMenuRequested.connect(self._show_menu)
        self.tree.filesDropped.connect(self.uploadDropped.emit)
        self.tree.setIconSize(QSize(16, 16))
        self.tree.setTextElideMode(Qt.TextElideMode.ElideRight)

        tree_header = self.tree.header()
        tree_header.setSectionResizeMode(COL_NAME, QHeaderView.ResizeMode.Stretch)
        tree_header.setSectionResizeMode(COL_SIZE, QHeaderView.ResizeMode.Fixed)
        tree_header.setSectionResizeMode(COL_TIME, QHeaderView.ResizeMode.Fixed)
        self.tree.setColumnWidth(COL_SIZE, 88)
        self.tree.setColumnWidth(COL_TIME, 132)
        apply_table_header_style(tree_header)
        qconfig.themeChanged.connect(lambda: apply_table_header_style(self.tree.header()))

        self.placeholder = Placeholder(FIF.CLOUD, '未连接打印机', '填写上方 IP 与访问码后点击「连接」')
        self.stack = QStackedWidget(self)
        self.stack.addWidget(self.placeholder)
        self.stack.addWidget(self.tree)
        layout.addWidget(self.stack, 1)

        self.hintLabel = CaptionLabel('提示：可将左侧文件直接拖到这里上传', self)
        self.hintLabel.setTextColor(*TEXT_SECONDARY)
        layout.addWidget(self.hintLabel)

        self.tree.selectionModel().selectionChanged.connect(self._update_actions)
        self._delete_shortcut = QShortcut(QKeySequence(Qt.Key.Key_Delete), self.tree)
        self._delete_shortcut.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
        self._delete_shortcut.activated.connect(self._emit_delete)

        self.set_connected(False)

    def _tool_button(self, icon, tip: str, slot) -> TransparentToolButton:
        button = TransparentToolButton(icon, self)
        button.setFixedSize(30, 30)
        install_tooltip(button, tip)
        button.clicked.connect(slot)
        return button

    # ------------------------------------------------------------------ 状态

    def current_path(self) -> str:
        return self._path

    def set_connected(self, connected: bool) -> None:
        self._connected = connected
        self.pathEdit.setEnabled(connected)
        if not connected:
            self._entries = []
            self.model.removeRows(0, self.model.rowCount())
            self._path = '/'
            self.pathEdit.clear()
            self.placeholder.set_text('未连接打印机', '填写上方 IP 与访问码后点击「连接」')
            self.stack.setCurrentIndex(0)
            self.hintLabel.setText('提示：连接后可以在打印机存储里浏览、上传和下载文件')
        else:
            self._apply_hint()
        self._update_actions()

    def set_hint_mode(self, single_column: bool) -> None:
        """单列模式下本地面板不可见，提示改成拖拽 / 工具栏说明。"""
        self._single_mode = single_column
        if self._connected:
            self._apply_hint()

    def _apply_hint(self) -> None:
        self.hintLabel.setText(
            '提示：可从资源管理器拖入文件，或用工具栏「上传」批量上传'
            if self._single_mode
            else '提示：可将左侧文件直接拖到这里上传'
        )

    def set_path(self, path: str) -> None:
        self._path = path or '/'
        self.pathEdit.setText(self._path)
        self.pathEdit.setCursorPosition(0)
        self._update_actions()

    def set_entries(self, path: str, entries: list[dict]) -> None:
        self.set_path(path)
        self._entries = list(entries)
        self._connected = True

        self.model.removeRows(0, self.model.rowCount())
        for entry in self._entries:
            name_item = QStandardItem(file_icon(entry['name'], entry['is_dir']), entry['name'])
            name_item.setEditable(False)
            name_item.setData(entry, Qt.ItemDataRole.UserRole)

            size_text = '—' if entry['is_dir'] else human_size(entry.get('size'))
            size_item = QStandardItem(size_text)
            size_item.setEditable(False)
            size_item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)

            time_item = QStandardItem(format_timestamp(entry.get('mtime')))
            time_item.setEditable(False)

            self.model.appendRow([name_item, size_item, time_item])

        if self._entries:
            self.stack.setCurrentIndex(1)
            self.tree.scrollToTop()
        else:
            self.placeholder.set_text('这个文件夹是空的', '可以把左侧的文件拖进来，或点击上方「新建文件夹」')
            self.stack.setCurrentIndex(0)

    def show_message(self, title: str, hint: str = '') -> None:
        self.placeholder.set_text(title, hint)
        self.stack.setCurrentIndex(0)
        self._entries = []
        self.model.removeRows(0, self.model.rowCount())

    def show_tree(self) -> None:
        self.stack.setCurrentIndex(1)

    # ------------------------------------------------------------------ 导航

    def go_up(self) -> None:
        if self._path in ('/', ''):
            return
        parent = posixpath.dirname(self._path.rstrip('/')) or '/'
        self.enterRequested.emit(parent)

    def _on_path_entered(self) -> None:
        text = self.pathEdit.text().strip() or '/'
        self.enterRequested.emit(text)

    def _on_double_clicked(self, index: QModelIndex) -> None:
        entry = self.model.itemFromIndex(index.siblingAtColumn(COL_NAME)).data(Qt.ItemDataRole.UserRole)
        if not entry:
            return
        if entry['is_dir']:
            self.enterRequested.emit(entry['path'])
        else:
            self.downloadRequested.emit([entry])

    # ------------------------------------------------------------------ 选择

    def selected_entries(self) -> list[dict]:
        if not self.tree.selectionModel():
            return []
        rows = self.tree.selectionModel().selectedRows(COL_NAME)
        entries = []
        for index in rows:
            item = self.model.itemFromIndex(index)
            entry = item.data(Qt.ItemDataRole.UserRole) if item else None
            if entry:
                entries.append(entry)
        return entries

    def _emit_rename(self) -> None:
        entries = self.selected_entries()
        if len(entries) == 1:
            self.renameRequested.emit(entries[0])

    def _emit_download(self) -> None:
        entries = self.selected_entries()
        if entries:
            self.downloadRequested.emit(entries)

    def _emit_delete(self) -> None:
        entries = self.selected_entries()
        if entries:
            self.deleteRequested.emit(entries)

    def select_all(self) -> None:
        self.tree.selectAll()

    def _update_actions(self) -> None:
        """工具栏按钮的可用状态跟着连接状态与选中数量走。"""
        entries = self.selected_entries()
        connected = self._connected
        self.btn_up.setEnabled(connected and self._path != '/')
        self.btn_refresh.setEnabled(connected)
        self.btn_upload.setEnabled(connected)
        self.btn_download.setEnabled(connected and bool(entries))
        self.btn_new_folder.setEnabled(connected)
        self.btn_rename.setEnabled(connected and len(entries) == 1)
        self.btn_delete.setEnabled(connected and bool(entries))

        if entries:
            self.selLabel.setText(f'已选 {len(entries)} 项')
            self.selLabel.setVisible(True)
        else:
            self.selLabel.setVisible(False)

    def _show_upload_menu(self) -> None:
        menu = RoundMenu(parent=self)
        file_action = Action(FIF.DOCUMENT, '上传文件…', self)
        file_action.triggered.connect(self.uploadFilesRequested.emit)
        menu.addAction(file_action)

        folder_action = Action(FIF.FOLDER, '上传文件夹…', self)
        folder_action.triggered.connect(self.uploadFolderRequested.emit)
        menu.addAction(folder_action)

        menu.exec(self.mapToGlobal(self.btn_upload.geometry().bottomLeft()))

    def _show_menu(self, pos) -> None:
        entries = self.selected_entries()
        count = len(entries)
        menu = RoundMenu(parent=self.tree)

        upload_file_action = Action(FIF.SEND, '上传文件…', self)
        upload_file_action.setEnabled(self._connected)
        upload_file_action.triggered.connect(self.uploadFilesRequested.emit)
        menu.addAction(upload_file_action)

        upload_folder_action = Action(FIF.FOLDER, '上传文件夹…', self)
        upload_folder_action.setEnabled(self._connected)
        upload_folder_action.triggered.connect(self.uploadFolderRequested.emit)
        menu.addAction(upload_folder_action)
        menu.addSeparator()

        download_action = Action(FIF.DOWNLOAD, f'下载所选（{count} 项）' if count > 1 else '下载到本地', self)
        download_action.setEnabled(bool(entries))
        download_action.triggered.connect(lambda: self.downloadRequested.emit(entries))
        menu.addAction(download_action)

        rename_action = Action(FIF.EDIT, '重命名', self)
        rename_action.setEnabled(count == 1)
        rename_action.triggered.connect(self._emit_rename)
        menu.addAction(rename_action)

        delete_action = Action(FIF.DELETE, f'删除所选（{count} 项）' if count > 1 else '删除', self)
        delete_action.setEnabled(bool(entries))
        delete_action.triggered.connect(self._emit_delete)
        menu.addAction(delete_action)

        menu.addSeparator()
        select_all_action = Action(FIF.ACCEPT, '全选 (Ctrl+A)', self)
        select_all_action.setEnabled(bool(self._entries))
        select_all_action.triggered.connect(self.select_all)
        menu.addAction(select_all_action)

        refresh_action = Action(FIF.SYNC, '刷新', self)
        refresh_action.setEnabled(self._connected)
        refresh_action.triggered.connect(lambda: self.refreshRequested.emit())
        menu.addAction(refresh_action)

        folder_action = Action(FIF.FOLDER_ADD, '新建文件夹', self)
        folder_action.setEnabled(self._connected)
        folder_action.triggered.connect(lambda: self.newFolderRequested.emit())
        menu.addAction(folder_action)

        menu.addSeparator()
        open_dir_action = Action(FIF.FOLDER, '打开本地下载目录', self)
        open_dir_action.triggered.connect(self.openDownloadDirRequested.emit)
        menu.addAction(open_dir_action)

        menu.exec(self.tree.viewport().mapToGlobal(pos))
