"""滤波绘图工具：对 CSV 里的每列数据做滤波，并把原始/滤波后波形叠在一起画。

支持的滤波方式：
    lowpass / highpass / bandstop   Butterworth 零相位滤波（filtfilt，无相位延迟）
    moving_average                 滑动平均
    median                         中值滤波（压制窄脉冲尖峰最有效）
"""

import numpy as np
import pandas as pd
import matplotlib.pyplot as plt
from scipy import signal

from plot_waveform import (  # 复用配色与中文字体设置
    SERIES_COLORS,
    INK_PRIMARY,
    INK_SECONDARY,
    SURFACE,
    GRID,
)

ORIGINAL_COLOR = "#b9b8b3"  # 原始波形用浅灰做背景，滤波结果才是主角


def filter_signal(y, method="lowpass", cutoff=0.1, order=4, window=51, fs=None):
    """对一维信号做滤波，返回同长度的滤波结果。

    Parameters
    ----------
    y : array_like
        输入信号。
    method : str
        "lowpass" / "highpass" / "bandstop" / "moving_average" / "median" / "none"。
    cutoff : float | tuple
        截止频率。给了 fs 时单位是 Hz，没给时是归一化频率（1 = 奈奎斯特频率）。
        bandstop 需要 (低, 高) 两个值。
    order : int
        Butterworth 阶数。
    window : int
        滑动平均 / 中值滤波的窗口长度（采样点数），自动取奇数。
    fs : float | None
        采样率 (Hz)。为 None 时 cutoff 按归一化频率解释。

    Returns
    -------
    ndarray
        与 y 等长的滤波后信号。
    """
    y = np.asarray(y, dtype=float)
    method = method.lower()

    if method == "none":
        return y.copy()

    if method == "moving_average":
        w = int(window) | 1  # 强制奇数
        kernel = np.ones(w) / w
        return np.convolve(y, kernel, mode="same")

    if method == "median":
        w = int(window) | 1
        return signal.medfilt(y, kernel_size=w)

    if method not in ("lowpass", "highpass", "bandstop"):
        raise ValueError(f"不支持的滤波方式: {method}")

    # 归一化到奈奎斯特频率
    nyquist = 0.5 * fs if fs else 1.0
    if method == "bandstop":
        if not np.iterable(cutoff) or len(cutoff) != 2:
            raise ValueError("bandstop 需要 cutoff=(低, 高) 两个频率")
        wn = [c / nyquist for c in cutoff]
    else:
        wn = cutoff / nyquist

    wn = np.clip(np.atleast_1d(wn), 1e-6, 0.999)
    sos = signal.butter(order, wn, btype=method, output="sos")
    return signal.sosfiltfilt(sos, y)  # 零相位：正反各滤一次


def plot_filtered_waveform(
    csv_path,
    fs=None,
    columns=None,
    method="lowpass",
    cutoff=0.1,
    order=4,
    window=51,
    start=0.0,
    end=None,
    unit="G",
    title=None,
    save_path=None,
    dpi=150,
    show=True,
):
    """读取 CSV，逐列滤波，并把原始波形（灰）与滤波后波形（彩色）叠画。

    滤波在完整信号上做，start/end 只影响显示区间，避免边界效应。

    Parameters
    ----------
    csv_path : str
        CSV 文件路径。
    fs : float | None
        采样率 (Hz)。给了则横轴单位为秒，cutoff 单位也是 Hz。
    columns : list[str] | None
        要处理的列，默认全部列。
    method, cutoff, order, window
        透传给 filter_signal。
    start, end : float
        显示区间。
    unit : str | None
        纵轴单位，默认 "G"（高斯）。传 None 则纵轴只写列名。
    title, save_path, dpi, show
        同 plot_waveform。

    Returns
    -------
    fig, axes, out : 图对象，以及含各列滤波结果的 DataFrame。
    """
    df = pd.read_csv(csv_path)

    if columns is None:
        columns = list(df.columns)
    missing = [c for c in columns if c not in df.columns]
    if missing:
        raise KeyError(f"CSV 中不存在这些列: {missing}；可用列: {list(df.columns)}")

    if fs:
        x = np.arange(len(df)) / float(fs)
        default_xlabel = "时间 (s)"
    else:
        x = np.arange(len(df))
        default_xlabel = "采样点"

    # 先整段滤波，再按区间裁剪显示
    out = pd.DataFrame({"x": x})
    for col in columns:
        out[col] = filter_signal(
            df[col].to_numpy(), method=method, cutoff=cutoff,
            order=order, window=window, fs=fs,
        )

    mask = np.ones(len(x), dtype=bool)
    if start:
        mask &= x >= start
    if end is not None:
        mask &= x <= end
    if not mask.any():
        raise ValueError("start/end 区间内没有数据，请检查范围。")

    n = len(columns)
    fig, axes = plt.subplots(
        n, 1, figsize=(10, 2.4 * n), sharex=True, squeeze=False, facecolor=SURFACE
    )
    axes = axes[:, 0]

    for i, (ax, col) in enumerate(zip(axes, columns)):
        raw = df[col].to_numpy()[mask]
        filtered = out[col].to_numpy()[mask]
        color = SERIES_COLORS[i % len(SERIES_COLORS)]

        ax.plot(x[mask], raw, color=ORIGINAL_COLOR, linewidth=0.8, label="原始")
        ax.plot(x[mask], filtered, color=color, linewidth=1.2, label="滤波后")

        ax.set_facecolor(SURFACE)
        ax.set_ylabel(f"{col} ({unit})" if unit else col, color=INK_SECONDARY)
        ax.grid(True, color=GRID, linewidth=0.6, alpha=0.6)
        ax.tick_params(colors=INK_SECONDARY, labelsize=9)
        for side in ("top", "right"):
            ax.spines[side].set_visible(False)
        for side in ("left", "bottom"):
            ax.spines[side].set_color(GRID)

        # 两条曲线必须靠图例区分；图例放到坐标区上方，避免压住波形
        ax.legend(loc="lower right", bbox_to_anchor=(1.0, 1.02), ncol=2,
                  frameon=False, fontsize=9, labelcolor=INK_PRIMARY,
                  handlelength=1.6, columnspacing=1.2)

        raw_std = float(np.std(raw))
        flt_std = float(np.std(filtered))
        print(f"{col}: 原始 σ={raw_std:.4f} → 滤波后 σ={flt_std:.4f} "
              f"({(1 - flt_std / raw_std) * 100:.1f}% 波动被去掉)")

    axes[-1].set_xlabel(default_xlabel, color=INK_SECONDARY)

    if title:
        fig.suptitle(title, color=INK_PRIMARY, fontsize=12)
    fig.tight_layout()

    if save_path:
        fig.savefig(save_path, dpi=dpi, facecolor=SURFACE, bbox_inches="tight")
        print(f"已保存图片: {save_path}")

    if show:
        plt.show()

    return fig, axes, out


if __name__ == "__main__":
    # 实际采样率 500 Hz（Nyquist 250 Hz）
    plot_filtered_waveform(
        "coil_magnetic.csv",
        fs=500,
        method="lowpass",
        cutoff=5,            # 纹波约 33.7 Hz，低通到 5 Hz 保留 0.5 Hz 方波包络
        order=4,
        title="线圈磁场波形：4 阶 Butterworth 低通 5 Hz（零相位）",
        save_path="coil_magnetic_filtered.png",
        show=True,
    )
