# -*- coding: utf-8 -*-
"""
Tab9: 通道敏感性分析
包含两个子Tab：
- 子Tab_A: 基础响应敏感性分析
- 子Tab_B: 方位差异敏感性分析
"""
import sys
import os
import numpy as np
from scipy import signal

from PyQt5.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QTabWidget, QGroupBox,
    QLabel, QPushButton, QComboBox, QFileDialog, QMessageBox,
    QDoubleSpinBox, QTableWidget, QTableWidgetItem, QHeaderView,
    QSplitter, QScrollArea, QAbstractItemView, QListWidget,
    QListWidgetItem, QFormLayout, QLineEdit, QApplication, QProgressDialog
)
from PyQt5.QtCore import Qt

LOG_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'gui_debug.log')

def log(msg):
    with open(LOG_FILE, 'a', encoding='utf-8') as f:
        f.write(f"[ChannelSensitivityTab] {msg}\n")
    print(f"[ChannelSensitivityTab] {msg}", flush=True)

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from file_reader import load_data, get_file_info
from shared_widgets import ComputeWorker, ExperimentStateMapper, TaskProgressDialog, task_message
from signal_processing import (
    get_spectrum, compute_time_similarity_batch, compute_freq_similarity_batch,
    TIME_DOMAIN_METHODS, FREQ_DOMAIN_METHODS, BACKGROUND_SUBTRACTION_METHODS,
    subtract_background
)
from visualization import create_canvas
from matplotlib.backends.backend_qt5agg import NavigationToolbar2QT as NavigationToolbar


def _fmt_time_range(t0, t1):
    """按窗口长度自动选 s/ms/µs 描述，绝对时间用 6 位小数保证 µs 级可读。"""
    dur = t1 - t0
    if dur < 1e-3:
        return f"{t0:.6f}–{t1:.6f} s（宽 {dur*1e6:.3f} µs）"
    if dur < 1:
        return f"{t0:.6f}–{t1:.6f} s（宽 {dur*1e3:.3f} ms）"
    return f"{t0:.6f}–{t1:.6f} s（宽 {dur:.6f} s）"


def _time_axis_values(t0, t1, n):
    """返回 (x, xlabel)：短窗口用相对窗口起点的 µs/ms，长窗口用绝对秒。"""
    dur = t1 - t0
    if dur < 1e-3:
        return np.linspace(0.0, dur * 1e6, n), "相对窗口起点 (µs)"
    if dur < 1:
        return np.linspace(0.0, dur * 1e3, n), "相对窗口起点 (ms)"
    return np.linspace(t0, t1, n), "时间 (s)"


def _show_progress(parent, label, maximum):
    dlg = QProgressDialog(label, "取消", 0, max(1, int(maximum)), parent)
    dlg.setWindowTitle("请稍候")
    dlg.setWindowModality(Qt.WindowModal)
    dlg.setMinimumDuration(0)
    dlg.setAutoClose(False)
    dlg.setValue(0)
    dlg.show()
    QApplication.processEvents()
    return dlg


def _pick_secondary_peak_freq(avg_spectrum, fs):
    """从平均谱里挑用于显示的高频峰：取幅度≥最大值20%的最高频峰。"""
    freqs = np.linspace(0.0, fs / 2.0, len(avg_spectrum))
    valid = freqs >= 1000.0
    if not np.any(valid):
        valid = freqs > 0
    if not np.any(valid):
        return 0.0
    mag = avg_spectrum[valid]
    fr = freqs[valid]
    if mag.size == 0:
        return 0.0
    thresh = 0.2 * float(np.max(mag))
    candidates = np.where(mag >= thresh)[0]
    idx = int(candidates[np.argmax(fr[candidates])]) if candidates.size else int(np.argmax(mag))
    return float(fr[idx])


class _SensitivityCorrelation:
    def _start_correlation(self, first, second, first_freq, second_freq, prefixes):
        if getattr(self, '_correlation_worker', None) is not None:
            return
        if first is None or second is None or not self.channels or first_freq is None or second_freq is None:
            task_message(self, "提示", "请先准备相关性分析所需的数据")
            return

        method = self.corr_method_combo.currentText()
        max_samples = max(len(first), len(second))
        if ((method == '动态时间规整(DTW)' and max_samples > 2000)
                or (method == '频谱DTW' and max_samples // 2 + 1 > 2000)):
            task_message(self, "DTW 输入过长", "精确 DTW 每路最多处理 2,000 点。请缩短切片，或选择其他相关性算法。")
            return

        channels = tuple(self.channels)
        fs = self.fs
        left, right = prefixes
        calculate = (compute_time_similarity_batch if method in TIME_DOMAIN_METHODS
                     else compute_freq_similarity_batch)

        def calculate_channels(progress):
            results = {}
            ranking = []
            for i, channel in enumerate(channels):
                progress(i, len(channels), f"正在计算 {channel} ({i + 1}/{len(channels)})", None)
                a = first[:, i] if first.ndim > 1 else first
                b = second[:, i] if second.ndim > 1 else second
                result = calculate(a, b, [method], fs=fs)[0]
                if not result['ok']:
                    raise RuntimeError(f"{channel} · {method}\n{result['value']}")
                row = {'Kb': result['value']}
                if left == 'exp':
                    peak = np.argmax(first_freq[i])
                    row['Ka'] = first_freq[i][peak] - second_freq[i][peak]
                ranking.append(dict(row, channel=channel, index=i))
                results[channel] = dict(row, **{
                    f'{left}_data': a, f'{right}_data': b,
                    f'{left}_freq': first_freq[i], f'{right}_freq': second_freq[i],
                })
            ranking.sort(key=lambda row: row['Kb'])
            return results, ranking

        worker = ComputeWorker(calculate_channels, self)
        self._correlation_worker = worker
        self.compute_corr_btn.setEnabled(False)
        dialog = TaskProgressDialog(self, "正在计算相关性...", len(channels))
        outcome = {}
        cancelled = False

        def cancel():
            nonlocal cancelled
            cancelled = True
            worker.cancel()

        def finish():
            dialog.blockSignals(True)
            dialog.close()
            dialog.deleteLater()
            self._correlation_worker = None
            worker.deleteLater()
            self.compute_corr_btn.setEnabled(True)
            if cancelled:
                return
            if 'error' in outcome:
                log(f"相关性计算失败: {outcome['error']}")
                task_message(self, "计算错误", outcome['error'])
            elif 'result' in outcome:
                self.correlation_results, self.sensitivity_results = outcome['result']
                self.display_sensitivity_table()
                self._pending_viz = {0, 1, 2, 3}
                self.viz_tabs.setCurrentWidget(self.sensitivity_tab)

        worker.progress.connect(dialog.update_progress)
        worker.finished_ok.connect(lambda result: outcome.update(result=result))
        worker.error.connect(lambda error: outcome.update(error=error))
        worker.finished.connect(finish)
        dialog.rejected.connect(cancel)
        dialog.show()
        worker.start()

    def _render_pending_correlation_plot(self, index):
        pending = getattr(self, '_pending_viz', set())
        if index not in pending:
            return
        pending.remove(index)
        plotters = (self.visualize_time_domain, self.visualize_freq_domain,
                    self.visualize_time_correlation, self.visualize_freq_correlation)
        plotters[index]()


class BasicResponseSensitivityTab(QWidget, _SensitivityCorrelation):
    """子Tab_A: 基础响应敏感性分析"""
    
    def __init__(self, parent=None):
        super().__init__(parent)
        self.exp_data = None
        self.bg_data = None
        self.exp_meta = {}
        self.bg_meta = {}
        self.exp_sliced = None
        self.bg_sliced = None
        self.exp_freq = None
        self.bg_freq = None
        self.correlation_results = {}
        self.sensitivity_results = []
        self.channels = []
        self.fs = 1.0
        self.n_channels = 0
        self.setup_ui()
    
    def setup_ui(self):
        main_layout = QHBoxLayout(self)
        splitter = QSplitter(Qt.Horizontal)
        
        # 左侧面板
        left_panel = QWidget()
        left_layout = QVBoxLayout(left_panel)
        left_layout.setSpacing(8)
        left_layout.setContentsMargins(8, 8, 8, 8)
        
        # 数据导入
        data_group = QGroupBox("数据导入")
        data_layout = QVBoxLayout(data_group)
        
        exp_layout = QHBoxLayout()
        exp_layout.addWidget(QLabel("实验组数据:"))
        self.exp_file_edit = QLineEdit()
        self.exp_file_edit.setReadOnly(True)
        exp_layout.addWidget(self.exp_file_edit, stretch=1)
        self.exp_browse_btn = QPushButton("浏览")
        self.exp_browse_btn.clicked.connect(self.load_exp_data)
        exp_layout.addWidget(self.exp_browse_btn)
        data_layout.addLayout(exp_layout)
        
        bg_layout = QHBoxLayout()
        bg_layout.addWidget(QLabel("背景组数据:"))
        self.bg_file_edit = QLineEdit()
        self.bg_file_edit.setReadOnly(True)
        bg_layout.addWidget(self.bg_file_edit, stretch=1)
        self.bg_browse_btn = QPushButton("浏览")
        self.bg_browse_btn.clicked.connect(self.load_bg_data)
        bg_layout.addWidget(self.bg_browse_btn)
        data_layout.addLayout(bg_layout)
        
        left_layout.addWidget(data_group)
        
        # 实验状态对应关系
        state_group = QGroupBox("实验状态对应关系")
        state_layout = QVBoxLayout(state_group)
        
        self.exp_state_mapper = ExperimentStateMapper("实验组对应的实验状态")
        state_layout.addWidget(self.exp_state_mapper)
        
        self.bg_state_mapper = ExperimentStateMapper("背景组对应的实验状态")
        state_layout.addWidget(self.bg_state_mapper)
        
        left_layout.addWidget(state_group)
        
        # 时间切片
        slice_group = QGroupBox("时间切片（一次切片）")
        slice_layout = QHBoxLayout(slice_group)
        slice_layout.addWidget(QLabel("起始时间:"))
        self.slice_start_spin = QDoubleSpinBox()
        self.slice_start_spin.setRange(0, 1000)
        self.slice_start_spin.setValue(0)
        self.slice_start_spin.setSuffix(" s")
        slice_layout.addWidget(self.slice_start_spin)
        
        slice_layout.addWidget(QLabel("结束时间:"))
        self.slice_end_spin = QDoubleSpinBox()
        self.slice_end_spin.setRange(0, 1000)
        self.slice_end_spin.setValue(1)
        self.slice_end_spin.setSuffix(" s")
        slice_layout.addWidget(self.slice_end_spin)
        
        self.apply_slice_btn = QPushButton("应用切片")
        self.apply_slice_btn.clicked.connect(self.apply_time_slice)
        self.apply_slice_btn.setEnabled(False)
        slice_layout.addWidget(self.apply_slice_btn)
        
        left_layout.addWidget(slice_group)
        
        # 第二时间切片（用于显示）
        second_slice_group = QGroupBox("第二时间切片（用于显示）")
        second_slice_layout = QHBoxLayout(second_slice_group)
        second_slice_layout.addWidget(QLabel("起始时间:"))
        self.second_slice_start_spin = QDoubleSpinBox()
        self.second_slice_start_spin.setRange(0, 100)
        self.second_slice_start_spin.setDecimals(6)
        self.second_slice_start_spin.setValue(0)
        self.second_slice_start_spin.setSuffix(" s")
        self.second_slice_start_spin.setToolTip("相对一次切片起点，单位秒；可填 0.000010 = 10 µs")
        second_slice_layout.addWidget(self.second_slice_start_spin)
        
        second_slice_layout.addWidget(QLabel("结束时间:"))
        self.second_slice_end_spin = QDoubleSpinBox()
        self.second_slice_end_spin.setRange(0, 100)
        self.second_slice_end_spin.setDecimals(6)
        self.second_slice_end_spin.setValue(0.1)
        self.second_slice_end_spin.setSuffix(" s")
        self.second_slice_end_spin.setToolTip("相对一次切片起点，单位秒；可填 0.000100 = 100 µs")
        second_slice_layout.addWidget(self.second_slice_end_spin)
        
        self.apply_second_slice_btn = QPushButton("应用显示切片")
        self.apply_second_slice_btn.clicked.connect(self.apply_second_time_slice)
        self.apply_second_slice_btn.setEnabled(False)
        second_slice_layout.addWidget(self.apply_second_slice_btn)
        
        left_layout.addWidget(second_slice_group)
        
        # 相关性算法选择
        corr_group = QGroupBox("相关性算法")
        corr_layout = QVBoxLayout(corr_group)
        
        self.corr_method_combo = QComboBox()
        all_methods = list(TIME_DOMAIN_METHODS.keys()) + list(FREQ_DOMAIN_METHODS.keys())
        self.corr_method_combo.addItems(all_methods)
        self.corr_method_combo.setCurrentText("皮尔逊相关系数")
        corr_layout.addWidget(self.corr_method_combo)
        
        self.compute_corr_btn = QPushButton("计算相关性")
        self.compute_corr_btn.clicked.connect(self.compute_correlation)
        self.compute_corr_btn.setEnabled(False)
        corr_layout.addWidget(self.compute_corr_btn)
        
        left_layout.addWidget(corr_group)
        
        # 报告操作
        report_layout = QHBoxLayout()
        
        self.browse_report_dir_btn = QPushButton("浏览报告保存位置")
        self.browse_report_dir_btn.setStyleSheet("background-color: #9C27B0; color: white; padding: 6px;")
        self.browse_report_dir_btn.clicked.connect(self.browse_report_dir)
        report_layout.addWidget(self.browse_report_dir_btn)
        
        self.add_report_block_btn = QPushButton("添加报告BLOCK")
        self.add_report_block_btn.setStyleSheet("background-color: #4CAF50; color: white; font-weight: bold; padding: 6px;")
        self.add_report_block_btn.clicked.connect(self.add_report_block)
        self.add_report_block_btn.setEnabled(False)
        report_layout.addWidget(self.add_report_block_btn)
        
        self.gen_report_btn = QPushButton("生成报告")
        self.gen_report_btn.setStyleSheet("background-color: #FF9800; color: white; font-weight: bold; padding: 6px;")
        self.gen_report_btn.clicked.connect(self.generate_report)
        self.gen_report_btn.setEnabled(False)
        report_layout.addWidget(self.gen_report_btn)
        
        left_layout.addLayout(report_layout)
        
        left_layout.addStretch()
        splitter.addWidget(left_panel)
        
        # 右侧面板：可视化子Tab
        right_panel = QWidget()
        right_layout = QVBoxLayout(right_panel)
        
        self.viz_tabs = QTabWidget()
        
        # 时域可视化
        self.time_viz_tab = QWidget()
        self.time_viz_layout = QVBoxLayout(self.time_viz_tab)
        self.time_canvas = create_canvas(self)
        self.time_toolbar = NavigationToolbar(self.time_canvas, self)
        self.time_viz_layout.addWidget(self.time_toolbar)
        self.time_viz_layout.addWidget(self.time_canvas, stretch=1)
        self.viz_tabs.addTab(self.time_viz_tab, "时域可视化")
        
        # 频域可视化
        self.freq_viz_tab = QWidget()
        self.freq_viz_layout = QVBoxLayout(self.freq_viz_tab)
        self.freq_canvas = create_canvas(self)
        self.freq_toolbar = NavigationToolbar(self.freq_canvas, self)
        self.freq_viz_layout.addWidget(self.freq_toolbar)
        self.freq_viz_layout.addWidget(self.freq_canvas, stretch=1)
        self.viz_tabs.addTab(self.freq_viz_tab, "频域可视化")
        
        # 时域相关性可视化
        self.time_corr_tab = QWidget()
        self.time_corr_layout = QVBoxLayout(self.time_corr_tab)
        self.time_corr_canvas = create_canvas(self)
        self.time_corr_toolbar = NavigationToolbar(self.time_corr_canvas, self)
        self.time_corr_layout.addWidget(self.time_corr_toolbar)
        self.time_corr_layout.addWidget(self.time_corr_canvas, stretch=1)
        self.viz_tabs.addTab(self.time_corr_tab, "时域相关性")
        
        # 频域相关性可视化
        self.freq_corr_tab = QWidget()
        self.freq_corr_layout = QVBoxLayout(self.freq_corr_tab)
        self.freq_corr_canvas = create_canvas(self)
        self.freq_corr_toolbar = NavigationToolbar(self.freq_corr_canvas, self)
        self.freq_corr_layout.addWidget(self.freq_corr_toolbar)
        self.freq_corr_layout.addWidget(self.freq_corr_canvas, stretch=1)
        self.viz_tabs.addTab(self.freq_corr_tab, "频域相关性")
        
        # 敏感性排序表
        self.sensitivity_tab = QWidget()
        self.sensitivity_layout = QVBoxLayout(self.sensitivity_tab)
        self.sensitivity_table = QTableWidget()
        self.sensitivity_table.setColumnCount(4)
        self.sensitivity_table.setHorizontalHeaderLabels(['通道', 'Ka (频域峰值差)', 'Kb (相关性系数)', '敏感性排名'])
        self.sensitivity_table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.sensitivity_layout.addWidget(self.sensitivity_table)
        self.viz_tabs.addTab(self.sensitivity_tab, "敏感性排序")
        self.viz_tabs.currentChanged.connect(self._render_pending_correlation_plot)
        
        right_layout.addWidget(self.viz_tabs, stretch=1)
        splitter.addWidget(right_panel)
        splitter.setSizes([300, 900])
        
        main_layout.addWidget(splitter)
    
    def _get_num_channels(self, data):
        data = np.asarray(data)
        if len(data.shape) == 1:
            return 1
        return data.shape[1]
    
    def load_exp_data(self, *, filepath=None):
        path = filepath
        if path is None:
            path, _ = QFileDialog.getOpenFileName(self, "选择实验组数据文件", "",
                                                  "TDMS Files (*.tdms);;All Files (*)")
        if path:
            try:
                data, fs, meta = load_data(path)
                self.exp_data = data
                self.exp_meta = meta
                self.exp_meta['filepath'] = path
                self.exp_meta['fs'] = fs
                self.fs = fs
                self.n_channels = self._get_num_channels(data)
                self.channels = [f"CH{i+1}" for i in range(self.n_channels)]
                self.exp_file_edit.setText(os.path.basename(path))
                self.exp_state_mapper.set_data(data)
                log(f"[Basic] 加载实验组数据: {len(data)} samples, {self.n_channels} channels, fs={self.fs}")
                self.check_data_ready()
            except Exception as e:
                if filepath is not None:
                    raise
                QMessageBox.warning(self, "错误", f"加载实验组数据失败: {e}")
    
    def load_bg_data(self, *, filepath=None):
        path = filepath
        if path is None:
            path, _ = QFileDialog.getOpenFileName(self, "选择背景组数据文件", "",
                                                  "TDMS Files (*.tdms);;All Files (*)")
        if path:
            try:
                data, fs, meta = load_data(path)
                self.bg_data = data
                self.bg_meta = meta
                self.bg_meta['filepath'] = path
                self.bg_meta['fs'] = fs
                if self.fs == 1.0:
                    self.fs = fs
                if self.n_channels == 0:
                    self.n_channels = self._get_num_channels(data)
                    self.channels = [f"CH{i+1}" for i in range(self.n_channels)]
                self.bg_file_edit.setText(os.path.basename(path))
                self.bg_state_mapper.set_data(data)
                log(f"[Basic] 加载背景组数据: {len(data)} samples, {self.n_channels} channels, fs={self.fs}")
                self.check_data_ready()
            except Exception as e:
                if filepath is not None:
                    raise
                QMessageBox.warning(self, "错误", f"加载背景组数据失败: {e}")
    
    def refresh_experiment_states(self):
        """从全局注册表刷新实验状态下拉菜单"""
        from experiment_state import STATE_REGISTRY
        names = STATE_REGISTRY.get_state_names()
        self.exp_state_mapper.refresh_states(names)
        self.bg_state_mapper.refresh_states(names)
    
    def check_data_ready(self):
        if self.exp_data is not None and self.bg_data is not None:
            n_exp_ch = self._get_num_channels(self.exp_data)
            n_bg_ch = self._get_num_channels(self.bg_data)
            fs_exp = self.exp_meta.get('fs', 1.0)
            fs_bg = self.bg_meta.get('fs', 1.0)
            
            if n_exp_ch != n_bg_ch:
                QMessageBox.warning(self, "错误", 
                    f"通道数不匹配！\n实验组: {n_exp_ch} 通道\n背景组: {n_bg_ch} 通道")
                self.apply_slice_btn.setEnabled(False)
                return
            
            if abs(fs_exp - fs_bg) / fs_exp > 1e-6:
                QMessageBox.warning(self, "错误", 
                    f"采样率不匹配！\n实验组: {fs_exp} Hz\n背景组: {fs_bg} Hz")
                self.apply_slice_btn.setEnabled(False)
                return
            
            self.apply_slice_btn.setEnabled(True)
    
    def apply_time_slice(self):
        start_time = self.slice_start_spin.value()
        end_time = self.slice_end_spin.value()
        
        if start_time >= end_time:
            QMessageBox.warning(self, "提示", "结束时间必须大于起始时间")
            return
        
        fs = self.fs
        start_idx = int(start_time * fs)
        end_idx = int(end_time * fs)
        
        self.exp_sliced = self.exp_data[start_idx:end_idx]
        self.bg_sliced = self.bg_data[start_idx:end_idx]
        
        log(f"[Basic] 时间切片: {start_time}s - {end_time}s, {len(self.exp_sliced)} samples")
        
        self.compute_freq_domain()
        self.compute_corr_btn.setEnabled(True)
        self.gen_report_btn.setEnabled(True)
        
        task_message(self, "完成", "时间切片已应用")
        self.apply_second_slice_btn.setEnabled(True)
    
    def apply_second_time_slice(self):
        rel_start_time = self.second_slice_start_spin.value()
        rel_end_time = self.second_slice_end_spin.value()
        
        if rel_start_time >= rel_end_time:
            QMessageBox.warning(self, "提示", "第二时间切片结束时间必须大于起始时间")
            return
        
        min_dur = 2.0 / self.fs
        if (rel_end_time - rel_start_time) < min_dur:
            QMessageBox.warning(
                self, "提示",
                f"当前采样率 {self.fs:.0f} Hz，最小可显示窗口约 {min_dur*1e6:.2f} µs（2 个采样点）。\n"
                f"当前设置 {((rel_end_time-rel_start_time)*1e6):.3f} µs 太短，请增大窗口。")
            return
        
        slice_start = self.slice_start_spin.value()
        slice_end = self.slice_end_spin.value()
        slice_duration = slice_end - slice_start
        
        if rel_start_time < 0 or rel_end_time > slice_duration:
            QMessageBox.warning(self, "提示", 
                f"第二时间切片必须在第一时间切片范围内！\n第一时间切片时长: {slice_duration:.2f}s\n"
                f"第二时间切片输入范围: 0 - {slice_duration:.2f}s")
            return
        
        self.display_slice_start = slice_start + rel_start_time
        self.display_slice_end = slice_start + rel_end_time
        
        log(f"[Basic] 第二时间切片: 相对[{rel_start_time:.3f}s - {rel_end_time:.3f}s], "
            f"绝对[{self.display_slice_start:.3f}s - {self.display_slice_end:.3f}s]")
        self.visualize_all()
    
    def compute_freq_domain(self):
        n_ch = self.n_channels
        self.exp_freq = []
        self.bg_freq = []
        
        for ch in range(n_ch):
            if n_ch > 1:
                exp_ch_data = self.exp_sliced[:, ch].flatten()
                bg_ch_data = self.bg_sliced[:, ch].flatten()
            else:
                exp_ch_data = self.exp_sliced.flatten()
                bg_ch_data = self.bg_sliced.flatten()
            
            self.exp_freq.append(get_spectrum(exp_ch_data, self.fs))
            self.bg_freq.append(get_spectrum(bg_ch_data, self.fs))
    
    def compute_correlation(self):
        self._start_correlation(
            self.exp_sliced, self.bg_sliced, self.exp_freq, self.bg_freq, ('exp', 'bg')
        )

    def display_sensitivity_table(self):
        self.sensitivity_table.setRowCount(len(self.sensitivity_results))
        
        for row, item in enumerate(self.sensitivity_results):
            self.sensitivity_table.setItem(row, 0, QTableWidgetItem(item['channel']))
            self.sensitivity_table.setItem(row, 1, QTableWidgetItem(f"{item['Ka']:.6f}"))
            self.sensitivity_table.setItem(row, 2, QTableWidgetItem(f"{item['Kb']:.6f}"))
            self.sensitivity_table.setItem(row, 3, QTableWidgetItem(str(row + 1)))
    
    def find_secondary_slice(self):
        """自动选二次切片：优先取 1 kHz 以上的显著高频峰，窗口取 5 个周期。

        旧逻辑取全谱最大峰，经常落在 100 Hz 一类的低频包络上，
        窗口会变成几十毫秒甚至整个切片；这里改为找高频峰，并限制窗口上限。
        返回的是相对一次切片的样本下标。
        """
        spectra = list(getattr(self, 'exp_freq', [])) + list(getattr(self, 'bg_freq', []))
        sliced = getattr(self, 'exp_sliced', None)
        n_samples = len(sliced) if sliced is not None else 0
        if not spectra or n_samples == 0:
            return 0, min(n_samples, 4)
        
        avg_spectrum = np.mean(spectra, axis=0)
        peak_freq = _pick_secondary_peak_freq(avg_spectrum, self.fs)
        window_duration = (5.0 / peak_freq) if peak_freq > 0 else 1e-3
        
        min_samples = 4
        max_samples = max(min_samples, min(n_samples // 2, int(0.05 * self.fs)))
        win_samples = int(round(window_duration * self.fs))
        win_samples = max(min_samples, min(win_samples, max_samples))
        start_sample = max(0, (n_samples - win_samples) // 2)
        return start_sample, start_sample + win_samples
    
    def visualize_all(self):
        self._pending_viz = set()
        self.visualize_time_domain()
        self.visualize_freq_domain()
        self.visualize_time_correlation()
        self.visualize_freq_correlation()
    
    def visualize_time_domain(self):
        slice_start = self.slice_start_spin.value()
        if getattr(self, 'display_slice_start', None) is not None:
            start_time = self.display_slice_start
            end_time = self.display_slice_end
            offset_start = int(round((start_time - slice_start) * self.fs))
            offset_end = int(round((end_time - slice_start) * self.fs))
        else:
            offset_start, offset_end = self.find_secondary_slice()
            start_time = slice_start + offset_start / self.fs
            end_time = slice_start + offset_end / self.fs
        
        n_avail = len(self.bg_sliced) if self.bg_sliced is not None else 0
        offset_start = max(0, min(offset_start, n_avail))
        offset_end = max(offset_start, min(offset_end, n_avail))
        if offset_end <= offset_start:
            log("[Basic] 第二时间切片为空，跳过时域可视化")
            return
        
        fig = self.time_canvas.figure
        fig.clear()
        
        n_rows = self.n_channels
        n_cols = 2
        
        fig_height = n_rows * 2.8
        fig_width = 16.0
        if fig_height > 40:
            fig_height = 40
        fig.set_size_inches(fig_width, fig_height)
        
        gs = fig.add_gridspec(n_rows, n_cols, hspace=0.6, wspace=0.5)
        
        for i in range(n_rows):
            for j in range(n_cols):
                ax = fig.add_subplot(gs[i, j])
                if j == 0:
                    if self.n_channels > 1:
                        data = self.bg_sliced[offset_start:offset_end, i].flatten()
                    else:
                        data = self.bg_sliced[offset_start:offset_end].flatten()
                    t, xlabel_txt = _time_axis_values(start_time, end_time, len(data))
                    ax.plot(t, data, linewidth=1.0, color='#FF9800')
                else:
                    if self.n_channels > 1:
                        data = self.exp_sliced[offset_start:offset_end, i].flatten()
                    else:
                        data = self.exp_sliced[offset_start:offset_end].flatten()
                    t, xlabel_txt = _time_axis_values(start_time, end_time, len(data))
                    ax.plot(t, data, linewidth=1.0, color='#2196F3')
                
                ax.tick_params(axis='both', labelsize=6, pad=3)
                ax.grid(True, alpha=0.2, linestyle='--')
                ax.set_facecolor('#f8f9fa')
                ax.text(0.98, 0.98, self.channels[i], transform=ax.transAxes,
                        ha='right', va='top', fontsize=7, fontweight='bold',
                        bbox=dict(boxstyle='round,pad=0.2', facecolor='white', 
                                  edgecolor='#ccc', alpha=0.9))
                
                if j == 0:
                    ax.set_ylabel("信号值", fontsize=7, labelpad=4)
                else:
                    ax.set_yticklabels([])
                
                if i == n_rows - 1:
                    ax.set_xlabel(xlabel_txt, fontsize=7, labelpad=4)
                else:
                    ax.set_xticklabels([])
        
        gs_top = fig.add_gridspec(1, n_cols, top=0.98, bottom=0.95)
        ax_bg_title = fig.add_subplot(gs_top[0, 0])
        ax_bg_title.text(0.5, 0.5, '背景组', ha='center', va='center', fontsize=12, fontweight='bold', color='#E65100')
        ax_bg_title.set_axis_off()
        
        ax_exp_title = fig.add_subplot(gs_top[0, 1])
        ax_exp_title.text(0.5, 0.5, '实验组', ha='center', va='center', fontsize=12, fontweight='bold', color='#1565C0')
        ax_exp_title.set_axis_off()
        
        fig.suptitle(f"时域对比（第二时间切片: {_fmt_time_range(start_time, end_time)}）", fontsize=12, fontweight='bold', y=1.02)
        fig.subplots_adjust(top=0.94, bottom=0.06, left=0.06, right=0.98, hspace=0.6, wspace=0.5)
        self.time_canvas.draw()
    
    def visualize_freq_domain(self):
        fig = self.freq_canvas.figure
        fig.clear()
        
        n_rows = self.n_channels
        n_cols = 2
        
        fig_height = n_rows * 2.8
        fig_width = 16.0
        if fig_height > 40:
            fig_height = 40
        fig.set_size_inches(fig_width, fig_height)
        
        gs = fig.add_gridspec(n_rows, n_cols, hspace=0.6, wspace=0.5)
        
        for i in range(n_rows):
            for j in range(n_cols):
                ax = fig.add_subplot(gs[i, j])
                if j == 0:
                    data = self.bg_freq[i]
                    f = np.linspace(0, self.fs/2, len(data))
                    ax.semilogy(f, data, linewidth=1.0, color='#FF9800')
                else:
                    data = self.exp_freq[i]
                    f = np.linspace(0, self.fs/2, len(data))
                    ax.semilogy(f, data, linewidth=1.0, color='#2196F3')
                
                ax.tick_params(axis='both', labelsize=6, pad=3)
                ax.grid(True, alpha=0.2, linestyle='--')
                ax.set_xlim(0, self.fs/2)
                ax.set_facecolor('#f8f9fa')
                ax.text(0.98, 0.98, self.channels[i], transform=ax.transAxes,
                        ha='right', va='top', fontsize=7, fontweight='bold',
                        bbox=dict(boxstyle='round,pad=0.2', facecolor='white', 
                                  edgecolor='#ccc', alpha=0.9))
                
                if j == 0:
                    ax.set_ylabel("功率谱密度", fontsize=7, labelpad=4)
                else:
                    ax.set_yticklabels([])
                
                if i == n_rows - 1:
                    ax.set_xlabel("频率(Hz)", fontsize=7, labelpad=4)
                else:
                    ax.set_xticklabels([])
        
        gs_top = fig.add_gridspec(1, n_cols, top=0.98, bottom=0.95)
        ax_bg_title = fig.add_subplot(gs_top[0, 0])
        ax_bg_title.text(0.5, 0.5, '背景组', ha='center', va='center', fontsize=12, fontweight='bold', color='#E65100')
        ax_bg_title.set_axis_off()
        
        ax_exp_title = fig.add_subplot(gs_top[0, 1])
        ax_exp_title.text(0.5, 0.5, '实验组', ha='center', va='center', fontsize=12, fontweight='bold', color='#1565C0')
        ax_exp_title.set_axis_off()
        
        fig.suptitle("频域对比", fontsize=14, fontweight='bold', y=1.02)
        fig.subplots_adjust(top=0.94, bottom=0.06, left=0.06, right=0.98, hspace=0.6, wspace=0.5)
        self.freq_canvas.draw()
    
    def visualize_time_correlation(self):
        fig = self.time_corr_canvas.figure
        fig.clear()
        
        if not self.sensitivity_results:
            ax = fig.add_subplot(111)
            ax.text(0.5, 0.5, '请先计算相关性', ha='center', va='center')
            ax.set_axis_off()
            fig.suptitle("时域相关性", fontsize=14)
            self.time_corr_canvas.draw()
            return
        
        sorted_channels = [r['channel'] for r in self.sensitivity_results]
        n_channels = len(sorted_channels)
        n_cols = 2
        n_rows = (n_channels + n_cols - 1) // n_cols
        
        if n_channels == 0:
            ax = fig.add_subplot(111)
            ax.text(0.5, 0.5, '请先计算相关性', ha='center', va='center')
            ax.set_axis_off()
            fig.suptitle("时域相关性", fontsize=14)
            self.time_corr_canvas.draw()
            return
        
        fig_height = n_rows * 2.8
        fig_width = 16.0
        if fig_height > 40:
            fig_height = 40
        fig.set_size_inches(fig_width, fig_height)
        
        gs = fig.add_gridspec(n_rows, n_cols, hspace=0.6, wspace=0.5)
        
        idx = 0
        for i in range(n_rows):
            for j in range(n_cols):
                if idx >= n_channels:
                    break
                ch = sorted_channels[idx]
                ax = fig.add_subplot(gs[i, j])
                
                result = self.correlation_results.get(ch, {})
                exp_data = result.get('exp_data', [])
                bg_data = result.get('bg_data', [])
                
                if len(exp_data) > 0 and len(bg_data) > 0:
                    ax.scatter(exp_data[:500], bg_data[:500], s=3, alpha=0.4, color='#2196F3')
                
                kb = result.get('Kb', 0)
                ka = result.get('Ka', 0)
                ax.tick_params(axis='both', labelsize=6, pad=3)
                ax.grid(True, alpha=0.2, linestyle='--')
                ax.set_facecolor('#f8f9fa')
                ax.text(0.98, 0.98, f"{ch}", transform=ax.transAxes,
                        ha='right', va='top', fontsize=7, fontweight='bold',
                        bbox=dict(boxstyle='round,pad=0.2', facecolor='white', 
                                  edgecolor='#ccc', alpha=0.9))
                ax.text(0.02, 0.02, f"Kb={kb:.4f}\nKa={ka:.4f}", 
                        transform=ax.transAxes, 
                        ha='left', va='bottom', fontsize=6,
                        bbox=dict(boxstyle='round', facecolor='white', alpha=0.9))
                
                if j == 0:
                    ax.set_ylabel('背景组', fontsize=7, labelpad=4)
                else:
                    ax.set_yticklabels([])
                
                if i == n_rows - 1:
                    ax.set_xlabel('实验组', fontsize=7, labelpad=4)
                else:
                    ax.set_xticklabels([])
                
                idx += 1
        
        fig.suptitle(f"时域相关性（按Kb升序排列，相关性越小敏感性越高）", fontsize=14, fontweight='bold', y=1.02)
        fig.subplots_adjust(top=0.94, bottom=0.06, left=0.06, right=0.98, hspace=0.6, wspace=0.5)
        self.time_corr_canvas.draw()
    
    def visualize_freq_correlation(self):
        fig = self.freq_corr_canvas.figure
        fig.clear()
        
        if not self.sensitivity_results:
            ax = fig.add_subplot(111)
            ax.text(0.5, 0.5, '请先计算相关性', ha='center', va='center')
            ax.set_axis_off()
            fig.suptitle("频域相关性", fontsize=14)
            self.freq_corr_canvas.draw()
            return
        
        sorted_channels = [r['channel'] for r in self.sensitivity_results]
        n_channels = len(sorted_channels)
        n_cols = 2
        n_rows = (n_channels + n_cols - 1) // n_cols
        
        if n_channels == 0:
            ax = fig.add_subplot(111)
            ax.text(0.5, 0.5, '请先计算相关性', ha='center', va='center')
            ax.set_axis_off()
            fig.suptitle("频域相关性", fontsize=14)
            self.freq_corr_canvas.draw()
            return
        
        fig_height = n_rows * 2.8
        fig_width = 16.0
        if fig_height > 40:
            fig_height = 40
        fig.set_size_inches(fig_width, fig_height)
        
        gs = fig.add_gridspec(n_rows, n_cols, hspace=0.6, wspace=0.5)
        
        idx = 0
        for i in range(n_rows):
            for j in range(n_cols):
                if idx >= n_channels:
                    break
                ch = sorted_channels[idx]
                ax = fig.add_subplot(gs[i, j])
                
                result = self.correlation_results.get(ch, {})
                exp_freq = result.get('exp_freq', [])
                bg_freq = result.get('bg_freq', [])
                
                if len(exp_freq) > 0 and len(bg_freq) > 0:
                    ax.scatter(exp_freq, bg_freq, s=3, alpha=0.4, color='#2196F3')
                
                kb = result.get('Kb', 0)
                ka = result.get('Ka', 0)
                ax.tick_params(axis='both', labelsize=6, pad=3)
                ax.grid(True, alpha=0.2, linestyle='--')
                ax.set_facecolor('#f8f9fa')
                ax.text(0.98, 0.98, f"{ch}", transform=ax.transAxes,
                        ha='right', va='top', fontsize=7, fontweight='bold',
                        bbox=dict(boxstyle='round,pad=0.2', facecolor='white', 
                                  edgecolor='#ccc', alpha=0.9))
                ax.text(0.02, 0.02, f"Kb={kb:.4f}\nKa={ka:.4f}", 
                        transform=ax.transAxes, 
                        ha='left', va='bottom', fontsize=6,
                        bbox=dict(boxstyle='round', facecolor='white', alpha=0.9))
                
                if j == 0:
                    ax.set_ylabel('背景组频谱', fontsize=7, labelpad=4)
                else:
                    ax.set_yticklabels([])
                
                if i == n_rows - 1:
                    ax.set_xlabel('实验组频谱', fontsize=7, labelpad=4)
                else:
                    ax.set_xticklabels([])
                
                idx += 1
        
        fig.suptitle(f"频域相关性（按Kb升序排列，相关性越小敏感性越高）", fontsize=14, fontweight='bold', y=1.02)
        fig.subplots_adjust(top=0.94, bottom=0.06, left=0.06, right=0.98, hspace=0.6, wspace=0.5)
        self.freq_corr_canvas.draw()
    
    def browse_report_dir(self):
        from PyQt5.QtWidgets import QFileDialog
        from experiment_state import REPORT_MANAGER
        
        dir_path = QFileDialog.getExistingDirectory(self, "选择报告保存目录")
        if dir_path:
            REPORT_MANAGER.set_report_dir(dir_path)
            log(f"[Basic/Azimuth] 报告目录已设置: {dir_path}")
    
    def refresh_experiment_states(self):
        from experiment_state import STATE_REGISTRY
        names = STATE_REGISTRY.get_state_names()
        if hasattr(self, 'exp_state_mapper'):
            self.exp_state_mapper.refresh_states(names)
            self.bg_state_mapper.refresh_states(names)
        elif hasattr(self, 'exp1_state_mapper'):
            self.exp1_state_mapper.refresh_states(names)
            self.bg1_state_mapper.refresh_states(names)
            self.exp2_state_mapper.refresh_states(names)
            self.bg2_state_mapper.refresh_states(names)
    
    def push_experiment_state(self, state_name):
        if hasattr(self, 'exp_state_mapper'):
            self.exp_state_mapper.set_state(state_name)
        elif hasattr(self, 'exp1_state_mapper'):
            self.exp1_state_mapper.set_state(state_name)
        log(f"[Basic/Azimuth] 接收推送的实验状态: {state_name}")
    
    def check_experiment_state_associated(self):
        if hasattr(self, 'exp_state_mapper'):
            exp_state = self.exp_state_mapper.get_selected_state()
            bg_state = self.bg_state_mapper.get_selected_state()
            if not exp_state or not bg_state:
                QMessageBox.warning(self, "提示", 
                    "请为实验组和背景组关联实验状态！\n\n" +
                    f"实验组状态: {'已关联' if exp_state else '未关联'}\n" +
                    f"背景组状态: {'已关联' if bg_state else '未关联'}\n\n" +
                    "请在实验状态定义Tab中定义实验状态，并通过推送或下拉菜单关联。")
                return False
        elif hasattr(self, 'exp1_state_mapper'):
            exp1_state = self.exp1_state_mapper.get_selected_state()
            bg1_state = self.bg1_state_mapper.get_selected_state()
            exp2_state = self.exp2_state_mapper.get_selected_state()
            bg2_state = self.bg2_state_mapper.get_selected_state()
            if not exp1_state or not bg1_state or not exp2_state or not bg2_state:
                QMessageBox.warning(self, "提示", 
                    "请为所有实验组和背景组关联实验状态！\n\n" +
                    f"实验组1状态: {'已关联' if exp1_state else '未关联'}\n" +
                    f"背景组1状态: {'已关联' if bg1_state else '未关联'}\n" +
                    f"实验组2状态: {'已关联' if exp2_state else '未关联'}\n" +
                    f"背景组2状态: {'已关联' if bg2_state else '未关联'}\n\n" +
                    "请在实验状态定义Tab中定义实验状态，并通过推送或下拉菜单关联。")
                return False
        return True
    
    def add_report_block(self):
        if not self.sensitivity_results:
            QMessageBox.warning(self, "提示", "请先计算相关性")
            return
        
        if not self.check_experiment_state_associated():
            return
        
        try:
            from experiment_state import ReportBlock, REPORT_MANAGER
            from report_manager import save_figure_to_file
            
            report_dir = REPORT_MANAGER.get_report_dir()
            if not report_dir:
                QMessageBox.warning(self, "提示", "请先设置报告目录")
                return
            
            os.makedirs(report_dir, exist_ok=True)
            
            md_content = f"## 敏感性分析报告\n\n"
            md_content += "### 1. 实验状态定义\n\n"
            
            from experiment_state import STATE_REGISTRY
            state_names = []
            exp_state_name = self.exp_state_mapper.get_state_name()
            bg_state_name = self.bg_state_mapper.get_state_name()
            if exp_state_name:
                state_names.append(exp_state_name)
            if bg_state_name and bg_state_name != exp_state_name:
                state_names.append(bg_state_name)
            
            md_content += STATE_REGISTRY.to_markdown_table(names=state_names)
            md_content += "\n"
            
            md_content += f"| 参数 | 值 |\n"
            md_content += f"|------|----|\n"
            md_content += f"| 采样率 | {self.fs:.0f} Hz |\n"
            md_content += f"| 通道数 | {self.n_channels} |\n"
            md_content += f"| 时间切片 | {self.slice_start_spin.value():.2f}s - {self.slice_end_spin.value():.2f}s |\n"
            md_content += f"| 相关性算法 | {self.corr_method_combo.currentText()} |\n\n"
            
            md_content += "### 2. 通道敏感性分析（左背景右实验）\n\n"
            md_content += "> **左列**: 背景数据 | **右列**: 实验数据\n\n"
            
            from plot_utils import calc_figsize
            import matplotlib.pyplot as plt
            
            all_images = []
            
            slice_start = self.slice_start_spin.value()
            if getattr(self, 'display_slice_start', None) is not None:
                start_time = self.display_slice_start
                end_time = self.display_slice_end
                offset_start = int(round((start_time - slice_start) * self.fs))
                offset_end = int(round((end_time - slice_start) * self.fs))
            else:
                offset_start, offset_end = self.find_secondary_slice()
                start_time = slice_start + offset_start / self.fs
                end_time = slice_start + offset_end / self.fs
            
            n_avail = len(self.bg_sliced) if getattr(self, 'bg_sliced', None) is not None else 0
            offset_start = max(0, min(offset_start, n_avail))
            offset_end = max(offset_start, min(offset_end, n_avail))
            if offset_end <= offset_start:
                QMessageBox.warning(self, "提示", "第二时间切片为空，无法生成报告图")
                return
            
            for i, channel_name in enumerate(self.channels):
                n_subplots = 3
                n_cols = 2
                figsize = calc_figsize(n_subplots * 2, n_cols=n_cols)
                fig, axes = plt.subplots(n_subplots, n_cols, figsize=figsize)
                
                if self.n_channels > 1:
                    bg_data = self.bg_sliced[offset_start:offset_end, i].flatten()
                    exp_data = self.exp_sliced[offset_start:offset_end, i].flatten()
                else:
                    bg_data = self.bg_sliced[offset_start:offset_end].flatten()
                    exp_data = self.exp_sliced[offset_start:offset_end].flatten()
                t, t_label = _time_axis_values(start_time, end_time, len(bg_data))
                axes[0, 0].plot(t, bg_data, linewidth=1.0, color='orange')
                axes[0, 0].set_xlabel(t_label, fontsize=8)
                axes[0, 1].plot(t, exp_data, linewidth=1.0)
                axes[0, 1].set_xlabel(t_label, fontsize=8)
                axes[0, 0].set_title(f"背景组", fontsize=10)
                axes[0, 0].tick_params(axis='both', labelsize=8)
                
                axes[0, 1].set_title(f"实验组", fontsize=10)
                axes[0, 1].tick_params(axis='both', labelsize=8)
                
                from scipy import signal
                f_bg, Pxx_bg = signal.welch(bg_data, fs=self.fs, nperseg=min(len(bg_data), 1024))
                f_exp, Pxx_exp = signal.welch(exp_data, fs=self.fs, nperseg=min(len(exp_data), 1024))
                
                axes[1, 0].semilogy(f_bg, Pxx_bg, linewidth=1.0, color='orange')
                axes[1, 0].set_title(f"背景组频谱", fontsize=10)
                axes[1, 0].set_xlim(0, self.fs/2)
                axes[1, 0].tick_params(axis='both', labelsize=8)
                
                axes[1, 1].semilogy(f_exp, Pxx_exp, linewidth=1.0)
                axes[1, 1].set_title(f"实验组频谱", fontsize=10)
                axes[1, 1].set_xlim(0, self.fs/2)
                axes[1, 1].tick_params(axis='both', labelsize=8)
                
                corr_value = self.sensitivity_results[i].get('Kb', 0)
                axes[2, 0].text(0.5, 0.5, f"相关性系数\nKb = {corr_value:.6f}", 
                               ha='center', va='center', fontsize=10)
                axes[2, 0].set_axis_off()
                
                axes[2, 1].text(0.5, 0.5, f"敏感性排名\n第{i+1}名", 
                               ha='center', va='center', fontsize=10)
                axes[2, 1].set_axis_off()
                
                fig.suptitle(f"通道 {channel_name} - 敏感性分析", fontsize=12)
                fig.tight_layout(rect=[0.02, 0.02, 1, 0.96])
                
                path = os.path.join(report_dir, f"sensitivity_{channel_name}.png")
                fig.savefig(path, dpi=150, bbox_inches='tight')
                plt.close(fig)
                all_images.append(path)
                
                md_content += f"#### 通道 {channel_name}\n\n"
                md_content += f"![通道 {channel_name}](sensitivity_{channel_name}.png)\n\n"
            
            md_content += "### 3. 敏感性排序\n\n"
            md_content += f"> **敏感性判断**: 相关性越小(Kb越小)，敏感性越高。\n\n"
            
            if hasattr(self.sensitivity_results[0], 'Ka'):
                md_content += f"| 排名 | 通道 | Ka (频域峰值差) | Kb (相关性系数) |\n"
                md_content += f"|------|------|----------------|----------------|\n"
                for rank, item in enumerate(self.sensitivity_results, 1):
                    md_content += f"| {rank} | {item['channel']} | {item['Ka']:.6f} | {item['Kb']:.6f} |\n"
            else:
                md_content += f"| 排名 | 通道 | Kb (相关性系数) |\n"
                md_content += f"|------|------|----------------|\n"
                for rank, item in enumerate(self.sensitivity_results, 1):
                    md_content += f"| {rank} | {item['channel']} | {item['Kb']:.6f} |\n"
            md_content += "\n"
            
            block = ReportBlock(
                source_tab='通道敏感性分析',
                title=f"敏感性分析 - {self.exp_state_mapper.get_state_name()}",
                content_md=md_content,
                images=all_images
            )
            
            REPORT_MANAGER.add_block(block)
            QMessageBox.information(self, "成功", 
                f"已添加报告BLOCK到Markdown报告Tab\n标题: {block.title}")
            
        except Exception as e:
            log(f"[Basic/Azimuth] 添加报告BLOCK失败: {e}")
            import traceback
            log(f"[Basic/Azimuth] 堆栈跟踪:\n{traceback.format_exc()}")
            QMessageBox.critical(self, "错误", f"添加报告BLOCK失败:\n{str(e)}")
    
    def generate_report(self):
        try:
            from experiment_state import REPORT_MANAGER
            
            report_dir = REPORT_MANAGER.get_report_dir()
            if not report_dir:
                QMessageBox.warning(self, "提示", "请先在报告Tab设置报告目录")
                return
            
            os.makedirs(report_dir, exist_ok=True)
            
            md_content = f"## 基础响应敏感性分析报告\n\n"
            
            md_content += "### 1. 实验状态定义\n\n"
            
            from experiment_state import STATE_REGISTRY
            state_names = []
            exp_state_name = self.exp_state_mapper.get_state_name()
            bg_state_name = self.bg_state_mapper.get_state_name()
            if exp_state_name:
                state_names.append(exp_state_name)
            if bg_state_name and bg_state_name != exp_state_name:
                state_names.append(bg_state_name)
            
            md_content += STATE_REGISTRY.to_markdown_table(names=state_names)
            md_content += "\n"
            
            md_content += f"| 参数 | 值 |\n"
            md_content += f"|------|----|\n"
            md_content += f"| 采样率 | {self.fs:.0f} Hz |\n"
            md_content += f"| 通道数 | {self.n_channels} |\n"
            md_content += f"| 时间切片 | {self.slice_start_spin.value():.2f}s - {self.slice_end_spin.value():.2f}s |\n"
            md_content += f"| 相关性算法 | {self.corr_method_combo.currentText()} |\n\n"
            
            md_content += "### 2. 可视化结果\n\n"
            
            md_content += "#### 2.1 时域二次切片对比\n\n"
            md_content += f"![时域对比](basic_time_viz.png)\n\n"
            _s0, _s1 = self.find_secondary_slice()
            _t0 = self.slice_start_spin.value() + _s0 / self.fs
            _t1 = self.slice_start_spin.value() + _s1 / self.fs
            md_content += f"**说明**: 显示各通道背景组与实验组的时域信号对比，二次切片范围为 {_fmt_time_range(_t0, _t1)}。\n\n"
            
            md_content += "#### 2.2 频域对比\n\n"
            md_content += f"![频域对比](basic_freq_viz.png)\n\n"
            md_content += "**说明**: 显示各通道背景组与实验组的频域频谱对比。\n\n"
            
            md_content += "#### 2.3 时域相关性\n\n"
            md_content += f"![时域相关性](basic_time_corr.png)\n\n"
            md_content += "**说明**: 各通道实验组与背景组的时域散点图，按敏感性(Kb)降序排列。\n\n"
            
            md_content += "#### 2.4 频域相关性\n\n"
            md_content += f"![频域相关性](basic_freq_corr.png)\n\n"
            md_content += "**说明**: 各通道实验组与背景组的频域散点图，按敏感性(Kb)降序排列。\n\n"
            
            md_content += "### 3. 敏感性排序\n\n"
            md_content += f"> **敏感性判断**: 实验组与背景组越不相关(Kb越小)，通道越敏感。\n\n"
            md_content += f"| 排名 | 通道 | Ka (频域峰值差) | Kb (相关性系数) |\n"
            md_content += f"|------|------|----------------|----------------|\n"
            
            for rank, item in enumerate(self.sensitivity_results, 1):
                md_content += f"| {rank} | {item['channel']} | {item['Ka']:.6f} | {item['Kb']:.6f} |\n"
            
            md_content += "\n"
            
            # 先生成/保存图片，再写 md，避免打开 md 时图片还没落盘
            from report_manager import save_figure_to_file
            try:
                self.visualize_all()
            except Exception as viz_err:
                log(f"[Basic] 生成报告前刷新可视化失败: {viz_err}")
            save_figure_to_file(self.time_canvas.figure, os.path.join(report_dir, "basic_time_viz.png"))
            save_figure_to_file(self.freq_canvas.figure, os.path.join(report_dir, "basic_freq_viz.png"))
            save_figure_to_file(self.time_corr_canvas.figure, os.path.join(report_dir, "basic_time_corr.png"))
            save_figure_to_file(self.freq_corr_canvas.figure, os.path.join(report_dir, "basic_freq_corr.png"))
            
            report_path = os.path.join(report_dir, "basic_response_sensitivity_report.md")
            with open(report_path, 'w', encoding='utf-8') as f:
                f.write(md_content)
            
            QMessageBox.information(self, "完成", f"报告已生成: {report_path}")
            
        except Exception as e:
            log(f"[Basic] 生成报告失败: {e}")
            QMessageBox.warning(self, "错误", f"生成报告失败: {e}")


class AzimuthDiffSensitivityTab(QWidget, _SensitivityCorrelation):
    """子Tab_B: 方位差异敏感性分析"""
    
    def __init__(self, parent=None):
        super().__init__(parent)
        self.exp1_data = None
        self.exp2_data = None
        self.bg1_data = None
        self.bg2_data = None
        self.exp1_meta = {}
        self.exp2_meta = {}
        self.bg1_meta = {}
        self.bg2_meta = {}
        self.exp1_sliced = None
        self.exp2_sliced = None
        self.bg1_sliced = None
        self.bg2_sliced = None
        self.dbg1_data = None
        self.dbg2_data = None
        self.dbg1_freq = None
        self.dbg2_freq = None
        self.correlation_results = {}
        self.sensitivity_results = []
        self.channels = []
        self.fs = 1.0
        self.n_channels = 0
        self.setup_ui()
    
    def setup_ui(self):
        main_layout = QHBoxLayout(self)
        splitter = QSplitter(Qt.Horizontal)
        
        # 左侧面板
        left_panel = QWidget()
        left_layout = QVBoxLayout(left_panel)
        left_layout.setSpacing(8)
        left_layout.setContentsMargins(8, 8, 8, 8)
        
        # 数据导入
        data_group = QGroupBox("数据导入")
        data_layout = QVBoxLayout(data_group)
        
        exp1_layout = QHBoxLayout()
        exp1_layout.addWidget(QLabel("实验组1数据:"))
        self.exp1_file_edit = QLineEdit()
        self.exp1_file_edit.setReadOnly(True)
        exp1_layout.addWidget(self.exp1_file_edit, stretch=1)
        self.exp1_browse_btn = QPushButton("浏览")
        self.exp1_browse_btn.clicked.connect(lambda: self.load_data('exp1'))
        exp1_layout.addWidget(self.exp1_browse_btn)
        data_layout.addLayout(exp1_layout)
        
        bg1_layout = QHBoxLayout()
        bg1_layout.addWidget(QLabel("背景组1数据:"))
        self.bg1_file_edit = QLineEdit()
        self.bg1_file_edit.setReadOnly(True)
        bg1_layout.addWidget(self.bg1_file_edit, stretch=1)
        self.bg1_browse_btn = QPushButton("浏览")
        self.bg1_browse_btn.clicked.connect(lambda: self.load_data('bg1'))
        bg1_layout.addWidget(self.bg1_browse_btn)
        data_layout.addLayout(bg1_layout)
        
        exp2_layout = QHBoxLayout()
        exp2_layout.addWidget(QLabel("实验组2数据:"))
        self.exp2_file_edit = QLineEdit()
        self.exp2_file_edit.setReadOnly(True)
        exp2_layout.addWidget(self.exp2_file_edit, stretch=1)
        self.exp2_browse_btn = QPushButton("浏览")
        self.exp2_browse_btn.clicked.connect(lambda: self.load_data('exp2'))
        exp2_layout.addWidget(self.exp2_browse_btn)
        data_layout.addLayout(exp2_layout)
        
        bg2_layout = QHBoxLayout()
        bg2_layout.addWidget(QLabel("背景组2数据:"))
        self.bg2_file_edit = QLineEdit()
        self.bg2_file_edit.setReadOnly(True)
        bg2_layout.addWidget(self.bg2_file_edit, stretch=1)
        self.bg2_browse_btn = QPushButton("浏览")
        self.bg2_browse_btn.clicked.connect(lambda: self.load_data('bg2'))
        bg2_layout.addWidget(self.bg2_browse_btn)
        data_layout.addLayout(bg2_layout)
        
        left_layout.addWidget(data_group)
        
        # 实验状态对应关系
        state_group = QGroupBox("实验状态对应关系")
        state_layout = QVBoxLayout(state_group)
        
        self.exp1_state_mapper = ExperimentStateMapper("实验组1对应的实验状态")
        state_layout.addWidget(self.exp1_state_mapper)
        
        self.bg1_state_mapper = ExperimentStateMapper("背景组1对应的实验状态")
        state_layout.addWidget(self.bg1_state_mapper)
        
        self.exp2_state_mapper = ExperimentStateMapper("实验组2对应的实验状态")
        state_layout.addWidget(self.exp2_state_mapper)
        
        self.bg2_state_mapper = ExperimentStateMapper("背景组2对应的实验状态")
        state_layout.addWidget(self.bg2_state_mapper)
        
        left_layout.addWidget(state_group)
        
        # 时间切片
        slice_group = QGroupBox("时间切片（一次切片）")
        slice_layout = QHBoxLayout(slice_group)
        slice_layout.addWidget(QLabel("起始时间:"))
        self.slice_start_spin = QDoubleSpinBox()
        self.slice_start_spin.setRange(0, 1000)
        self.slice_start_spin.setValue(0)
        self.slice_start_spin.setSuffix(" s")
        slice_layout.addWidget(self.slice_start_spin)
        
        slice_layout.addWidget(QLabel("结束时间:"))
        self.slice_end_spin = QDoubleSpinBox()
        self.slice_end_spin.setRange(0, 1000)
        self.slice_end_spin.setValue(1)
        self.slice_end_spin.setSuffix(" s")
        slice_layout.addWidget(self.slice_end_spin)
        
        self.apply_slice_btn = QPushButton("应用切片")
        self.apply_slice_btn.clicked.connect(self.apply_time_slice)
        self.apply_slice_btn.setEnabled(False)
        slice_layout.addWidget(self.apply_slice_btn)
        
        left_layout.addWidget(slice_group)
        
        # 第二时间切片（显示窗口，相对一次切片）
        second_slice_group = QGroupBox("第二时间切片（显示窗口，相对一次切片）")
        second_slice_layout = QHBoxLayout(second_slice_group)
        second_slice_layout.addWidget(QLabel("起始:"))
        self.second_start_us = QDoubleSpinBox()
        self.second_start_us.setRange(0, 10000000)
        self.second_start_us.setDecimals(3)
        self.second_start_us.setSuffix(" µs")
        self.second_start_us.setValue(0)
        self.second_start_us.setToolTip("相对一次切片起点；如 10 µs、100 µs")
        second_slice_layout.addWidget(self.second_start_us)
        
        second_slice_layout.addWidget(QLabel("结束:"))
        self.second_end_us = QDoubleSpinBox()
        self.second_end_us.setRange(0, 10000000)
        self.second_end_us.setDecimals(3)
        self.second_end_us.setSuffix(" µs")
        self.second_end_us.setValue(100)
        self.second_end_us.setToolTip("相对一次切片起点；窗口至少 2 个采样点")
        second_slice_layout.addWidget(self.second_end_us)
        
        self.apply_second_btn = QPushButton("应用显示切片")
        self.apply_second_btn.clicked.connect(self.apply_second_time_slice)
        self.apply_second_btn.setEnabled(False)
        second_slice_layout.addWidget(self.apply_second_btn)
        
        left_layout.addWidget(second_slice_group)
        
        # 背景对消算法
        bg_sub_group = QGroupBox("背景对消算法")
        bg_sub_layout = QVBoxLayout(bg_sub_group)
        
        self.bg_method_combo = QComboBox()
        self.bg_method_combo.addItems(BACKGROUND_SUBTRACTION_METHODS)
        self.bg_method_combo.setCurrentText("直接相减")
        bg_sub_layout.addWidget(self.bg_method_combo)
        
        self.apply_bg_btn = QPushButton("执行背景对消")
        self.apply_bg_btn.clicked.connect(self.apply_background_subtraction)
        self.apply_bg_btn.setEnabled(False)
        bg_sub_layout.addWidget(self.apply_bg_btn)
        
        left_layout.addWidget(bg_sub_group)
        
        # 相关性算法选择
        corr_group = QGroupBox("相关性算法")
        corr_layout = QVBoxLayout(corr_group)
        
        self.corr_method_combo = QComboBox()
        all_methods = list(TIME_DOMAIN_METHODS.keys()) + list(FREQ_DOMAIN_METHODS.keys())
        self.corr_method_combo.addItems(all_methods)
        self.corr_method_combo.setCurrentText("皮尔逊相关系数")
        corr_layout.addWidget(self.corr_method_combo)
        
        self.compute_corr_btn = QPushButton("计算相关性")
        self.compute_corr_btn.clicked.connect(self.compute_correlation)
        self.compute_corr_btn.setEnabled(False)
        corr_layout.addWidget(self.compute_corr_btn)
        
        left_layout.addWidget(corr_group)
        
        # 报告操作
        report_layout = QHBoxLayout()
        
        self.browse_report_dir_btn = QPushButton("浏览报告保存位置")
        self.browse_report_dir_btn.setStyleSheet("background-color: #9C27B0; color: white; padding: 6px;")
        self.browse_report_dir_btn.clicked.connect(self.browse_report_dir)
        report_layout.addWidget(self.browse_report_dir_btn)
        
        self.add_report_block_btn = QPushButton("添加报告BLOCK")
        self.add_report_block_btn.setStyleSheet("background-color: #4CAF50; color: white; font-weight: bold; padding: 6px;")
        self.add_report_block_btn.clicked.connect(self.add_report_block)
        self.add_report_block_btn.setEnabled(False)
        report_layout.addWidget(self.add_report_block_btn)
        
        self.gen_report_btn = QPushButton("生成报告")
        self.gen_report_btn.setStyleSheet("background-color: #FF9800; color: white; font-weight: bold; padding: 6px;")
        self.gen_report_btn.clicked.connect(self.generate_report)
        self.gen_report_btn.setEnabled(False)
        report_layout.addWidget(self.gen_report_btn)
        
        left_layout.addLayout(report_layout)
        
        left_layout.addStretch()
        splitter.addWidget(left_panel)
        
        # 右侧面板：可视化子Tab
        right_panel = QWidget()
        right_layout = QVBoxLayout(right_panel)
        
        self.viz_tabs = QTabWidget()
        
        # 时域可视化
        self.time_viz_tab = QWidget()
        self.time_viz_layout = QVBoxLayout(self.time_viz_tab)
        self.time_canvas = create_canvas(self)
        self.time_toolbar = NavigationToolbar(self.time_canvas, self)
        self.time_viz_layout.addWidget(self.time_toolbar)
        self.time_viz_layout.addWidget(self.time_canvas, stretch=1)
        self.viz_tabs.addTab(self.time_viz_tab, "时域可视化")
        
        # 频域可视化
        self.freq_viz_tab = QWidget()
        self.freq_viz_layout = QVBoxLayout(self.freq_viz_tab)
        self.freq_canvas = create_canvas(self)
        self.freq_toolbar = NavigationToolbar(self.freq_canvas, self)
        self.freq_viz_layout.addWidget(self.freq_toolbar)
        self.freq_viz_layout.addWidget(self.freq_canvas, stretch=1)
        self.viz_tabs.addTab(self.freq_viz_tab, "频域可视化")
        
        # 时域相关性可视化
        self.time_corr_tab = QWidget()
        self.time_corr_layout = QVBoxLayout(self.time_corr_tab)
        self.time_corr_canvas = create_canvas(self)
        self.time_corr_toolbar = NavigationToolbar(self.time_corr_canvas, self)
        self.time_corr_layout.addWidget(self.time_corr_toolbar)
        self.time_corr_layout.addWidget(self.time_corr_canvas, stretch=1)
        self.viz_tabs.addTab(self.time_corr_tab, "时域相关性")
        
        # 频域相关性可视化
        self.freq_corr_tab = QWidget()
        self.freq_corr_layout = QVBoxLayout(self.freq_corr_tab)
        self.freq_corr_canvas = create_canvas(self)
        self.freq_corr_toolbar = NavigationToolbar(self.freq_corr_canvas, self)
        self.freq_corr_layout.addWidget(self.freq_corr_toolbar)
        self.freq_corr_layout.addWidget(self.freq_corr_canvas, stretch=1)
        self.viz_tabs.addTab(self.freq_corr_tab, "频域相关性")
        
        # 敏感性排序表
        self.sensitivity_tab = QWidget()
        self.sensitivity_layout = QVBoxLayout(self.sensitivity_tab)
        self.sensitivity_table = QTableWidget()
        self.sensitivity_table.setColumnCount(3)
        self.sensitivity_table.setHorizontalHeaderLabels(['通道', 'Kb (相关性系数)', '敏感性排名'])
        self.sensitivity_table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.sensitivity_layout.addWidget(self.sensitivity_table)
        self.viz_tabs.addTab(self.sensitivity_tab, "敏感性排序")
        self.viz_tabs.currentChanged.connect(self._render_pending_correlation_plot)
        
        right_layout.addWidget(self.viz_tabs, stretch=1)
        splitter.addWidget(right_panel)
        splitter.setSizes([300, 900])
        
        main_layout.addWidget(splitter)
    
    def _get_num_channels(self, data):
        data = np.asarray(data)
        if len(data.shape) == 1:
            return 1
        return data.shape[1]
    
    def load_data(self, data_type, *, filepath=None):
        path = filepath
        if path is None:
            path, _ = QFileDialog.getOpenFileName(self, f"选择{data_type}数据文件", "",
                                                  "TDMS Files (*.tdms);;All Files (*)")
        if path:
            try:
                data, fs, meta = load_data(path)
                meta['fs'] = fs
                meta['filepath'] = path
                if data_type == 'exp1':
                    self.exp1_data = data
                    self.exp1_meta = meta
                    self.exp1_file_edit.setText(os.path.basename(path))
                    self.exp1_state_mapper.set_data(data)
                elif data_type == 'exp2':
                    self.exp2_data = data
                    self.exp2_meta = meta
                    self.exp2_file_edit.setText(os.path.basename(path))
                    self.exp2_state_mapper.set_data(data)
                elif data_type == 'bg1':
                    self.bg1_data = data
                    self.bg1_meta = meta
                    self.bg1_file_edit.setText(os.path.basename(path))
                    self.bg1_state_mapper.set_data(data)
                elif data_type == 'bg2':
                    self.bg2_data = data
                    self.bg2_meta = meta
                    self.bg2_file_edit.setText(os.path.basename(path))
                    self.bg2_state_mapper.set_data(data)
                
                log(f"[Azimuth] 加载{data_type}数据: {len(data)} samples, {self._get_num_channels(data)} channels, fs={fs}")
                self.check_data_ready()
            except Exception as e:
                if filepath is not None:
                    raise
                QMessageBox.warning(self, "错误", f"加载{data_type}数据失败: {e}")
    
    def refresh_experiment_states(self):
        """从全局注册表刷新实验状态下拉菜单"""
        from experiment_state import STATE_REGISTRY
        names = STATE_REGISTRY.get_state_names()
        self.exp1_state_mapper.refresh_states(names)
        self.bg1_state_mapper.refresh_states(names)
        self.exp2_state_mapper.refresh_states(names)
        self.bg2_state_mapper.refresh_states(names)
    
    def check_data_ready(self):
        all_data = [self.exp1_data, self.exp2_data, self.bg1_data, self.bg2_data]
        if all(d is not None for d in all_data):
            n_chs = [self._get_num_channels(d) for d in all_data]
            fss = [
                self.exp1_meta.get('fs', 1.0),
                self.exp2_meta.get('fs', 1.0),
                self.bg1_meta.get('fs', 1.0),
                self.bg2_meta.get('fs', 1.0)
            ]
            
            if len(set(n_chs)) != 1:
                QMessageBox.warning(self, "错误", 
                    f"通道数不匹配！\n实验组1: {n_chs[0]} 通道\n实验组2: {n_chs[1]} 通道\n背景组1: {n_chs[2]} 通道\n背景组2: {n_chs[3]} 通道")
                self.apply_slice_btn.setEnabled(False)
                return
            
            fs_ref = fss[0]
            fs_mismatch = False
            for i, fs in enumerate(fss):
                if abs(fs - fs_ref) / fs_ref > 1e-6:
                    fs_mismatch = True
                    break
            if fs_mismatch:
                QMessageBox.warning(self, "错误", 
                    f"采样率不匹配！\n实验组1: {fss[0]} Hz\n实验组2: {fss[1]} Hz\n背景组1: {fss[2]} Hz\n背景组2: {fss[3]} Hz")
                self.apply_slice_btn.setEnabled(False)
                return
            
            self.fs = fss[0]
            self.n_channels = n_chs[0]
            self.channels = [f"CH{i+1}" for i in range(self.n_channels)]
            self.apply_slice_btn.setEnabled(True)
    
    def apply_time_slice(self):
        start_time = self.slice_start_spin.value()
        end_time = self.slice_end_spin.value()
        
        if start_time >= end_time:
            QMessageBox.warning(self, "提示", "结束时间必须大于起始时间")
            return
        
        fs = self.fs
        start_idx = int(start_time * fs)
        end_idx = int(end_time * fs)
        
        self.exp1_sliced = self.exp1_data[start_idx:end_idx]
        self.exp2_sliced = self.exp2_data[start_idx:end_idx]
        self.bg1_sliced = self.bg1_data[start_idx:end_idx]
        self.bg2_sliced = self.bg2_data[start_idx:end_idx]
        
        log(f"[Azimuth] 时间切片: {start_time}s - {end_time}s, {len(self.exp1_sliced)} samples")
        self.display_slice_start = None
        self.display_slice_end = None
        self.apply_bg_btn.setEnabled(True)
        if hasattr(self, 'apply_second_btn'):
            self.apply_second_btn.setEnabled(True)
        QMessageBox.information(self, "完成", f"时间切片已应用（{len(self.exp1_sliced)} 个采样点）")
    
    def apply_second_time_slice(self):
        rel_start = self.second_start_us.value() * 1e-6
        rel_end = self.second_end_us.value() * 1e-6
        
        if rel_start >= rel_end:
            QMessageBox.warning(self, "提示", "第二时间切片结束必须大于起始")
            return
        
        min_dur = 2.0 / self.fs
        if (rel_end - rel_start) < min_dur:
            QMessageBox.warning(
                self, "提示",
                f"当前采样率 {self.fs:.0f} Hz，最小窗口约 {min_dur*1e6:.2f} µs（2 个采样点）。\n"
                f"当前 {((rel_end-rel_start)*1e6):.3f} µs 太短，请增大窗口。")
            return
        
        slice_start = self.slice_start_spin.value()
        slice_end = self.slice_end_spin.value()
        if rel_end > (slice_end - slice_start) + 1e-12:
            QMessageBox.warning(
                self, "提示",
                f"第二时间切片超出一时间切片范围（0 – {(slice_end-slice_start)*1e6:.1f} µs）。")
            return
        
        if getattr(self, 'dbg1_data', None) is None:
            QMessageBox.warning(self, "提示", "请先执行背景对消")
            return
        
        self.display_slice_start = slice_start + rel_start
        self.display_slice_end = slice_start + rel_end
        log(f"[Azimuth] 第二时间切片: {_fmt_time_range(self.display_slice_start, self.display_slice_end)}")
        self.visualize_all()
    
    def apply_background_subtraction(self):
        method = self.bg_method_combo.currentText()
        
        if QMessageBox.question(
                self, "确认背景对消",
                f"将对 {self.n_channels} 个通道执行“{method}”背景对消。\n"
                f"数据较大时可能需要几秒，期间会显示进度。\n\n是否继续？",
                QMessageBox.Yes | QMessageBox.No, QMessageBox.Yes) != QMessageBox.Yes:
            return
        
        dlg = _show_progress(self, "正在执行背景对消...", self.n_channels + 1)
        self.dbg1_data = []
        self.dbg2_data = []
        
        for ch in range(self.n_channels):
            if self.n_channels > 1:
                exp1_ch = self.exp1_sliced[:, ch].flatten()
                exp2_ch = self.exp2_sliced[:, ch].flatten()
                bg1_ch = self.bg1_sliced[:, ch].flatten()
                bg2_ch = self.bg2_sliced[:, ch].flatten()
            else:
                exp1_ch = self.exp1_sliced.flatten()
                exp2_ch = self.exp2_sliced.flatten()
                bg1_ch = self.bg1_sliced.flatten()
                bg2_ch = self.bg2_sliced.flatten()
            
            min_len1 = min(len(exp1_ch), len(bg1_ch))
            min_len2 = min(len(exp2_ch), len(bg2_ch))
            
            exp1_ch = exp1_ch[:min_len1]
            bg1_ch = bg1_ch[:min_len1]
            exp2_ch = exp2_ch[:min_len2]
            bg2_ch = bg2_ch[:min_len2]
            
            dbg1 = subtract_background(exp1_ch, bg1_ch, method)
            dbg2 = subtract_background(exp2_ch, bg2_ch, method)
            
            self.dbg1_data.append(dbg1)
            self.dbg2_data.append(dbg2)
            dlg.setValue(ch + 1)
            dlg.setLabelText(f"背景对消: 通道 {ch+1}/{self.n_channels}")
            QApplication.processEvents()
        
        if self.n_channels > 1:
            self.dbg1_data = np.column_stack(self.dbg1_data)
            self.dbg2_data = np.column_stack(self.dbg2_data)
        else:
            self.dbg1_data = np.array(self.dbg1_data[0])
            self.dbg2_data = np.array(self.dbg2_data[0])
        
        self.compute_freq_domain()
        self.compute_corr_btn.setEnabled(True)
        self.gen_report_btn.setEnabled(True)
        
        dlg.setValue(dlg.maximum())
        QApplication.processEvents()
        dlg.close()
        task_message(self, "完成", "背景对消已完成")
    
    def compute_freq_domain(self):
        n_ch = self.n_channels
        self.dbg1_freq = []
        self.dbg2_freq = []
        
        for ch in range(n_ch):
            if n_ch > 1:
                dbg1_ch = self.dbg1_data[:, ch].flatten()
                dbg2_ch = self.dbg2_data[:, ch].flatten()
            else:
                dbg1_ch = self.dbg1_data.flatten()
                dbg2_ch = self.dbg2_data.flatten()
            
            self.dbg1_freq.append(get_spectrum(dbg1_ch, self.fs))
            self.dbg2_freq.append(get_spectrum(dbg2_ch, self.fs))
    
    def compute_correlation(self):
        self._start_correlation(
            self.dbg1_data, self.dbg2_data, self.dbg1_freq, self.dbg2_freq, ('dbg1', 'dbg2')
        )

    def display_sensitivity_table(self):
        self.sensitivity_table.setRowCount(len(self.sensitivity_results))
        
        for row, item in enumerate(self.sensitivity_results):
            self.sensitivity_table.setItem(row, 0, QTableWidgetItem(item['channel']))
            self.sensitivity_table.setItem(row, 1, QTableWidgetItem(f"{item['Kb']:.6f}"))
            self.sensitivity_table.setItem(row, 2, QTableWidgetItem(str(row + 1)))
    
    def find_secondary_slice(self):
        """自动选二次切片：优先取 1 kHz 以上的显著高频峰，窗口取 5 个周期。"""
        spectra = list(getattr(self, 'dbg1_freq', [])) + list(getattr(self, 'dbg2_freq', []))
        data = getattr(self, 'dbg1_data', None)
        n_samples = len(data) if data is not None else 0
        if not spectra or n_samples == 0:
            return 0, min(n_samples, 4)
        
        avg_spectrum = np.mean(spectra, axis=0)
        peak_freq = _pick_secondary_peak_freq(avg_spectrum, self.fs)
        window_duration = (5.0 / peak_freq) if peak_freq > 0 else 1e-3
        
        min_samples = 4
        max_samples = max(min_samples, min(n_samples // 2, int(0.05 * self.fs)))
        win_samples = int(round(window_duration * self.fs))
        win_samples = max(min_samples, min(win_samples, max_samples))
        start_sample = max(0, (n_samples - win_samples) // 2)
        return start_sample, start_sample + win_samples
    
    def visualize_all(self):
        self._pending_viz = set()
        self.visualize_time_domain()
        self.visualize_freq_domain()
        self.visualize_time_correlation()
        self.visualize_freq_correlation()
    
    def visualize_time_domain(self):
        slice_start = self.slice_start_spin.value()
        if getattr(self, 'display_slice_start', None) is not None:
            start_time = self.display_slice_start
            end_time = self.display_slice_end
            start_idx = int(round((start_time - slice_start) * self.fs))
            end_idx = int(round((end_time - slice_start) * self.fs))
        else:
            start_idx, end_idx = self.find_secondary_slice()
            start_time = slice_start + start_idx / self.fs
            end_time = slice_start + end_idx / self.fs
        
        n_avail = len(self.dbg1_data) if getattr(self, 'dbg1_data', None) is not None else 0
        start_idx = max(0, min(start_idx, n_avail))
        end_idx = max(start_idx, min(end_idx, n_avail))
        if end_idx <= start_idx:
            log("[Azimuth] 第二时间切片为空，跳过时域可视化")
            return
        
        fig = self.time_canvas.figure
        fig.clear()
        
        n_rows = self.n_channels
        n_cols = 2
        
        fig_height = n_rows * 2.8
        fig_width = 16.0
        if fig_height > 40:
            fig_height = 40
        fig.set_size_inches(fig_width, fig_height)
        
        gs = fig.add_gridspec(n_rows, n_cols, hspace=0.6, wspace=0.5)
        
        for i in range(n_rows):
            for j in range(n_cols):
                ax = fig.add_subplot(gs[i, j])
                if j == 0:
                    if self.n_channels > 1:
                        data = self.dbg1_data[start_idx:end_idx, i].flatten()
                    else:
                        data = self.dbg1_data[start_idx:end_idx].flatten()
                    t, xlabel_txt = _time_axis_values(start_time, end_time, len(data))
                    ax.plot(t, data, linewidth=1.0, color='#FF9800')
                else:
                    if self.n_channels > 1:
                        data = self.dbg2_data[start_idx:end_idx, i].flatten()
                    else:
                        data = self.dbg2_data[start_idx:end_idx].flatten()
                    t, xlabel_txt = _time_axis_values(start_time, end_time, len(data))
                    ax.plot(t, data, linewidth=1.0, color='#2196F3')
                
                ax.tick_params(axis='both', labelsize=6, pad=3)
                ax.grid(True, alpha=0.2, linestyle='--')
                ax.set_facecolor('#f8f9fa')
                ax.text(0.98, 0.98, self.channels[i], transform=ax.transAxes,
                        ha='right', va='top', fontsize=7, fontweight='bold',
                        bbox=dict(boxstyle='round,pad=0.2', facecolor='white', 
                                  edgecolor='#ccc', alpha=0.9))
                
                if j == 0:
                    ax.set_ylabel("信号值", fontsize=7, labelpad=4)
                else:
                    ax.set_yticklabels([])
                
                if i == n_rows - 1:
                    ax.set_xlabel(xlabel_txt, fontsize=7, labelpad=4)
                else:
                    ax.set_xticklabels([])
        
        gs_top = fig.add_gridspec(1, n_cols, top=0.98, bottom=0.95)
        ax_bg_title = fig.add_subplot(gs_top[0, 0])
        ax_bg_title.text(0.5, 0.5, '去背景状态1', ha='center', va='center', fontsize=12, fontweight='bold', color='#E65100')
        ax_bg_title.set_axis_off()
        
        ax_exp_title = fig.add_subplot(gs_top[0, 1])
        ax_exp_title.text(0.5, 0.5, '去背景状态2', ha='center', va='center', fontsize=12, fontweight='bold', color='#1565C0')
        ax_exp_title.set_axis_off()
        
        fig.suptitle(f"去背景时域二次切片对比（时间范围: {_fmt_time_range(start_time, end_time)}）", fontsize=12, fontweight='bold', y=1.02)
        fig.subplots_adjust(top=0.94, bottom=0.06, left=0.06, right=0.98, hspace=0.6, wspace=0.5)
        self.time_canvas.draw()
    
    def visualize_freq_domain(self):
        fig = self.freq_canvas.figure
        fig.clear()
        
        n_rows = self.n_channels
        n_cols = 2
        
        fig_height = n_rows * 2.8
        fig_width = 16.0
        if fig_height > 40:
            fig_height = 40
        fig.set_size_inches(fig_width, fig_height)
        
        gs = fig.add_gridspec(n_rows, n_cols, hspace=0.6, wspace=0.5)
        
        for i in range(n_rows):
            for j in range(n_cols):
                ax = fig.add_subplot(gs[i, j])
                if j == 0:
                    data = self.dbg1_freq[i]
                    f = np.linspace(0, self.fs/2, len(data))
                    ax.semilogy(f, data, linewidth=1.0, color='#FF9800')
                else:
                    data = self.dbg2_freq[i]
                    f = np.linspace(0, self.fs/2, len(data))
                    ax.semilogy(f, data, linewidth=1.0, color='#2196F3')
                
                ax.tick_params(axis='both', labelsize=6, pad=3)
                ax.grid(True, alpha=0.2, linestyle='--')
                ax.set_xlim(0, self.fs/2)
                ax.set_facecolor('#f8f9fa')
                ax.text(0.98, 0.98, self.channels[i], transform=ax.transAxes,
                        ha='right', va='top', fontsize=7, fontweight='bold',
                        bbox=dict(boxstyle='round,pad=0.2', facecolor='white', 
                                  edgecolor='#ccc', alpha=0.9))
                
                if j == 0:
                    ax.set_ylabel("功率谱密度", fontsize=7, labelpad=4)
                else:
                    ax.set_yticklabels([])
                
                if i == n_rows - 1:
                    ax.set_xlabel("频率(Hz)", fontsize=7, labelpad=4)
                else:
                    ax.set_xticklabels([])
        
        gs_top = fig.add_gridspec(1, n_cols, top=0.98, bottom=0.95)
        ax_bg_title = fig.add_subplot(gs_top[0, 0])
        ax_bg_title.text(0.5, 0.5, '去背景状态1', ha='center', va='center', fontsize=12, fontweight='bold', color='#E65100')
        ax_bg_title.set_axis_off()
        
        ax_exp_title = fig.add_subplot(gs_top[0, 1])
        ax_exp_title.text(0.5, 0.5, '去背景状态2', ha='center', va='center', fontsize=12, fontweight='bold', color='#1565C0')
        ax_exp_title.set_axis_off()
        
        fig.suptitle("去背景频域对比", fontsize=14, fontweight='bold', y=1.02)
        fig.subplots_adjust(top=0.94, bottom=0.06, left=0.06, right=0.98, hspace=0.6, wspace=0.5)
        self.freq_canvas.draw()
    
    def visualize_time_correlation(self):
        fig = self.time_corr_canvas.figure
        fig.clear()
        
        if not self.sensitivity_results:
            ax = fig.add_subplot(111)
            ax.text(0.5, 0.5, '请先计算相关性', ha='center', va='center')
            ax.set_axis_off()
            fig.suptitle("时域相关性", fontsize=14)
            self.time_corr_canvas.draw()
            return
        
        sorted_channels = [r['channel'] for r in self.sensitivity_results]
        n_channels = len(sorted_channels)
        n_cols = 2
        n_rows = (n_channels + n_cols - 1) // n_cols
        
        if n_channels == 0:
            ax = fig.add_subplot(111)
            ax.text(0.5, 0.5, '请先计算相关性', ha='center', va='center')
            ax.set_axis_off()
            fig.suptitle("时域相关性", fontsize=14)
            self.time_corr_canvas.draw()
            return
        
        fig_height = n_rows * 2.8
        fig_width = 16.0
        if fig_height > 40:
            fig_height = 40
        fig.set_size_inches(fig_width, fig_height)
        
        gs = fig.add_gridspec(n_rows, n_cols, hspace=0.6, wspace=0.5)
        
        idx = 0
        for i in range(n_rows):
            for j in range(n_cols):
                if idx >= n_channels:
                    break
                ch = sorted_channels[idx]
                ax = fig.add_subplot(gs[i, j])
                
                result = self.correlation_results.get(ch, {})
                dbg1_data = result.get('dbg1_data', [])
                dbg2_data = result.get('dbg2_data', [])
                
                if len(dbg1_data) > 0 and len(dbg2_data) > 0:
                    ax.scatter(dbg1_data[:500], dbg2_data[:500], s=3, alpha=0.4, color='#2196F3')
                
                kb = result.get('Kb', 0)
                ka = result.get('Ka', 0)
                ax.tick_params(axis='both', labelsize=6, pad=3)
                ax.grid(True, alpha=0.2, linestyle='--')
                ax.set_facecolor('#f8f9fa')
                ax.text(0.98, 0.98, f"{ch}", transform=ax.transAxes,
                        ha='right', va='top', fontsize=7, fontweight='bold',
                        bbox=dict(boxstyle='round,pad=0.2', facecolor='white', 
                                  edgecolor='#ccc', alpha=0.9))
                ax.text(0.02, 0.02, f"Kb={kb:.4f}\nKa={ka:.4f}", 
                        transform=ax.transAxes, 
                        ha='left', va='bottom', fontsize=6,
                        bbox=dict(boxstyle='round', facecolor='white', alpha=0.9))
                
                if j == 0:
                    ax.set_ylabel('去背景状态2', fontsize=7, labelpad=4)
                else:
                    ax.set_yticklabels([])
                
                if i == n_rows - 1:
                    ax.set_xlabel('去背景状态1', fontsize=7, labelpad=4)
                else:
                    ax.set_xticklabels([])
                
                idx += 1
        
        fig.suptitle(f"时域相关性（按Kb升序排列，相关性越小敏感性越高）", fontsize=14, fontweight='bold', y=1.02)
        fig.subplots_adjust(top=0.94, bottom=0.06, left=0.06, right=0.98, hspace=0.6, wspace=0.5)
        self.time_corr_canvas.draw()
    
    def visualize_freq_correlation(self):
        fig = self.freq_corr_canvas.figure
        fig.clear()
        
        if not self.sensitivity_results:
            ax = fig.add_subplot(111)
            ax.text(0.5, 0.5, '请先计算相关性', ha='center', va='center')
            ax.set_axis_off()
            fig.suptitle("频域相关性", fontsize=14)
            self.freq_corr_canvas.draw()
            return
        
        sorted_channels = [r['channel'] for r in self.sensitivity_results]
        n_channels = len(sorted_channels)
        n_cols = 2
        n_rows = (n_channels + n_cols - 1) // n_cols
        
        if n_channels == 0:
            ax = fig.add_subplot(111)
            ax.text(0.5, 0.5, '请先计算相关性', ha='center', va='center')
            ax.set_axis_off()
            fig.suptitle("频域相关性", fontsize=14)
            self.freq_corr_canvas.draw()
            return
        
        fig_height = n_rows * 2.8
        fig_width = 16.0
        if fig_height > 40:
            fig_height = 40
        fig.set_size_inches(fig_width, fig_height)
        
        gs = fig.add_gridspec(n_rows, n_cols, hspace=0.6, wspace=0.5)
        
        idx = 0
        for i in range(n_rows):
            for j in range(n_cols):
                if idx >= n_channels:
                    break
                ch = sorted_channels[idx]
                ax = fig.add_subplot(gs[i, j])
                
                result = self.correlation_results.get(ch, {})
                dbg1_freq = result.get('dbg1_freq', [])
                dbg2_freq = result.get('dbg2_freq', [])
                
                if len(dbg1_freq) > 0 and len(dbg2_freq) > 0:
                    ax.scatter(dbg1_freq, dbg2_freq, s=3, alpha=0.4, color='#2196F3')
                
                kb = result.get('Kb', 0)
                ka = result.get('Ka', 0)
                ax.tick_params(axis='both', labelsize=6, pad=3)
                ax.grid(True, alpha=0.2, linestyle='--')
                ax.set_facecolor('#f8f9fa')
                ax.text(0.98, 0.98, f"{ch}", transform=ax.transAxes,
                        ha='right', va='top', fontsize=7, fontweight='bold',
                        bbox=dict(boxstyle='round,pad=0.2', facecolor='white', 
                                  edgecolor='#ccc', alpha=0.9))
                ax.text(0.02, 0.02, f"Kb={kb:.4f}\nKa={ka:.4f}", 
                        transform=ax.transAxes, 
                        ha='left', va='bottom', fontsize=6,
                        bbox=dict(boxstyle='round', facecolor='white', alpha=0.9))
                
                if j == 0:
                    ax.set_ylabel('去背景状态2频谱', fontsize=7, labelpad=4)
                else:
                    ax.set_yticklabels([])
                
                if i == n_rows - 1:
                    ax.set_xlabel('去背景状态1频谱', fontsize=7, labelpad=4)
                else:
                    ax.set_xticklabels([])
                
                idx += 1
        
        fig.suptitle(f"频域相关性（按Kb升序排列，相关性越小敏感性越高）", fontsize=14, fontweight='bold', y=1.02)
        fig.subplots_adjust(top=0.94, bottom=0.06, left=0.06, right=0.98, hspace=0.6, wspace=0.5)
        self.freq_corr_canvas.draw()
    
    def browse_report_dir(self):
        from PyQt5.QtWidgets import QFileDialog
        from experiment_state import REPORT_MANAGER
        
        dir_path = QFileDialog.getExistingDirectory(self, "选择报告保存目录")
        if dir_path:
            REPORT_MANAGER.set_report_dir(dir_path)
            log(f"[Basic/Azimuth] 报告目录已设置: {dir_path}")
    
    def refresh_experiment_states(self):
        from experiment_state import STATE_REGISTRY
        names = STATE_REGISTRY.get_state_names()
        if hasattr(self, 'exp_state_mapper'):
            self.exp_state_mapper.refresh_states(names)
            self.bg_state_mapper.refresh_states(names)
        elif hasattr(self, 'exp1_state_mapper'):
            self.exp1_state_mapper.refresh_states(names)
            self.bg1_state_mapper.refresh_states(names)
            self.exp2_state_mapper.refresh_states(names)
            self.bg2_state_mapper.refresh_states(names)
    
    def push_experiment_state(self, state_name):
        if hasattr(self, 'exp_state_mapper'):
            self.exp_state_mapper.set_state(state_name)
        elif hasattr(self, 'exp1_state_mapper'):
            self.exp1_state_mapper.set_state(state_name)
        log(f"[Basic/Azimuth] 接收推送的实验状态: {state_name}")
    
    def check_experiment_state_associated(self):
        if hasattr(self, 'exp_state_mapper'):
            exp_state = self.exp_state_mapper.get_selected_state()
            bg_state = self.bg_state_mapper.get_selected_state()
            if not exp_state or not bg_state:
                QMessageBox.warning(self, "提示", 
                    "请为实验组和背景组关联实验状态！\n\n" +
                    f"实验组状态: {'已关联' if exp_state else '未关联'}\n" +
                    f"背景组状态: {'已关联' if bg_state else '未关联'}\n\n" +
                    "请在实验状态定义Tab中定义实验状态，并通过推送或下拉菜单关联。")
                return False
        elif hasattr(self, 'exp1_state_mapper'):
            exp1_state = self.exp1_state_mapper.get_selected_state()
            bg1_state = self.bg1_state_mapper.get_selected_state()
            exp2_state = self.exp2_state_mapper.get_selected_state()
            bg2_state = self.bg2_state_mapper.get_selected_state()
            if not exp1_state or not bg1_state or not exp2_state or not bg2_state:
                QMessageBox.warning(self, "提示", 
                    "请为所有实验组和背景组关联实验状态！\n\n" +
                    f"实验组1状态: {'已关联' if exp1_state else '未关联'}\n" +
                    f"背景组1状态: {'已关联' if bg1_state else '未关联'}\n" +
                    f"实验组2状态: {'已关联' if exp2_state else '未关联'}\n" +
                    f"背景组2状态: {'已关联' if bg2_state else '未关联'}\n\n" +
                    "请在实验状态定义Tab中定义实验状态，并通过推送或下拉菜单关联。")
                return False
        return True
    
    def add_report_block(self):
        if not self.sensitivity_results:
            QMessageBox.warning(self, "提示", "请先计算相关性")
            return
        
        if not self.check_experiment_state_associated():
            return
        
        try:
            from experiment_state import ReportBlock, REPORT_MANAGER
            from report_manager import save_figure_to_file
            
            report_dir = REPORT_MANAGER.get_report_dir()
            if not report_dir:
                QMessageBox.warning(self, "提示", "请先设置报告目录")
                return
            
            os.makedirs(report_dir, exist_ok=True)
            
            md_content = f"## 敏感性分析报告\n\n"
            md_content += "### 1. 实验状态定义\n\n"
            
            from experiment_state import STATE_REGISTRY
            state_names = []
            for _mapper in (self.exp1_state_mapper, self.bg1_state_mapper,
                            self.exp2_state_mapper, self.bg2_state_mapper):
                _name = _mapper.get_state_name()
                if _name and _name not in state_names:
                    state_names.append(_name)
            
            md_content += STATE_REGISTRY.to_markdown_table(names=state_names)
            md_content += "\n"
            
            md_content += f"| 参数 | 值 |\n"
            md_content += f"|------|----|\n"
            md_content += f"| 采样率 | {self.fs:.0f} Hz |\n"
            md_content += f"| 通道数 | {self.n_channels} |\n"
            md_content += f"| 时间切片 | {self.slice_start_spin.value():.2f}s - {self.slice_end_spin.value():.2f}s |\n"
            md_content += f"| 相关性算法 | {self.corr_method_combo.currentText()} |\n\n"
            
            md_content += "### 2. 通道敏感性分析（左背景右实验）\n\n"
            md_content += "> **左列**: 背景数据 | **右列**: 实验数据\n\n"
            
            from plot_utils import calc_figsize
            import matplotlib.pyplot as plt
            
            all_images = []
            
            if QMessageBox.question(
                    self, "确认生成报告",
                    f"将为 {self.n_channels} 个通道生成报告图。\n"
                    f"可能需要十几秒，期间会显示进度。\n\n是否继续？",
                    QMessageBox.Yes | QMessageBox.No, QMessageBox.Yes) != QMessageBox.Yes:
                return
            dlg = _show_progress(self, "正在生成报告图...", self.n_channels + 1)
            
            slice_start = self.slice_start_spin.value()
            if getattr(self, 'display_slice_start', None) is not None:
                start_time = self.display_slice_start
                end_time = self.display_slice_end
                offset_start = int(round((start_time - slice_start) * self.fs))
                offset_end = int(round((end_time - slice_start) * self.fs))
            else:
                offset_start, offset_end = self.find_secondary_slice()
                start_time = slice_start + offset_start / self.fs
                end_time = slice_start + offset_end / self.fs
            
            n_avail = len(self.dbg1_data) if getattr(self, 'dbg1_data', None) is not None else 0
            offset_start = max(0, min(offset_start, n_avail))
            offset_end = max(offset_start, min(offset_end, n_avail))
            if offset_end <= offset_start:
                QMessageBox.warning(self, "提示", "第二时间切片为空，无法生成报告图")
                return
            
            for i, channel_name in enumerate(self.channels):
                n_subplots = 3
                n_cols = 2
                figsize = calc_figsize(n_subplots * 2, n_cols=n_cols)
                fig, axes = plt.subplots(n_subplots, n_cols, figsize=figsize)
                
                if self.n_channels > 1:
                    bg_data = self.dbg1_data[offset_start:offset_end, i].flatten()
                    exp_data = self.dbg2_data[offset_start:offset_end, i].flatten()
                else:
                    bg_data = self.dbg1_data[offset_start:offset_end].flatten()
                    exp_data = self.dbg2_data[offset_start:offset_end].flatten()
                t, t_label = _time_axis_values(start_time, end_time, len(bg_data))
                axes[0, 0].plot(t, bg_data, linewidth=1.0, color='orange')
                axes[0, 0].set_xlabel(t_label, fontsize=8)
                axes[0, 0].set_title(f"去背景状态1", fontsize=10)
                axes[0, 0].tick_params(axis='both', labelsize=8)
                
                axes[0, 1].plot(t, exp_data, linewidth=1.0)
                axes[0, 1].set_xlabel(t_label, fontsize=8)
                axes[0, 1].set_title(f"去背景状态2", fontsize=10)
                axes[0, 1].tick_params(axis='both', labelsize=8)
                
                from scipy import signal
                f_bg, Pxx_bg = signal.welch(bg_data, fs=self.fs, nperseg=min(len(bg_data), 1024))
                f_exp, Pxx_exp = signal.welch(exp_data, fs=self.fs, nperseg=min(len(exp_data), 1024))
                
                axes[1, 0].semilogy(f_bg, Pxx_bg, linewidth=1.0, color='orange')
                axes[1, 0].set_title(f"去背景状态1频谱", fontsize=10)
                axes[1, 0].set_xlim(0, self.fs/2)
                axes[1, 0].tick_params(axis='both', labelsize=8)
                
                axes[1, 1].semilogy(f_exp, Pxx_exp, linewidth=1.0)
                axes[1, 1].set_title(f"去背景状态2频谱", fontsize=10)
                axes[1, 1].set_xlim(0, self.fs/2)
                axes[1, 1].tick_params(axis='both', labelsize=8)
                
                corr_value = self.sensitivity_results[i].get('Kb', 0)
                axes[2, 0].text(0.5, 0.5, f"相关性系数\nKb = {corr_value:.6f}", 
                               ha='center', va='center', fontsize=10)
                axes[2, 0].set_axis_off()
                
                axes[2, 1].text(0.5, 0.5, f"敏感性排名\n第{i+1}名", 
                               ha='center', va='center', fontsize=10)
                axes[2, 1].set_axis_off()
                
                fig.suptitle(f"通道 {channel_name} - 敏感性分析", fontsize=12)
                fig.tight_layout(rect=[0.02, 0.02, 1, 0.96])
                
                path = os.path.join(report_dir, f"sensitivity_{channel_name}.png")
                fig.savefig(path, dpi=150, bbox_inches='tight')
                plt.close(fig)
                all_images.append(path)
                
                md_content += f"#### 通道 {channel_name}\n\n"
                md_content += f"![通道 {channel_name}](sensitivity_{channel_name}.png)\n\n"
                dlg.setValue(i + 1)
                dlg.setLabelText(f"报告图: 通道 {i+1}/{self.n_channels}")
                QApplication.processEvents()
            
            md_content += "### 3. 敏感性排序\n\n"
            md_content += f"> **敏感性判断**: 相关性越小(Kb越小)，敏感性越高。\n\n"
            
            if hasattr(self.sensitivity_results[0], 'Ka'):
                md_content += f"| 排名 | 通道 | Ka (频域峰值差) | Kb (相关性系数) |\n"
                md_content += f"|------|------|----------------|----------------|\n"
                for rank, item in enumerate(self.sensitivity_results, 1):
                    md_content += f"| {rank} | {item['channel']} | {item['Ka']:.6f} | {item['Kb']:.6f} |\n"
            else:
                md_content += f"| 排名 | 通道 | Kb (相关性系数) |\n"
                md_content += f"|------|------|----------------|\n"
                for rank, item in enumerate(self.sensitivity_results, 1):
                    md_content += f"| {rank} | {item['channel']} | {item['Kb']:.6f} |\n"
            md_content += "\n"
            
            block = ReportBlock(
                source_tab='通道敏感性分析',
                title=f"方位差异敏感性分析 - {self.exp1_state_mapper.get_state_name()}",
                content_md=md_content,
                images=all_images
            )
            
            REPORT_MANAGER.add_block(block)
            dlg.setValue(dlg.maximum())
            QApplication.processEvents()
            dlg.close()
            QMessageBox.information(self, "成功", 
                f"已添加报告BLOCK到Markdown报告Tab\n标题: {block.title}")
            
        except Exception as e:
            log(f"[Basic/Azimuth] 添加报告BLOCK失败: {e}")
            import traceback
            log(f"[Basic/Azimuth] 堆栈跟踪:\n{traceback.format_exc()}")
            QMessageBox.critical(self, "错误", f"添加报告BLOCK失败:\n{str(e)}")
    
    def generate_report(self):
        try:
            from experiment_state import REPORT_MANAGER
            
            report_dir = REPORT_MANAGER.get_report_dir()
            if not report_dir:
                QMessageBox.warning(self, "提示", "请先在报告Tab设置报告目录")
                return
            
            os.makedirs(report_dir, exist_ok=True)
            
            if QMessageBox.question(
                    self, "确认生成报告",
                    "将刷新 4 张可视化图、保存 PNG 并写入 markdown 报告。\n"
                    "可能需要几秒，期间会显示进度。\n\n是否继续？",
                    QMessageBox.Yes | QMessageBox.No, QMessageBox.Yes) != QMessageBox.Yes:
                return
            dlg = _show_progress(self, "正在生成报告...", 7)
            
            md_content = f"## 方位差异敏感性分析报告\n\n"
            
            md_content += "### 1. 实验状态定义\n\n"
            
            from experiment_state import STATE_REGISTRY
            state_names = []
            
            exp1_state_name = self.exp1_state_mapper.get_state_name()
            bg1_state_name = self.bg1_state_mapper.get_state_name()
            exp2_state_name = self.exp2_state_mapper.get_state_name()
            bg2_state_name = self.bg2_state_mapper.get_state_name()
            
            for name in [exp1_state_name, bg1_state_name, exp2_state_name, bg2_state_name]:
                if name and name not in state_names:
                    state_names.append(name)
            
            md_content += STATE_REGISTRY.to_markdown_table(names=state_names)
            md_content += "\n"
            
            md_content += f"| 参数 | 值 |\n"
            md_content += f"|------|----|\n"
            md_content += f"| 采样率 | {self.fs:.0f} Hz |\n"
            md_content += f"| 通道数 | {self.n_channels} |\n"
            md_content += f"| 时间切片 | {self.slice_start_spin.value():.2f}s - {self.slice_end_spin.value():.2f}s |\n"
            md_content += f"| 背景对消算法 | {self.bg_method_combo.currentText()} |\n"
            md_content += f"| 相关性算法 | {self.corr_method_combo.currentText()} |\n\n"
            
            md_content += "### 2. 可视化结果\n\n"
            
            md_content += "#### 2.1 去背景时域二次切片对比\n\n"
            md_content += f"![时域对比](azimuth_time_viz.png)\n\n"
            if getattr(self, 'display_slice_start', None) is not None:
                _t0, _t1 = self.display_slice_start, self.display_slice_end
            else:
                _s0, _s1 = self.find_secondary_slice()
                _t0 = self.slice_start_spin.value() + _s0 / self.fs
                _t1 = self.slice_start_spin.value() + _s1 / self.fs
            md_content += f"**说明**: 显示各通道去背景实验状态1与状态2的时域信号对比，二次切片范围为 {_fmt_time_range(_t0, _t1)}。\n\n"
            
            md_content += "#### 2.2 去背景频域对比\n\n"
            md_content += f"![频域对比](azimuth_freq_viz.png)\n\n"
            md_content += "**说明**: 显示各通道去背景实验状态1与状态2的频域频谱对比。\n\n"
            
            md_content += "#### 2.3 时域相关性\n\n"
            md_content += f"![时域相关性](azimuth_time_corr.png)\n\n"
            md_content += "**说明**: 各通道去背景实验状态1与状态2的时域散点图，按敏感性(Kb)降序排列。\n\n"
            
            md_content += "#### 2.4 频域相关性\n\n"
            md_content += f"![频域相关性](azimuth_freq_corr.png)\n\n"
            md_content += "**说明**: 各通道去背景实验状态1与状态2的频域散点图，按敏感性(Kb)降序排列。\n\n"
            
            md_content += "### 3. 敏感性排序\n\n"
            md_content += f"> **敏感性判断**: 去背景实验状态1与状态2越不相关(Kb越小)，通道对方位差异越敏感。\n\n"
            md_content += f"| 排名 | 通道 | Kb (相关性系数) |\n"
            md_content += f"|------|------|----------------|\n"
            
            for rank, item in enumerate(self.sensitivity_results, 1):
                md_content += f"| {rank} | {item['channel']} | {item['Kb']:.6f} |\n"
            
            md_content += "\n"
            
            # 先生成/保存图片，再写 md，避免打开 md 时图片还没落盘
            from report_manager import save_figure_to_file
            dlg.setLabelText("正在刷新可视化...")
            dlg.setValue(1)
            QApplication.processEvents()
            try:
                self.visualize_all()
            except Exception as viz_err:
                log(f"[Azimuth] 生成报告前刷新可视化失败: {viz_err}")
            dlg.setValue(2)
            QApplication.processEvents()
            save_figure_to_file(self.time_canvas.figure, os.path.join(report_dir, "azimuth_time_viz.png"))
            dlg.setValue(3)
            QApplication.processEvents()
            save_figure_to_file(self.freq_canvas.figure, os.path.join(report_dir, "azimuth_freq_viz.png"))
            dlg.setValue(4)
            QApplication.processEvents()
            save_figure_to_file(self.time_corr_canvas.figure, os.path.join(report_dir, "azimuth_time_corr.png"))
            dlg.setValue(5)
            QApplication.processEvents()
            save_figure_to_file(self.freq_corr_canvas.figure, os.path.join(report_dir, "azimuth_freq_corr.png"))
            dlg.setValue(6)
            QApplication.processEvents()
            
            report_path = os.path.join(report_dir, "azimuth_diff_sensitivity_report.md")
            with open(report_path, 'w', encoding='utf-8') as f:
                f.write(md_content)
            dlg.setValue(7)
            QApplication.processEvents()
            dlg.close()
            
            QMessageBox.information(self, "完成", f"报告已生成: {report_path}")
            
        except Exception as e:
            try:
                if 'dlg' in locals() and dlg is not None:
                    dlg.close()
            except Exception:
                pass
            log(f"[Azimuth] 生成报告失败: {e}")
            QMessageBox.warning(self, "错误", f"生成报告失败: {e}")


class ChannelSensitivityTab(QWidget):
    """Tab9: 通道敏感性分析"""
    
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setup_ui()
    
    def setup_ui(self):
        main_layout = QVBoxLayout(self)
        
        self.subtabs = QTabWidget()
        
        self.subtab_a = BasicResponseSensitivityTab()
        self.subtabs.addTab(self.subtab_a, "基础响应敏感性分析")
        
        self.subtab_b = AzimuthDiffSensitivityTab()
        self.subtabs.addTab(self.subtab_b, "方位差异敏感性分析")
        
        main_layout.addWidget(self.subtabs)
    
    def refresh_experiment_states(self):
        """从全局注册表刷新实验状态（供主窗口调用）"""
        self.subtab_a.refresh_experiment_states()
        self.subtab_b.refresh_experiment_states()
