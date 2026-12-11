# main_threshold：阈值法主流程

阈值法提取相位起点 → 截取 1 s → 相干解调 / 星座图。

**完整方法说明见 [`数据处理方法.md`](数据处理方法.md)**（信号模型、公式、参数、误差来源）。
**已知问题见 [`issues.md`](issues.md)**（星座长弧 / 相位漂移的原因与配图）。

## 目录

```
main_threshold/
├── threshold_start.py          阈值法找相位起点（每个周期第一个 |Ib| > thr 的点）
├── segments_threshold.py       提取起点后 1 s 的原始波形
├── coherent_constellation.py   1 s 信号相干解调 + 盲对齐星座
├── frequency_check.py          盲频率测试（滑动 γ(t) 斜率）
├── drift_correct.py            线性相位漂移修正 + 修正前后对比
├── verify_glrt.py              正弦拟合 / GLRT（fit_sine 等）
├── verify_edges_prior.py       星座序列表（std/alt）
├── find_edges_block.py         块差分（verify_edges_prior 依赖）
├── extract_templates.py        一维 k-means / 星座表
├── extract_valid_symbols.py    extract_templates 依赖
├── data/                       已去直流的数据
│   ├── rotate_with_bias_dc.csv       std 表（默认）
│   └── rotate_with_180_bias_dc.csv   180 / alt 表
└── plots/                      输出图
```

## 运行

数据路径相对脚本目录解析，可在任意目录运行：

```bash
# 阈值起点
python main_threshold/threshold_start.py --sequence alt

# 起点后 1 s 波形
python main_threshold/segments_threshold.py --save-csv

# 相干解调星座（默认 std 数据；盲对齐，不用序列）
python main_threshold/coherent_constellation.py

# 180 数据
python main_threshold/coherent_constellation.py \
    main_threshold/data/rotate_with_180_bias_dc.csv

# 盲频率测试
python main_threshold/frequency_check.py
python main_threshold/frequency_check.py \
    main_threshold/data/rotate_with_bias_dc.csv

# 线性漂移修正 + 修正前后星座对比
python main_threshold/drift_correct.py --save-csv
```

## 关键参数

| 参数 | 默认 | 说明 |
| --- | --- | --- |
| `--thr` | 0.05 V | 过阈阈值 |
| `--guard-ms` | 30 ms | 跳过周期边界的回落瞬态 |
| `--run` | 1 | 连续过阈点数 |
| `--win-ms` | 1000 ms | 相干积分 / 截取长度 |
| `--no-align` | 关 | 显示未对齐的原始 I/Q |
| `--window` | 25 | 频率测试的滑动窗口符号数 |

## 图形格式（IEEE）

所有图按 `CLAUDE.md` 的 IEEE 规范输出；`ieee_style.py` 提供统一 rcParams
与保存函数。`coherent_constellation.py` 输出：

- `plots/<名>_coh_const.png`：600 dpi，单栏宽 3.5 in

## 频率测试（frequency_check.py）

- **不使用已知序列**，只用波形和标准 16-QAM 网格；
- 对每个 1 s 段拟合 I/Q，取 `z = I − jQ` 的共轭（把 sin 载波的镜像变成旋转）；
- 全局网格搜索盲旋转 `γ0`，再用滑动窗口跟踪 `γ(t)`；
- `γ(t)` 的斜率 = −2π·Δf，`f = f_rot + Δf`；
- 输出 `plots/<名>_freq_check.png`、`data/<名>_freq_check.csv`。

当前数据：180 → **1.000114 Hz**（漂移 −18.1°）；std → **1.000137 Hz**（−21.7°）。

## 当前结果

`data/rotate_with_180_bias_dc.csv`（247 个符号，盲对齐）：

- 相位误差：中位 **+0.8°**、std **7.4°**，≤10° **81%**；
- 16 类各约 15~16 个；幅度 0.145 / 0.368 / 0.492。

`data/rotate_with_bias_dc.csv`（247 个符号，盲对齐）：

- 相位误差：中位 **+0.3°**、std **10.8°**，≤10° **85%**；
- 幅度 0.144 / 0.348 / 0.485。

alt 表的“折相位 + 负幅度”在复平面上是同一个标准 QAM 点，因此不需要
已知序列；盲对齐直接对标准 16-QAM 网格搜索全局旋转（90° 对称，取
[0°, 90°) 内最优）。剩余展宽主要来自内圈小幅度符号的阈值过零延迟抖动。
