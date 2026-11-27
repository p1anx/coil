# 阈值法相位起点（新想法验证）

> 阈值法主代码已移到 `../main_threshold/`（threshold_start、segments_threshold、
> coherent_constellation 及依赖）。本文件夹保留数据、旧链路脚本和输出图。

读取**已去直流**的数据，在每个 2 s 周期内从 `--guard-ms` 之后开始找：

> 第一个 `|Ib| > thr` 的点 = 该周期的相位起始点

再换算成 `t_ratio = 起点索引 / (send_ms × fs / 1000)`，与 12 个标准相位比较。

## 运行

从 `waveform_20261123/` 目录运行（脚本默认路径已按此设置）：

```bash
cd waveform_20261123

# 阈值起点检测
python test_threshold_20261126/threshold_start.py
python test_threshold_20261126/threshold_start.py --sequence alt --save-csv

# 阈值法星座图
python test_threshold_20261126/constellation_threshold.py --sequence alt --save-csv
python test_threshold_20261126/constellation_threshold.py --compensate   # 去掉整体相位偏移

# 提取相位起点后 1 s 的原始波形
python test_threshold_20261126/segments_threshold.py --save-csv

# 调参
python test_threshold_20261126/threshold_start.py --thr 0.08 --guard-ms 40
```

输出：

- `plots/<名>_thr_starts.png`：全信号 + 起点标记
- `plots/<名>_thr_zoom.png`：前 6 个周期局部（阈值线、guard 阴影、起点）
- `plots/<名>_thr_dist.png`：t_ratio 分布 + 与最近标准相位的距离
- `data/<名>_thr_start.csv`：每周期起点（`--save-csv`）

## 关键参数

| 参数 | 默认 | 说明 |
| --- | --- | --- |
| `--thr` | 0.05 V | 过阈阈值；要高于 gap 残余，低于最小幅度档 |
| `--guard-ms` | 30 ms | 跳过周期边界的回落瞬态（本数据约 10~25 ms） |
| `--run` | 1 | 连续过阈点数；加大可抑制孤立噪声 |
| `--signed` | 关 | 用 `y > thr` 代替 `|y| > thr` |
| `--phi0` | 0 | 周期起点（采样点） |

## 当前数据结果（rotate_with_180_bias_dc.csv）

`thr=0.05 V, guard=30 ms, run=1`：

- 247/247 个周期都检出起点；
- 距最近标准相位：中位数 **13.2 ms**，≤20 ms **92%**，≤30 ms **98%**；
- 与 alt 序列（偏移 6）匹配 **227/247 = 91.9%**。

## 阈值法星座图（constellation_threshold.py）

- 从阈值起点截取 1 s 做正弦拟合，幅度 `A = √(a²+b²)`；
- 相位 `θ = 2π × t_ratio`；
- 星座点 `(I, Q) = A·(cos θ, sin θ)`，同时画极坐标 `(θ, A)`；
- **默认展开 alt 的折叠相位**：给 `--sequence alt` 时，用已知序列判断
  哪些符号原本在 0.5~1 周期，把这些符号的相位 +0.5；幅度保持测量正值，
  不使用负幅度。因此画的是**原始 16-QAM**（全相位、16 簇）。
- `--no-unfold` 可恢复折叠视图（8 簇）；`--table alt` 用于折叠视图的理想点。
- 输出：`plots/<名>_thr_const.png`、`plots/<名>_thr_const_err.png`、
  `data/<名>_thr_const.csv`（含 `t_ratio`、`t_ratio_orig`、`folded`）。

本数据（thr=0.05, guard=30 ms, win=1000 ms, `--sequence alt`）：

- 247 个点，其中 123 个折叠符号被展开到原始相位；
- 16 个原始星座类各约 15~16 个（少量检测错误落在相邻类）；
- 相位误差中位 **+4.7°**、std **3.1°**；
- `--compensate` 去掉整体 +4.7° 旋转后，误差中位 0°、std 3.1°；
- 幅度中心 0.145 / 0.368 / 0.492，比例 1 : 2.54 : 3.39（理想 1 : 2.236 : 3）。

注意：展开依赖已知发送序列（用来判断哪些符号被折叠）。没有 `--sequence alt`
时，单靠“时间 + |幅度|”无法区分成对的正/负幅度符号，只能画 8 簇。

## 起点后 1 s 原始波形（segments_threshold.py）

- 从每个周期的阈值起点截取 `--win-ms`（默认 1000 ms）；
- 输出：
  - `plots/<名>_seg_stack.png`：所有段堆叠（纵轴 = 符号序号）
  - `plots/<名>_seg_overlay.png`：所有段叠加 + 均值
  - `plots/<名>_seg_first.png`：前 `--first` 段逐条（标题含起点/幅度）
  - `data/<名>_segments.csv`：每段一行（`--save-csv`）

本数据：247 段 × 500 点；幅度 0.147 / 0.367 / 0.487（内 / 中 / 外）。
各符号起点不同，载波初相不同，跨段均值会互相抵消（接近 0），
看单段或堆叠图更直观。

## 相干解调星座（coherent_constellation.py）

- 用同一阈值起点截取 1 s；
- 以段起点为 `n = 0` 做最小二乘拟合 `y ≈ c + a·cos(ωn) + b·sin(ωn)`，
  得到相干分量 `I = a`、`Q = b`、幅度 `A = √(I²+Q²)`；
- 载波是 sin、拟合是 a·cos+b·sin 时，拟合相位满足
  `φ = C − 2π·t_ratio`。先估计常数 `C`，再反解 `θ = C − φ`，
  对齐到理想 16-QAM；
- 负幅度符号会自然表现为 π 相位，所以**不用展开也能区分 16 类**；
  已知序列只用来估计常数 C。

本数据（thr=0.05, guard=30 ms, win=1000 ms）：

- 247 个符号，幅度 0.145 / 0.368 / 0.492；
- 相位误差中位 **+5.5°**、std **7.5°**，≤10° 69%；
- 16 类各约 15~16 个。

剩余展宽来自“阈值起点相对真实台阶的延迟”随载波相位/幅度变化。
若需要更紧的星座，应改用更精确的台阶定位（块差分/GLRT）作为相干窗起点。

## 观察到的两个误差来源

1. **gap 里仍有残余 1 Hz**（剩磁/偏置抵消后的残差，幅度可达 ~0.1）。
   小幅度符号可能在真正的台阶之前就过阈，起点会偏早（例如周期 0 提前约 35 ms）。
2. **台阶处载波恰好接近 0**：幅度跳变后信号要等载波爬升才能过阈，
   起点会偏晚，最多约 1/4 个载波周期（250 ms）。

如果这个想法要继续，建议阈值只用于“粗定位”，再用跳变/包络做精定位；
或者把 `--run` 调大、阈值调高来避开 gap 残余，但会漏掉内圈小幅度符号。
