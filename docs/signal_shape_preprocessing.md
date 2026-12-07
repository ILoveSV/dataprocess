# 数据形态分析：统一入口

`run.py shape` 是 400 kSa/s 电压记录的前处理检查与六图入口。从项目根目录运行：

```powershell
python run.py shape "D:/Lab/raw/某次实验/record.tdms" --out "D:/Lab/results/本次六图"
python run.py shape "D:/Lab/raw/某次实验" --out "D:/Lab/results/整批六图"
python run.py shape "D:/Lab/results/某次实验/full.csv" --out "D:/Lab/results/用CSV画六图"
python run.py shape "D:/Lab/results/本次六图/001_record.npz" --out "D:/Lab/results/重新出图" --channels 1 8
```

- 原始 TDMS：同一趟原始数据读取中检查文件完整性、时间轴兼容性和连续相同采样值，并累计分窗统计。前两项不通过则不画该文件；连续同值长度随报告保留，不设通用坏道门限、不自动删通道。
- 目录默认每个 TDMS 各自分析，不拼独立记录。只有确认为一条连续采集的早期编号分卷才加 `--merge-volumes`。该模式检查分卷编号、通道与时标连续性，先检查每卷，再按原转换精度导出一份全通道 `merged_full.csv`（电压保留 9 位小数），随后读 CSV 出图。大组导出需额外磁盘空间。
- 完整 CSV：接受当前转换约定的 `time,channel1,channel2,...`，检查零起点的时间列和有限电压，不能补做原 TDMS 的完整性检查。
- 缓存：本入口导出的 NPZ 可直接重画，报告保留原始出处和先前的质检状态；旧缓存可显式指定 `--cache-kind battery`、`tank` 或 `archive`，不把旧缓存复用标记为重跑原始质检。

所有输入都统一到每通道独立的 0.1 s 非重叠完整窗；窗口跨读盘块延续，末尾不足一窗不补零。前五图用各窗均值相对中位数的偏移，第六图用对窗内样本去本窗均值后的全带 RMS。每个面板自动缩放，不删除极端点。顺序图和 RMS 使用全记录时间轴，图上点位为窗中心。

输出目录必须是新目录，包含 `index.html`、`report.json`、每份记录的分窗 NPZ，以及每页最多四个通道的 PNG。`--channels` 只控制画哪些通道，不从原始质检中省略通道。

分窗和读取适配由 `scripts/shape_preprocess.py` 负责；三项质检沿用 `scripts/tdms_preflight.py`；`scripts/shape_plots.py` 统一六图画法。已接入的旧图册脚本继续提供实验分组、标题与排版，不再各写一套分窗逻辑。旧的 `src/plots/nist_4plot.py` 属于另一条按组诊断流程，包含抽点和指标注释，不作为此处完整窗六图的后端。本入口不改动旧 `run.py preprocess` 的转换、频谱或目标识别流程。
