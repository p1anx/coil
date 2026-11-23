# 线圈磁场波形数据说明

本目录存放线圈/电磁铁的磁场波形采集数据（CSV），以及用于绘制这些数据的 Python 脚本。

## 数据文件

| 文件 | 磁场来源 | 测试条件 | 说明 |
|---|---|---|---|
| `vofa+_coil_1v.csv` | 大线圈 | 线圈电流 1 A | 大线圈在 1 A 下测得的磁场 |
| `vofa+_coil_raw0.csv` | 大线圈（raw） | 待确认 | 未处理的原始采集，幅值 2.740 |
| `vofa+_coil_5v.csv` | 电磁铁 | 电磁铁电流 0.1 A | 电磁铁在 0.1 A 下测得的磁场 |
| `vofa+_slip_ring.csv` | 线圈+滑环 | 线圈电流 1 A，与大线圈同一套设备、同一激励 | 线圈经滑环传输后采集的磁场波形 |
| `vofa+_slip_ring_short.csv` | 线圈+滑环（接线较短） | 待确认 | 滑环接线缩短后的采集（不是短接） |

> 注意：文件名里的 `1v` / `5v` 是采集时的标记，与表中的测试电流（1 A / 0.1 A）不是同一量，
> 不要按文件名去换算电流。大线圈与电磁铁两组数据的磁场源和激励电流都不同，
> 幅值不能直接按电流比例对比。
>
> 滑环数据（`vofa+_slip_ring.csv`）与大线圈（`vofa+_coil_1v.csv`）是**同一套设备、同一激励**，
> 这两路之间的幅值可以直接对比（见[幅度分析](#幅度分析)）。

目录中其余 CSV（`0.8a.csv`、`square_wave_field.csv`、`square_wave_field_10v.csv`、`vofa+.csv`）
为其他工况的采集记录，条件说明待补充。

## 数据格式

- 纯文本 CSV，首行为列名 `Ia,Ib,Id`，之后每行一个采样点
- 每个文件 50000 个采样点，**没有时间列**；采集采样率 **500 Hz**（即 2 ms/点，全长 100 s）
- 未标注单位；横轴默认为采样点序号，脚本传 `--fs 500` 可换算成秒

## 数据有效性

各文件开头都有一段不变化的直线采集，分析时应去掉：

| 文件 | 无效段 | 说明 |
|---|---|---|
| `vofa+_coil_1v.csv` | 前 245 点 | 记录从高电平中途开始，约 0.25 个周期未进入完整方波 |
| `vofa+_coil_5v.csv` | 前 3311 点 | 激励开始前的恒定采集，约 3.3 个周期 |
| `vofa+_slip_ring.csv` | 前 330 点 | 记录从高电平中途开始，约 0.33 个周期 |
| `vofa+_slip_ring_short.csv` | 前 209 点 | 记录从边沿附近开始，约 0.21 个周期 |

去掉后，各路 Ib 都是周期 1001 点、占空比约 49.6% 的方波，并且相位对齐
（高/低电平取平台中位数）：

| 文件 | 高电平 | 低电平 | 幅值 |
|---|---|---|---|
| `vofa+_coil_1v.csv` | 1.269 | −1.389 | 2.658 |
| `vofa+_coil_5v.csv` | 1.545 | 1.434 | 0.111 |
| `vofa+_slip_ring.csv` | 1.528 | 0.589 | 0.938 |
| `vofa+_slip_ring_short.csv` | 2.249 | 1.604 | 0.645 |

## 噪声分析

由 `noise_analysis.py` 生成，默认分析 `vofa+_coil_1v.csv`（线圈）与 `vofa+_slip_ring.csv`（线圈+滑环）：

```bash
python3 noise_analysis.py
python3 noise_analysis.py a.csv b.csv --label-a 线圈 --label-b 线圈+滑环
```

采样率按 500 Hz 处理（`--fs` 可改）。

方法：

1. 去掉开头无效直线段；
2. 用中值滤波后的电平切出高/低平台，边沿 ±40 点不计入统计；
3. 每个平台用 Welch 谱在纹波基频各次谐波处积分得到纹波功率，总方差减去纹波功率即为宽带噪声。

结果（Ib）：

| 文件 | 平台 | 电平 | σ_total | σ_纹波 | σ_宽带 | 纹波频率 | 纹波周期 |
|---|---|---|---|---|---|---|---|
| `vofa+_coil_1v.csv` | 高 | 1.269 | 0.0116 | 0.0082 | 0.0082 | 33.0 Hz | 30.3 ms |
| `vofa+_coil_1v.csv` | 低 | −1.393 | 0.1046 | 0.0870 | 0.0581 | 33.0 Hz | 30.3 ms |
| `vofa+_slip_ring.csv` | 高 | 1.528 | 0.0117 | 0.0093 | 0.0071 | 33.9 Hz | 29.5 ms |
| `vofa+_slip_ring.csv` | 低 | 0.589 | 0.1062 | 0.0919 | 0.0532 | 33.9 Hz | 29.5 ms |

| 文件 | 方波幅值 | SNR（含纹波） | SNR（仅宽带） |
|---|---|---|---|
| `vofa+_coil_1v.csv` | 2.662 | 22.0 dB | 27.1 dB |
| `vofa+_slip_ring.csv` | 0.939 | 12.9 dB | 18.8 dB |

要点：两路噪声总量几乎相同（高电平 0.0116 / 0.0117，低电平 0.1046 / 0.1062），
滑环没有明显增加噪声；低电平平台噪声约为高电平的 9 倍，主要成分是约 33 Hz 的周期纹波
（谐波在 66 / 100 / 133 / 167 Hz）。

两路为同一套设备、同一激励，所以 SNR 的差别（22.0 → 12.9 dB）就是幅值衰减造成的：
滑环把信号衰减了约 9 dB（见[幅度分析](#幅度分析)），噪声不变，
因此信噪比也正好下降约 9 dB —— 滑环是**衰减**了信号，而不是引入了噪声。

![噪声分析](plots/noise_analysis_vofa+_coil_1v_vs_vofa+_slip_ring.png)

## 幅度分析

由 `amplitude_analysis.py` 生成，默认分析 `vofa+_coil_1v.csv`（线圈）与 `vofa+_slip_ring.csv`（线圈+滑环）：

```bash
python3 amplitude_analysis.py
python3 amplitude_analysis.py a.csv b.csv --fs 500 --label-a 线圈 --label-b 线圈+滑环
```

终端会同时打印两路的幅值比与衰减 —— 只有同一套设备、同一激励时，这个比值才代表该通路的衰减。

方法：

1. 去掉开头无效直线段；用中值滤波（31 点）后的电平切出高/低平台，边沿 ±40 点不计；
2. 每个方波周期测一次幅值 = 高平台中位数 − 低平台中位数，得到幅值随时间的序列（每路 48 个周期）；
3. 统计幅值的均值、标准差、变异系数 CV、极值，并用线性拟合给出漂移（%/min）；
   交流有效值 AC RMS 是去直流后整段信号的有效值。

图分三栏：每周期幅值随时间、高/低平台电平随时间、幅值相对各自均值的偏差分布。

结果（Ib）：

| 文件 | 幅值均值 | 标准差 | CV | 最小 / 最大 | 漂移 | AC RMS |
|---|---|---|---|---|---|---|
| `vofa+_coil_1v.csv` | 2.663 | 0.0031 | 0.12% | 2.657 / 2.669 | +0.03 %/min | 1.326 |
| `vofa+_slip_ring.csv` | 0.940 | 0.0146 | 1.55% | 0.916 / 0.969 | +3.01 %/min | 0.476 |

滑环相对线圈（同一套设备、同一激励）：**幅值比 0.353，衰减 64.7%（−9.0 dB）**。

要点：

- 线圈（`vofa+_coil_1v.csv`）幅值非常稳定：CV 只有 0.12%，全程几乎没有趋势。
- **滑环衰减 64.7%**。两路为同一套设备、同一激励，幅值可直接对比：滑环使方波幅值
  从 2.663 降到 0.940，比值 0.353，约 **−9.0 dB**；逐周期比值为 0.345–0.364，
  即衰减 63.6%–65.5%。AC RMS 也从 1.326 降到 0.476（比值 0.359），与幅值衰减一致。
- 滑环路的幅值**随时间缓慢上升**（即衰减略微变小）：从约 0.92 升到约 0.97（最大值 0.969），
  100 s 内增大约 5%，线性漂移约 +3 %/min；前半段幅值比 0.349，后半段升到 0.358。
- 这个漂移来自**低电平平台下滑**（0.618 → 0.559，中栏的虚线），高电平平台基本不变
  （1.536 → 1.529），所以是偏置漂移而不是增益漂移；可能是发热、供电或滑环接触电阻变化，
  需要逐次采集确认。
- 右图的偏差分布中，线圈集中在 ±0.3% 以内，滑环散布在 ±3% 左右。
  去掉线性趋势后，滑环的周期到周期抖动只有 0.58%（CV），约 87% 的幅值波动来自上面的漂移。

![幅度分析](plots/amplitude_vofa+_coil_1v_vs_vofa+_slip_ring.png)

### 滑环 vs 滑环（接线较短）

```bash
python3 amplitude_analysis.py vofa+_slip_ring.csv vofa+_slip_ring_short.csv --label-a 滑环 --label-b "滑环（接线较短）"
```

| 数据 | 幅值均值 | CV | 漂移 | AC RMS | 相对线圈 | 相对滑环 |
|---|---|---|---|---|---|---|
| 线圈 `vofa+_coil_1v.csv` | 2.663 | 0.12% | +0.03 %/min | 1.326 | 100% | — |
| 滑环 `vofa+_slip_ring.csv` | 0.940 | 1.55% | +3.01 %/min | 0.476 | 35.3%（−64.7%） | 100% |
| 滑环（接线较短）`vofa+_slip_ring_short.csv` | 0.645 | 0.58% | +0.28 %/min | 0.333 | 24.2%（−75.8%） | 68.6%（−31.4%） |

要点：

- 接线缩短后幅值从 0.940 降到 **0.645**，**低 31.4%**（−3.3 dB）；逐周期比值 0.667–0.703。
  说明引线长度会直接影响测量结果 —— 引线是测量回路的一部分，缩短后回路包围的面积变小，
  测到的信号随之变小；而平台噪声水平没变，所以 SNR 从 12.9 dB 降到 9.7 dB。
- 接线较短那路的幅值稳定性更好：CV 0.58%（长接线 1.55%），漂移 +0.28 %/min（长接线 +3.01 %/min）；
  长接线那路的低电平平台随时间下滑（0.618 → 0.559），在接线较短的数据里基本消失
  （1.611 → 1.603，高电平 2.248 不变）。
- 两路平台噪声几乎相同（高电平 σ ≈ 0.0117，低电平 σ ≈ 0.105），差异全在幅值上；
  三路（线圈 / 滑环 / 接线较短的滑环）的 SNR 依次为 22.0 / 12.9 / 9.7 dB。
- 两路的直流基线差别较大（高/低电平 1.528/0.589 与 2.249/1.604），幅值取高、低电平之差，不受影响。
- 接线较短的那次采集，激励条件尚未记录，对比时请先确认与滑环那次一致。

![滑环 vs 滑环（接线较短）](plots/amplitude_vofa+_slip_ring_vs_vofa+_slip_ring_short.png)

两路原始波形叠在一起（去头、各自去直流；左为全程，右为 2–6 s 局部放大）：

```bash
python3 plot_ib_compare.py vofa+_slip_ring.csv vofa+_slip_ring_short.csv \
    --scale-b 1 --label-a 滑环 --label-b "滑环（接线较短）" --fs 500 --zoom 4
```

![滑环 vs 滑环（接线较短）波形](plots/ib_compare_aligned_vofa+_slip_ring_vs_vofa+_slip_ring_short_zoom.png)

不去直流、保留原始电平的版本（加 `--no-demean`）：

```bash
python3 plot_ib_compare.py vofa+_slip_ring.csv vofa+_slip_ring_short.csv \
    --scale-b 1 --label-a 滑环 --label-b "滑环（接线较短）" --fs 500 --zoom 4 --no-demean
```

![滑环 vs 滑环（接线较短）原始电平](plots/ib_compare_raw_vofa+_slip_ring_vs_vofa+_slip_ring_short_zoom.png)

## 阶跃响应时间

由 `step_response.py` 生成，默认测量 `vofa+_coil_1v.csv`（线圈）与 `vofa+_slip_ring.csv`（线圈+滑环）：

```bash
python3 step_response.py
python3 step_response.py a.csv b.csv --fs 500 --label-a 线圈 --label-b 线圈+滑环
```

方法：

1. 去掉开头无效直线段；用中值滤波（31 点）后的电平找到每个边沿的位置和方向；
2. 平台电平取该平台的中位数（用分位数会被纹波带偏）；
3. 以边沿为中心取前后各 20 / 45 点，按平台电平归一化到 0–1（下降沿翻转成 0→1），
   再把全部 50 / 49 个边沿逐点平均 —— 纹波与方波边沿不同步，平均后基本抵消；
4. 在平均轮廓上线性插值求 10% / 90% 穿越时刻，两者之差为响应时间；300 次 bootstrap 给不确定度。

结果（Ib，10–90%）：

| 文件 | 上升 | 下降 | 上升 t10 / t90 | 下降 t10 / t90 | bootstrap σ（上升 / 下降） |
|---|---|---|---|---|---|
| `vofa+_coil_1v.csv` | **14.2 ms** | **14.4 ms** | −2.6 / 11.6 ms | −3.2 / 11.2 ms | 0.09 / 0.40 ms |
| `vofa+_slip_ring.csv` | **5.8 ms** | **5.3 ms** | −0.4 / 5.3 ms | −1.4 / 4.0 ms | 0.21 / 0.26 ms |

时刻均相对检测到的边沿位置，负值表示在边沿之前就已开始变化。

要点：

- 线圈（`vofa+_coil_1v.csv`）的边沿较慢：边沿后 0 → 4 ms 升到约 66%，之后是较长的尾巴，
  约 12 ms 才到 90%，上/下降基本对称（14.2 / 14.4 ms）。
- 线圈+滑环（`vofa+_slip_ring.csv`）快得多（5.8 / 5.3 ms）。但采样率只有 500 Hz
  （2 ms/点），它的边沿只跨了约 3 个采样点，已经接近采样分辨率的极限；
  真实边沿可能更快，这里的数值应理解为「约 5–6 ms、误差量级 1–2 ms」。
- 两路都用同一套方法，所以相对比较是有意义的；绝对值受采样率限制。
- bootstrap 标准差只反映边沿之间的随机一致性（平均后很小），不包含 2 ms 采样间隔带来的系统误差。

![阶跃响应](plots/step_response_vofa+_coil_1v_vs_vofa+_slip_ring.png)

## 绘图

### 每个文件单独出图

由 `plot_csv_waveforms.py` 生成，每个 CSV 一张，输出到 `plots/`：

```bash
python3 plot_csv_waveforms.py . --fs 500 --ylabel "Magnetic field"
```

### 两个文件的 Ib 对比图

由 `plot_ib_compare.py` 生成，每张图对应一条命令：

| 图片 | 命令 |
|---|---|
| `plots/ib_compare_aligned_vofa+_coil_1v_vs_vofa+_coil_5v.png` | `python3 plot_ib_compare.py` |
| `plots/ib_compare_aligned_vofa+_coil_1v_vs_vofa+_slip_ring.png` | `python3 plot_ib_compare.py vofa+_coil_1v.csv vofa+_slip_ring.csv --scale-b 1 --label-a 线圈 --label-b 线圈+滑环` |
| `plots/ib_compare_aligned_vofa+_slip_ring_vs_vofa+_slip_ring_short_zoom.png` | `python3 plot_ib_compare.py vofa+_slip_ring.csv vofa+_slip_ring_short.csv --scale-b 1 --label-a 滑环 --label-b "滑环（接线较短）" --fs 500 --zoom 4` |
| `plots/ib_compare_raw_vofa+_slip_ring_vs_vofa+_slip_ring_short_zoom.png` | `python3 plot_ib_compare.py vofa+_slip_ring.csv vofa+_slip_ring_short.csv --scale-b 1 --label-a 滑环 --label-b "滑环（接线较短）" --fs 500 --zoom 4 --no-demean` |
| `plots/ib_compare_raw_vofa+_coil_1v_vs_vofa+_slip_ring_zoom.png` | `python3 plot_ib_compare.py vofa+_coil_1v.csv vofa+_slip_ring.csv --scale-b 1 --label-a 线圈 --label-b 滑环 --fs 500 --zoom 4 --no-demean` |
| `plots/ib_compare_raw_vofa+_coil_raw0_vs_vofa+_coil_1v_zoom.png` | `python3 plot_ib_compare.py vofa+_coil_raw0.csv vofa+_coil_1v.csv --scale-b 1 --label-a raw --label-b 1v --fs 500 --zoom 4 --no-demean` |
| `plots/ib_compare_raw_vofa+_coil_raw0_vs_vofa+_coil_1v_zoom_edgealigned.png` | 上一条加 `--align-edge`（按上升沿对齐） |

**线圈 vs 电磁铁**

![线圈 vs 电磁铁](plots/ib_compare_aligned_vofa+_coil_1v_vs_vofa+_coil_5v.png)

**线圈 vs 滑环**

![线圈 vs 滑环](plots/ib_compare_aligned_vofa+_coil_1v_vs_vofa+_slip_ring.png)

**线圈 vs 滑环（原始电平，不去直流）**

![线圈 vs 滑环 原始电平](plots/ib_compare_raw_vofa+_coil_1v_vs_vofa+_slip_ring_zoom.png)

**raw vs 1v（原始电平）**

`vofa+_coil_raw0.csv`（raw）与 `vofa+_coil_1v.csv`（1v）幅值 2.740 / 2.663，1v 低 2.8%。
两次采集的起点相位不同，按样本序号直接叠会相差约 0.9 s（看起来反相），
加 `--align-edge` 按上升沿对齐后可以直接比形状：

![raw vs 1v](plots/ib_compare_raw_vofa+_coil_raw0_vs_vofa+_coil_1v_zoom_edgealigned.png)

脚本对每张图都做了三件事：

1. 去掉开头的无效直线段，让两条曲线的起点对齐；
2. 各自减去平均值，对齐到同一条 0 基线（去直流，幅值不缩放）；加 `--no-demean` 则保留原始电平；
3. 「线圈 vs 电磁铁」那张里，电磁铁曲线按默认参数放大了 2 倍 —— **仅绘图缩放，图例中未标注**，
   不代表两组数据之间存在真实的 2 倍关系；其余各张用 `--scale-b 1`，两条都是原始幅值。

加 `--zoom 4`（配合 `--fs 500`）会在右侧多一栏 4 s 的局部放大，看波形细节用。

常用变体：

```bash
python3 plot_ib_compare.py --scale-b 1 # 电磁铁不放大，画原始幅值
python3 plot_ib_compare.py --no-demean # 去头，但保留各自原始直流电平
```
