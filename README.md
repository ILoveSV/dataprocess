# DataProcess

水下弱电目标研究的数据处理、实验归因、理论计算、COMSOL 建模与因果响应监测仓库。

**当前进展与论文基线先看 [PROJECT_STATE.md](PROJECT_STATE.md)，理论与仿真入口见 [research/README.md](research/README.md)，最新跨实验证据见 [analysis/README.md](analysis/README.md)。** 历史报告按日期保留，不代表旧结论仍有效。设备运行状态识别不等于水流/舰艇目标检出，虚拟接收量计算不等于探测器绝对灵敏度标定。

## 项目导航

| 内容 | 位置 | 使用方式 |
|---|---|---|
| 当前进展、证据边界与优先级 | [PROJECT_STATE.md](PROJECT_STATE.md) | 统一总入口（截至 2026-12-07） |
| 论文大纲与正文工程 | [论文终稿](thesis/论文终稿) | [新版大纲 PDF](thesis/论文终稿/build/outline.pdf) · [正文 PDF](thesis/论文终稿/build/main.pdf) · [七章大改计划](deliverables/论文大改计划_依据中期汇报_20261203.txt) |
| 研究文档、评审与仓库治理 | [docs](docs/README.md) | 当前主线、性能审计与 [债务清理方案](docs/repository/仓库整理与债务清理方案_20261207.md) |
| 文献、理论计算与 COMSOL 仿真 | [research](research/README.md) | 源模型、互易映射与 [虚拟接收球仿真](research/simulation/projects/receiver_response_v1/README.md) |
| 按日期实验批次与实时监测台 | [experiments](experiments/README.md) | 批次实验报告与 [V0.5 实时响应监测](experiments/realtime_response/README.md) |
| 跨实验分析与模型验证证据 | [analysis](analysis/README.md) | M/A/W 背景审计、TC 输出模型、空白抵消、多工况回放与 12 月新扫描 |
| 数据处理基础模块 | [src](src) | 核心 I/O、特征、流水线与可视化模块 |
| 桌面 GUI 分析工具 | [signal_processor_app](signal_processor_app/README.md) | 交互式波形分析、批处理与报告导出应用 |
| 分批分析、建模与打包脚本 | [scripts](scripts/README.md) | 按主题导航（约 300 个脚本），不自动全量执行 |
| 单元测试与前端回放验证 | [tests](tests) | 含实时分支、M/A/W、理论核验与 Playwright 界面测试 |
| 汇报、评审与现场交付包 | [deliverables](deliverables/README.md) | 中期逐节评审、PPT 与 SyncDAQ 现场包（大文件仅留本地） |
| 冻结历史与快照 | [archive](archive/README.md) | 追溯用，不作为当前结论入口 |
| 本机缓存、日志和依赖 | [local](local/README.md) | 不纳入 Git，不作为研究证据 |

## 环境与常用检查

建议 Python 3.10+。`requirements.txt` 列出基础分析与测试依赖，`requirements-research.txt` 为可选研究/文档依赖；实时监测台的现场精简依赖见 `experiments/realtime_response/field_requirements.txt`。COMSOL、FFmpeg 与 LaTeX 按对应任务单独配置。

```powershell
python -m pip install -r requirements.txt
python -m pytest tests -q
python tools/repository_audit.py
```

无需原始 TDMS 的轻量理论/识别核验示例：

```powershell
python -m pytest -q tests/test_realtime_response_spectral.py tests/test_realtime_response_morphology.py tests/test_realtime_response_maw.py
python -m unittest tests.test_source_constraints_20260928 tests.test_chain_audit_20260928 tests.test_background_field_reference_20260927 -q
```

启动本机 TDMS 因果回放与 M/A/W 监测台（详见 [experiments/realtime_response/README.md](experiments/realtime_response/README.md)）：

```powershell
python -B -X utf8 -m experiments.realtime_response.dashboard
```

读取原始 TDMS 前请检查 `config/` 及目标脚本中的本机路径、通道和工况定义；不要直接启动 `run.py` 代替上述检查。

## Git 与数据边界

- Git 保存代码、研究报告、精简结果表/图、参数和来源说明，不是原始实验数据备份。
- 原始采集文件、音视频、大型数组、求解后的 MPH、Office 原稿、打包 ZIP 与临时目录（`local/`、`tmp/`、`output/`）默认不纳入 Git。
- `.gitignore` 不会删除本地文件；历史已被追踪的临时文件需按 [仓库整理与债务清理方案](docs/repository/仓库整理与债务清理方案_20261207.md) 显式退追踪后再提交。
- AI/自动化工具操作边界见 [AGENT.md](AGENT.md)。
