"""Save the desktop session without copying waveform data."""

import hashlib
import json
from pathlib import Path

from PyQt5.QtCore import QIODevice, QObject, QSaveFile, QStandardPaths, QTimer
from PyQt5.QtWidgets import (
    QAbstractButton, QComboBox, QDoubleSpinBox, QLineEdit, QListWidget,
    QListWidgetItem, QSpinBox, QWidget,
)

from experiment_state import REPORT_MANAGER, STATE_REGISTRY, ReportBlock
from shared_widgets import ExperimentStateMapper, task_message


GROUP_LISTS = {'groups': 'group_list', 'exp_groups': 'exp_list', 'bg_groups': 'bg_list'}
GROUP_FIELDS = ('filepath', 'label', 'experiment_state', 'bg_label',
                'display_slice_start', 'display_slice_end')
SENSITIVITY_ROLES = ('exp', 'bg', 'exp1', 'exp2', 'bg1', 'bg2')


def _parts(page):
    yield '', page
    if hasattr(page, 'subtab_a'):
        yield 'subtab_a.', page.subtab_a
        yield 'subtab_b.', page.subtab_b


def _controls(owner):
    for name, value in vars(owner).items():
        if isinstance(value, dict) and 'widgets' in name:
            for field, widget in value.items():
                yield f'{name}.{field}', widget
        elif isinstance(value, ExperimentStateMapper) or (
                isinstance(value, QWidget) and hasattr(value, 'selection_changed')
                and hasattr(value, 'get_selected_channel')):
            for field, widget in _controls(value):
                yield f'{name}.{field}', widget
        elif isinstance(value, QWidget):
            yield name, value


def _capture_controls(page):
    values = {}
    for prefix, part in _parts(page):
        for name, widget in _controls(part):
            key = prefix + name
            if isinstance(widget, QComboBox) and widget.count():
                values[key] = widget.currentText()
            elif isinstance(widget, (QSpinBox, QDoubleSpinBox)):
                values[key] = widget.value()
            elif isinstance(widget, QLineEdit) and not widget.isReadOnly():
                values[key] = widget.text()
            elif isinstance(widget, QAbstractButton) and widget.isCheckable():
                values[key] = widget.isChecked()
            elif isinstance(widget, QListWidget) and (
                    'method' in name or 'alg' in name or 'multi_list' in name):
                values[key] = [item.text() for item in widget.selectedItems()]
    return values


def _restore_controls(page, values):
    for prefix, part in _parts(page):
        # Method selection can rebuild the method-specific parameter controls.
        for name, widget in list(_controls(part)):
            key = prefix + name
            if (isinstance(widget, QComboBox) and not name.startswith('_')
                    and key in values and isinstance(values[key], str)):
                index = widget.findText(values[key])
                if index >= 0:
                    widget.setCurrentIndex(index)
        for name, widget in _controls(part):
            key = prefix + name
            if key not in values:
                continue
            value = values[key]
            if isinstance(widget, QComboBox) and isinstance(value, str):
                index = widget.findText(value)
                if index >= 0:
                    widget.setCurrentIndex(index)
            elif isinstance(widget, (QSpinBox, QDoubleSpinBox)) and isinstance(value, (int, float)):
                widget.setValue(value)
            elif isinstance(widget, QLineEdit) and not widget.isReadOnly() and isinstance(value, str):
                widget.setText(value)
            elif isinstance(widget, QAbstractButton) and widget.isCheckable() and isinstance(value, bool):
                widget.setChecked(value)
            elif isinstance(widget, QListWidget) and isinstance(value, list):
                selected = set(value)
                for row in range(widget.count()):
                    item = widget.item(row)
                    item.setSelected(item.text() in selected)


def _file_sources(page):
    for prefix, part in _parts(page):
        for name, widget in vars(part).items():
            if hasattr(widget, 'load_file') and hasattr(widget, 'path_edit'):
                meta = widget.meta or {}
                if meta.get('filepath') and not str(meta['filepath']).startswith('<'):
                    yield prefix + name, str(meta['filepath'])
        for role in SENSITIVITY_ROLES:
            meta = getattr(part, f'{role}_meta', None)
            if meta and meta.get('filepath'):
                yield prefix + role, str(meta['filepath'])


def _restore_group_list(page, name, records):
    groups = []
    for record in records:
        data, meta, fs = page._load_file(record['filepath'])
        if data is None:
            raise OSError(f"无法加载：{record['filepath']}")
        groups.append(dict(record, data=data, meta=meta, fs=fs))
    setattr(page, name, groups)
    widget = getattr(page, GROUP_LISTS[name])
    widget.clear()
    for group in groups:
        state = group.get('experiment_state')
        label = group['label'] + (f"[{state}]" if state else '')
        widget.addItem(QListWidgetItem(f"{label}: {Path(group['filepath']).name}"))


def _group_records(page, pending):
    result = {}
    for name in GROUP_LISTS:
        if not hasattr(page, name):
            continue
        records = list(pending.get(name, []))
        positions = {(row['filepath'], row['label']): i for i, row in enumerate(records)}
        for group in getattr(page, name):
            path = group.get('filepath')
            if not path or str(path).startswith('<'):
                continue
            record = {field: group[field] for field in GROUP_FIELDS if field in group}
            key = (path, group['label'])
            if key in positions:
                records[positions[key]] = record
            else:
                records.append(record)
        result[name] = records
    return result


class AppConfiguration(QObject):
    """Keep an atomic, per-installation snapshot of committed UI changes."""

    def __init__(self, window, path=None):
        super().__init__(window)
        self.window = window
        app_dir = str(Path(__file__).resolve().parent)
        key = hashlib.sha256(app_dir.casefold().encode()).hexdigest()[:16]
        base = QStandardPaths.writableLocation(QStandardPaths.GenericDataLocation)
        self.path = Path(path) if path is not None else Path(base) / 'SignalProcessor' / f'{key}.json'
        self.pending_files = {}
        self._last_saved = None
        self._busy = False
        try:
            self._restore()
        except (OSError, TypeError, ValueError, KeyError) as exc:
            self.window.statusBar().showMessage(f"配置恢复失败：{exc}", 8000)
            self._last_saved = self._snapshot_bytes()

        self.timer = QTimer(self)
        self.timer.timeout.connect(self.save)
        self.timer.start(400)

    def _pages(self):
        return {name: getattr(self.window, name) for name in self.window.CONFIG_PAGES}

    def _snapshot_bytes(self):
        pages = {}
        for name, page in self._pages().items():
            pending = self.pending_files.get(name, {})
            controls = _capture_controls(page)
            # Channel choices may be unavailable until the input files are reopened.
            for key, value in pending.get('controls', {}).items():
                if 'channel' in key or key.endswith('shared_bg_combo'):
                    controls[key] = value
            saved = {
                'controls': controls,
                'files': dict(pending.get('files', {}), **dict(_file_sources(page))),
                'groups': _group_records(page, pending.get('groups', {})),
            }
            if hasattr(page, 'mw_table'):
                saved['windows'] = [
                    [page.mw_table.item(row, col).text() if page.mw_table.item(row, col) else ''
                     for col in range(2)]
                    for row in range(page.mw_table.rowCount())
                ]
            if name == 'tab_report':
                saved['report_dir'] = page.report_dir
                saved['markdown'] = page.md_edit.toPlainText()
                saved['blocks'] = [vars(block) for block in REPORT_MANAGER.blocks]
            pages[name] = saved
        snapshot = {
            'version': 1, 'pages': pages, 'states': STATE_REGISTRY.snapshot(),
            'active_page': self.window.tab_widget.currentIndex(),
        }
        return json.dumps(snapshot, ensure_ascii=False, sort_keys=True).encode('utf-8')

    def save(self):
        if self._busy:
            return
        try:
            payload = self._snapshot_bytes()
            if payload == self._last_saved:
                return
            self.path.parent.mkdir(parents=True, exist_ok=True)
            stream = QSaveFile(str(self.path))
            if not stream.open(QIODevice.WriteOnly):
                raise OSError(stream.errorString())
            if stream.write(payload) != len(payload):
                stream.cancelWriting()
                raise OSError(stream.errorString())
            if not stream.commit():
                raise OSError(stream.errorString())
            self._last_saved = payload
        except (OSError, TypeError, ValueError) as exc:
            self.window.statusBar().showMessage(f"自动保存配置失败：{exc}", 5000)

    def _restore(self):
        if not self.path.is_file():
            return
        snapshot = json.loads(self.path.read_text(encoding='utf-8'))
        if snapshot['version'] != 1:
            raise ValueError("不支持的配置版本")
        STATE_REGISTRY.restore(snapshot['states'])
        self.window.tab_exp_state._refresh_state_views()
        for name, page in self._pages().items():
            saved = snapshot['pages'].get(name, {})
            _restore_controls(page, saved.get('controls', {}))
            if hasattr(page, 'mw_table') and 'windows' in saved:
                page.mw_table.setRowCount(0)
                for start, end in saved['windows']:
                    page._mw_add_row(start, end)
            if saved.get('files') or any(saved.get('groups', {}).values()):
                self.pending_files[name] = saved
            if name == 'tab_report' and 'report_dir' in saved:
                page.set_report_directory(saved['report_dir'])
                REPORT_MANAGER.clear()
                for fields in saved.get('blocks', []):
                    fields = fields.copy()
                    created_at = fields.pop('created_at', None)
                    block = ReportBlock(**fields)
                    if created_at:
                        block.created_at = created_at
                    REPORT_MANAGER.add_block(block)
                page.refresh_block_list()
                page.md_edit.setPlainText(saved.get('markdown', ''))
        self.window.tab_widget.setCurrentIndex(snapshot.get('active_page', 0))
        self._last_saved = self._snapshot_bytes()

    def restore_files(self, name):
        saved = self.pending_files.get(name)
        page = self._pages()[name]
        if not saved:
            task_message(self.window, "恢复数据文件", "本页没有等待恢复的数据文件。")
            return
        files = dict(saved.get('files', {}), **dict(_file_sources(page)))
        groups = _group_records(page, saved.get('groups', {}))
        paths = list(files.values()) + [row['filepath'] for rows in groups.values() for row in rows]
        missing = [path for path in paths if not Path(path).is_file()]
        if missing:
            task_message(self.window, "找不到数据文件", '\n'.join(missing[:8]))
            return

        original_controls = _capture_controls(page)
        for key, value in saved.get('controls', {}).items():
            if 'channel' in key or key.endswith('shared_bg_combo'):
                original_controls[key] = value
        self._busy = True
        try:
            for prefix, part in _parts(page):
                for key, path in files.items():
                    if not key.startswith(prefix) or '.' in key[len(prefix):]:
                        continue
                    field = key[len(prefix):]
                    selector = getattr(part, field, None)
                    if selector is not None and hasattr(selector, 'load_file'):
                        selector.load_file(path, raise_errors=True)
                    elif field in ('exp', 'bg'):
                        getattr(part, f'load_{field}_data')(filepath=path)
                    else:
                        part.load_data(field, filepath=path)
            for field, records in groups.items():
                if records:
                    _restore_group_list(page, field, records)
            if groups:
                if hasattr(page, '_update_bg_combo_widgets'):
                    page._update_bg_combo_widgets()
                page.update_channel_combo()
                page.update_ui_state()
            _restore_controls(page, original_controls)
            del self.pending_files[name]
        except Exception as exc:
            task_message(self.window, "恢复数据文件失败", str(exc))
        finally:
            self._busy = False
        self.save()
        if name not in self.pending_files:
            self.window.statusBar().showMessage("已恢复数据文件和关联，计算结果可重新生成。", 6000)
