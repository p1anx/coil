# 线圈磁场波形分析

## 数据

| 文件 | 点数 | 说明 |
|---|---|---|
| `coil_magnetic.csv` | 19048（38.1 s） | 磁场记录 |
| `vofa+_coil_5v.csv` | 45687（91.4 s） | 5 V 激励下的记录 |

三列 `Ia` / `Ib` / `Id`，单位 **Gauss（高斯）**，采样率 **500 Hz**。
驱动 PWM 为 1 kHz，磁场里的 33.7 Hz 纹波是 500 Hz 采样下的混叠产物，详见 [斩波原因分析.md](斩波原因分析.md)。

## 脚本

| 文件 | 作用 |
|---|---|
| `plot_waveform.py` | 画原始波形，每列一个子图，共用横轴 |
| `filter_waveform.py` | 滤波 + 把原始/滤波后波形叠画，量化滤波效果 |
| `compare_waveforms.py` | 两份数据对比：原始、滤波后、峰峰值幅度三张图 |
| `compare_ia.py` | 只比 `Ia`：全时段、局部放大、滤波后三张图 |

纵轴单位默认标为 `(G)`，可用 `unit=` 改；传 `unit=None` 则只显示列名。

## 用法

```python
from plot_waveform import plot_waveform
from filter_waveform import plot_filtered_waveform

# 原始波形
plot_waveform("coil_magnetic.csv", fs=500, show_mean=True,
              save_path="coil_magnetic.png")

# 低通 5 Hz（4 阶 Butterworth，零相位）：滤掉 33.7 Hz 纹波，保留 0.5 Hz 方波
plot_filtered_waveform("coil_magnetic.csv", fs=500,
                       method="lowpass", cutoff=5, order=4,
                       save_path="coil_magnetic_filtered.png")

# 中值滤波去尖峰
plot_filtered_waveform("coil_magnetic.csv", fs=500,
                       method="median", window=11,
                       save_path="coil_magnetic_median.png")

# 两份数据对比：颜色代表数据源，不是列
# 输出 {prefix}_raw.png / _filtered.png / _amplitude.png
plot_compare("vofa+_coil_5v.csv", "coil_magnetic.csv",
             labels=("5 V", "磁场记录"), fs=500,
             method="lowpass", cutoff=5,
             start=0.0, end=38.0,         # 只比两条记录重叠的时段
             save_prefix="compare_5v_magnetic")
```

## 滤波方式

| method | 说明 |
|---|---|
| `lowpass` / `highpass` / `bandstop` | Butterworth，`sosfiltfilt` 零相位，无时延 |
| `moving_average` | 滑动平均，`window` 为点数 |
| `median` | 中值滤波，压窄脉冲尖峰 |
| `none` | 不滤波，作对照 |

## 结果

![原始波形](coil_magnetic.png)

![低通 5 Hz](coil_magnetic_filtered.png)

![中值滤波](coil_magnetic_median.png)

![5 V 与磁场记录 · 原始](compare_5v_magnetic_raw.png)

![5 V 与磁场记录 · 滤波后](compare_5v_magnetic_filtered.png)

![峰峰值幅度对比](compare_5v_magnetic_amplitude.png)

1. 三路磁场都是直流偏置 + 周期方波：`Ib` 包络在 **1.62 G / 1.76 G** 两档间切换，`Ia` 同步小幅反向摆动（2.18 ↔ 2.20 G），`Id` 在 −1.20 G 附近小幅波动。
2. 方波包络 **约 1 s 通、1 s 断**（周期 2 s，即 0.5 Hz）；磁场记录上叠加 **33.7 Hz 纹波**（`Ib` 通段约 0.4 G 峰峰）。这不是真实斩波，而是 1 kHz PWM 在 500 Hz 采样下的混叠，见 [斩波原因分析.md](斩波原因分析.md)。
3. 低通 5 Hz 把波动压掉约 47%，得到干净的方波包络，适合读平台值与脉宽；中值窗口 11 点压掉约 50%，只去尖峰、保留纹波。
4. 两份记录对比（同为 0–38 s）：`Ib` 峰峰 **0.552 G vs 0.186 G（3.0 倍）**，滤波后 **0.175 G vs 0.138 G**；差距主要来自磁场记录上的 33.7 Hz 混叠分量（`Ib` 通段约 0.4 G 峰峰），5 V 记录里几乎没有（0.01 G）。
5. 两路的 0.5 Hz 调制都稳定存在，说明低频包络来自控制信号，与激励电压大小无关；幅度差异来自两次记录的驱动状态不同（磁场记录上的 10 kHz 纹波大得多）。


#

