# data_20261125 数据处理（按 gap 段去直流）

针对 `data_20261125` 采集的数据：先按每个周期的 gap 段估计并扣除直流，
再跑原有的分段 / GLRT / 相干解调链路。`rotate_with_180_bias.csv` 为示例。

## 目录

```
delivery_20261125/
├── remove_dc_gap.py      按 gap 段去直流（新增，先跑这个）
├── dc_gap.py             gap 直流估计/扣除的公共函数
├── plot_periods.py       2 s 分段原始波形
├── plot_post_step.py     台阶后波形提取
├── verify_glrt.py        GLRT 相位检测
├── constellation_from_1s.py  1 s 相干解调 + 星座
├── compare_freq_correction.py 频率修正前后对比
├── 其他依赖脚本...
├── data/                 原始 CSV + 去直流后的 CSV
└── plots/                输出图
```

## 快速开始

```bash
cd delivery_20261125

# 1) 去 gap 直流：生成 data/rotate_with_180_bias_dc.csv
python remove_dc_gap.py data/rotate_with_180_bias.csv

# 2) 分段原始波形（cleaned 数据已无直流，用 --dc none）
python plot_periods.py data/rotate_with_180_bias_dc.csv --dc none

# 3) GLRT 相位检测（载波强制 1 Hz）
python verify_glrt.py data/rotate_with_180_bias_dc.csv --f-rot 1.0

# 4) 1 s 相干解调 + 星座
python constellation_from_1s.py data/rotate_with_180_bias_dc.csv --f-rot 1.0
```

其他 CSV 同理，把文件名换掉即可（先跑 `remove_dc_gap.py`）。

## 去直流说明

- 每个 2 s 周期开头是幅度为 0 的 gap；默认取每周期 **[20, 45) ms** 的中位数
  作为该周期的 gap 直流。
- 20 ms 起点：避开周期边界的切换瞬态（数据前几个采样点有从上一幅度
  回落的过渡）。
- 45 ms 终点：早于标准星座最早相位 `0.0512 × 1000 ms ≈ 51 ms`。
- `--mode global`（默认）：所有周期减同一个全局中位数，波形连续、不引入台阶。
- `--mode per-period`：每个周期减自己的 gap 直流。
- `--mode interp`：把各周期直流线性插值到每个采样点。
- 输出：`data/<输入名>_dc.csv`。
- 检查图：
  - `plots/<名>_dc_full.png`：全量前后对比
  - `plots/<名>_dc_periods.png`：每周期 gap 直流 + 直方图
  - `plots/<名>_dc_zoom.png`：第一个周期局部，标出 gap 估计窗

示例数据的结果：gap 直流中位数 **+1.38335**（std 0.0040，无离群周期），
去直流后范围 `[-0.594, +0.562]`。

## 数据参数

- 采样率 500 Hz，周期 2000 ms，采集从周期起点附近开始。
- 脚本默认自动估计 `phi0`；本数据自动值约为 7 点（14 ms），这是发送时序的
  细对齐，建议保持自动（强制 `--phi0 0` 会让 GLRT 匹配率从 100% 降到 92%）。
- 载波 1 Hz；FFT 在 0.9375 / 1.0625 Hz 有幅度调制边带，自动估频容易落到
  边带上，建议显式加 `--f-rot 1.0`。
- 可用 `--sequence alt` 对照 alt 星座序列：本数据在自动 phi0 下匹配 247/247。
- 本文件夹只处理采集数据，不涉及固件偏置设置（当前固件偏置为 -0.16 V）。

## 依赖

Python 3 + numpy / pandas / matplotlib / scipy
