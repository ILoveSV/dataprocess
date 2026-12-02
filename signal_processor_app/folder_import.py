"""Review the mapping from each immediate subfolder to a data group."""

import re
from pathlib import Path

from PyQt5.QtCore import QSignalBlocker, Qt
from PyQt5.QtWidgets import (
    QComboBox, QDialog, QDialogButtonBox, QHBoxLayout, QHeaderView, QLabel,
    QPushButton, QTableWidget, QTableWidgetItem, QVBoxLayout,
)

from shared_widgets import task_message


def _natural_key(name):
    return tuple((1, int(part)) if part.isdigit() else (0, part.casefold())
                 for part in re.split(r'([0-9]+)', name))


def scan_subfolders(root):
    """Return immediate subfolders with their supported, direct child files."""
    root = Path(root)
    folders = sorted((p for p in root.iterdir() if p.is_dir()), key=lambda p: _natural_key(p.name))
    result = []
    for folder in folders:
        files = [p for p in folder.iterdir()
                 if p.is_file() and p.suffix.lower() in ('.tdms', '.npy', '.csv')]
        result.append((folder.name, sorted(files, key=lambda p: _natural_key(p.name))))
    return result


class FolderImportDialog(QDialog):
    def __init__(self, parent, directory, folders, state_names, existing_labels):
        super().__init__(parent)
        self.setWindowTitle("子文件夹导入预览")
        self.resize(1000, 560)
        self.state_names = list(state_names)
        self.existing_labels = set(existing_labels)
        self.records = []
        self.rows = []
        layout = QVBoxLayout(self)
        location = QLabel(directory)
        location.setTextInteractionFlags(Qt.TextSelectableByMouse)
        layout.addWidget(location)
        hint = QLabel(
            "每个子文件夹最多导入一个文件。只有一个候选时会预选；多个候选由你选择。"
            "有候选文件的行默认按顺序关联实验状态，可逐行修改或跳过。")
        hint.setWordWrap(True)
        layout.addWidget(hint)

        actions = QHBoxLayout()
        actions.addWidget(QLabel("从状态"))
        self.start_state = QComboBox()
        self.start_state.addItems(self.state_names)
        actions.addWidget(self.start_state)
        fill_btn = QPushButton("按表格顺序填状态")
        fill_btn.setToolTip("从所选起始状态重新填充，保留手动设置的行")
        fill_btn.setEnabled(bool(self.state_names))
        fill_btn.clicked.connect(self.fill_states)
        actions.addWidget(fill_btn)
        actions.addStretch()
        layout.addLayout(actions)

        table = QTableWidget(len(folders), 4)
        table.setHorizontalHeaderLabels(["子文件夹", "数据组标签（可编辑）", "实际数据文件", "实验状态"])
        table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        layout.addWidget(table)
        for row, (name, candidates) in enumerate(folders):
            folder_item = QTableWidgetItem(name)
            folder_item.setFlags(folder_item.flags() & ~Qt.ItemIsEditable)
            table.setItem(row, 0, folder_item)
            label = QTableWidgetItem(name)
            table.setItem(row, 1, label)

            files = QComboBox()
            skip_label = ('跳过（无支持的文件）' if not candidates else
                          f'跳过（{len(candidates)} 个候选，请选择）' if len(candidates) > 1 else '跳过')
            files.addItem(skip_label, '')
            for candidate in candidates:
                files.addItem(candidate.name, str(candidate))
                files.setItemData(files.count() - 1, str(candidate), Qt.ToolTipRole)
            if len(candidates) == 1:
                files.setCurrentIndex(1)
            files.setEnabled(bool(candidates))
            table.setCellWidget(row, 2, files)

            states = QComboBox()
            states.addItem("未关联", '')
            for state in self.state_names:
                states.addItem(state, state)
            states.activated.connect(
                lambda _index, combo=states: combo.setProperty('manuallyAssigned', True))
            table.setCellWidget(row, 3, states)
            self.rows.append((label, files, states))

        self.summary = QLabel()
        layout.addWidget(self.summary)
        buttons = QDialogButtonBox(QDialogButtonBox.Cancel)
        buttons.button(QDialogButtonBox.Cancel).setText("取消")
        self.import_btn = buttons.addButton("导入已选文件", QDialogButtonBox.AcceptRole)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        for _, files, states in self.rows:
            files.currentIndexChanged.connect(self.update_summary)
            states.currentIndexChanged.connect(self.update_summary)
        self.fill_states()

    def fill_states(self):
        used = {states.currentData() for _, files, states in self.rows
                if files.count() > 1 and states.property('manuallyAssigned')}
        order = self.state_names[max(0, self.start_state.currentIndex()):]
        available = iter(state for state in order if state not in used)
        for _, files, states in self.rows:
            if files.count() > 1 and not states.property('manuallyAssigned'):
                state = next(available, '')
                blocker = QSignalBlocker(states)
                states.setCurrentIndex(states.findData(state))
                blocker.unblock()
        self.update_summary()

    def update_summary(self):
        chosen = [states for _, files, states in self.rows if files.currentData()]
        unassigned = sum(not states.currentData() for states in chosen)
        self.summary.setText(f"待导入 {len(chosen)} 组 · 跳过 {len(self.rows) - len(chosen)} 个文件夹"
                             f" · 未关联状态 {unassigned} 组")
        self.import_btn.setEnabled(bool(chosen))

    def accept(self):
        labels = self.existing_labels.copy()
        records = []
        for item, files, states in self.rows:
            filepath = files.currentData()
            if not filepath:
                continue
            label = item.text().strip()
            if not label or label in labels:
                task_message(self, "请检查标签",
                             f"标签「{label}」为空或重复，请在预览表里修改。")
                return
            labels.add(label)
            records.append((label, filepath, states.currentData()))
        if records:
            self.records = records
            super().accept()
