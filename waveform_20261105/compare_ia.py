"""把 vofa+_coil_5v.csv 与 coil_magnetic.csv 的 Ia 列放在一起对比。

输出三张图：
    compare_ia_raw.png       全时段原始波形对比
    compare_ia_zoom.png      局部放大对比（默认 8.5–10.5 s，一个完整方波周期）
    compare_ia_filtered.png  低通滤波后对比（全时段 + 局部放大）

两份记录采样率同为 500 Hz，颜色代表数据源（蓝 = 5 V，橙 = 磁场记录）。
"""

import numpy as np
import pandas as pd
import matplotlib.pyplot as plt

from filter_waveform import filter_signal
from plot_waveform import (
    SERIES_COLORS,
    INK_PRIMARY,
    INK_SECONDARY,
    SURFACE,
    GRID,
)

SOURCE_COLORS = [SERIES_COLORS[0], SERIES_COLORS[1]]  # 蓝：文件 A，橙：文件 B


# ---------------------------------------------------------------- 基础工具

def _time_axis(n, fs):
    return np.arange(n) / float(fs)


def _window(x, start, end):
    m = np.ones(len(x), dtype=bool)
    if start:
        m &= x >= start
    if end is not None:
        m &= x <= end
    return m


def _style(ax, ylabel):
    ax.set_facecolor(SURFACE)
    ax.set_ylabel(ylabel, color=INK_SECONDARY)
    ax.grid(True, color=GRID, linewidth=0.6, alpha=0.6)
    ax.tick_params(colors=INK_SECONDARY, labelsize=9)
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    for side in ("left", "bottom"):
        ax.spines[side].set_color(GRID)


def _annotate(ax, text, xy=(0.995, 0.96)):
    ax.text(*xy, text, transform=ax.transAxes, ha="right", va="top",
            fontsize=8.5, color=INK_SECONDARY,
            bbox=dict(facecolor=SURFACE, edgecolor="none", alpha=0.85, pad=2))


def _legend(fig, axes, labels):
    handles, leg_labels = axes[0].get_legend_handles_labels()
    fig.legend(handles, leg_labels, loc="upper center", ncol=2, frameon=False,
               fontsize=9.5, labelcolor=INK_PRIMARY, bbox_to_anchor=(0.5, 0.985))


def _save(fig, path, dpi):
    if path:
        fig.savefig(path, dpi=dpi, facecolor=SURFACE, bbox_inches="tight")
        print(f"已保存图片: {path}")


# ---------------------------------------------------------------- 统计

def amplitude_stats(y, fs, cutoff=5.0):
    """均值、峰峰、标准差和低通后的峰峰。"""
    filtered = filter_signal(y, "lowpass", cutoff=cutoff, order=4, fs=fs)
    return {
        "mean": float(np.mean(y)),
        "p2p": float(np.ptp(y)),
        "std": float(np.std(y)),
        "filt_p2p": float(np.ptp(filtered)),
    }


def print_stats(stats, labels):
    print(f"\n{'数据源':<12}{'均值':>9}{'峰峰':>9}{'标准差':>10}{'滤波后峰峰':>12}")
    for lab in labels:
        s = stats[lab]
        print(f"{lab:<12}{s['mean']:>9.3f}{s['p2p']:>9.3f}"
              f"{s['std']:>10.4f}{s['filt_p2p']:>12.3f}")


# ---------------------------------------------------------------- 绘图

def _draw_two(curves, x, masks, labels, title, start, end, ylabel,
              linewidth, dpi, save_path, annotate_prefix=""):
    """一张图、两路曲线，同一横轴区间。"""
    fig, ax = plt.subplots(figsize=(10, 3.4), facecolor=SURFACE)
    p2p_values = []
    for (lab, y), xx, m, color in zip(curves, x, masks, SOURCE_COLORS):
        ax.plot(xx[m], y[m], color=color, linewidth=linewidth, label=lab)
        p2p_values.append(float(np.ptp(y[m])))

    _style(ax, ylabel)
    ax.set_xlabel("时间 (s)", color=INK_SECONDARY)
    ax.set_xlim(start, end)
    _annotate(ax, annotate_prefix + "  ·  ".join(
        f"{lab} 峰峰 {v:.3f} G" for lab, v in zip(labels, p2p_values)))
    _legend(fig, [ax], labels)

    if title:
        fig.suptitle(title, color=INK_PRIMARY, fontsize=12, y=1.0)
    fig.tight_layout(rect=(0, 0, 1, 0.93) if title else (0, 0, 1, 0.95))
    _save(fig, save_path, dpi)
    return fig


def plot_compare_ia(
    csv_a,
    csv_b,
    labels=("电磁铁", "磁棒+线圈"),
    column="Ia",
    fs=500,
    start=0.0,
    end=38.0,
    zoom=(8.5, 10.5),
    cutoff=5.0,
    order=4,
    save_prefix="compare_ia",
    dpi=150,
    show=True,
):
    """对比两份记录的 Ia 列：全时段原始、局部放大、滤波后。

    Parameters
    ----------
    csv_a, csv_b : str
        两份数据的路径，需包含 column 列。
    labels : tuple[str, str]
        图例名称。
    column : str
        对比的列，默认 "Ia"。
    fs : float
        采样率 (Hz)，两份共用。
    start, end : float
        全时段显示区间（默认两条记录重叠的 0–38 s）。
    zoom : tuple[float, float]
        局部放大区间（秒）。
    cutoff, order
        低通滤波参数，默认 5 Hz 4 阶 Butterworth，零相位。
    save_prefix : str | None
        给定时保存三张图：{prefix}_raw.png / _zoom.png / _filtered.png。
    """
    ys, xs = [], []
    for path in (csv_a, csv_b):
        df = pd.read_csv(path)
        if column not in df.columns:
            raise KeyError(f"{path} 没有列 {column}；可用列 {list(df.columns)}")
        y = df[column].to_numpy(dtype=float)
        ys.append(y)
        xs.append(_time_axis(len(y), fs))

    m_full = [_window(x, start, end) for x in xs]
    m_zoom = [_window(x, zoom[0], zoom[1]) for x in xs]
    if not any(m.any() for m in m_zoom):
        raise ValueError("zoom 区间内没有数据，请检查范围。")

    stats = {lab: amplitude_stats(y[m], fs, cutoff) for lab, y, m in zip(labels, ys, m_full)}
    print_stats(stats, labels)

    figs = {}
    ylabel = f"{column} (G)"

    # 1. 全时段原始波形
    figs["raw"] = _draw_two(
        list(zip(labels, ys)), xs, m_full, labels,
        None,
        start, end, ylabel, 0.9, dpi,
        f"{save_prefix}_raw.png" if save_prefix else None,
    )

    # 2. 局部放大
    figs["zoom"] = _draw_two(
        list(zip(labels, ys)), xs, m_zoom, labels,
        None,
        zoom[0], zoom[1], ylabel, 1.4, dpi,
        f"{save_prefix}_zoom.png" if save_prefix else None,
    )

    # 3. 滤波后：全时段 + 局部放大，两栏
    filt = [filter_signal(y, "lowpass", cutoff=cutoff, order=order, fs=fs)
            for y in ys]
    fig, axes = plt.subplots(1, 2, figsize=(12, 3.6), facecolor=SURFACE)
    for ax, (a, b), panel in zip(
        axes, [(start, end), zoom], ("全时段", "局部放大")
    ):
        vals = []
        for lab, y, xx, color in zip(labels, filt, xs, SOURCE_COLORS):
            m = _window(xx, a, b)
            ax.plot(xx[m], y[m], color=color, linewidth=1.3, label=lab)
            vals.append(float(np.ptp(y[m])))
        _style(ax, ylabel)
        ax.set_xlabel("时间 (s)", color=INK_SECONDARY)
        ax.set_xlim(a, b)
        _annotate(ax, f"{panel}  " + "  ·  ".join(
            f"{lab} {v:.3f} G" for lab, v in zip(labels, vals)))
    fig.legend(*axes[0].get_legend_handles_labels(), loc="upper center",
               ncol=2, frameon=False, fontsize=9.5, labelcolor=INK_PRIMARY,
               bbox_to_anchor=(0.5, 1.0))
    fig.tight_layout(rect=(0, 0, 1, 0.94))
    _save(fig, f"{save_prefix}_filtered.png" if save_prefix else None, dpi)
    figs["filtered"] = fig

    if show:
        plt.show()

    return figs, stats


if __name__ == "__main__":
    for col, prefix in (("Ia", "compare_ia"), ("Ib", "compare_ib")):
        plot_compare_ia(
            "vofa+_coil_5v.csv",
            "coil_magnetic.csv",
            labels=("电磁铁", "磁棒+线圈"),
            column=col,
            fs=500,
            start=0.0,
            end=38.0,
            zoom=(8.5, 10.5),
            cutoff=5.0,
            save_prefix=prefix,
        )
