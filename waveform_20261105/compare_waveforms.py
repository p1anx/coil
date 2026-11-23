"""把两份同构数据（如 5 V 与磁场记录）放在一起对比，重点是幅度。

输出三张图：
    *_raw.png        原始数据对比
    *_filtered.png   滤波后数据对比
    *_amplitude.png  峰峰值幅度对比（原始 vs 滤波后）

两个文件列名需一致（Ia / Ib / Id），每列一个子图；颜色代表数据源，不随列变化。
滤波统一走 filter_waveform.filter_signal，示例用 5 Hz 低通（滤掉 33.7 Hz 纹波、保留 0.5 Hz 方波包络）。
"""

import numpy as np
import pandas as pd
import matplotlib.pyplot as plt

from filter_waveform import filter_signal
from plot_waveform import INK_PRIMARY, INK_SECONDARY, SURFACE, GRID, SERIES_COLORS

# 颜色按“数据源”分配，而不是按列——每张子图里颜色都代表同一个文件
SOURCE_COLORS = [SERIES_COLORS[0], SERIES_COLORS[1]]  # 蓝：文件 A，橙：文件 B


# ---------------------------------------------------------------- 基础工具

def _time_axis(n, fs):
    if fs:
        return np.arange(n) / float(fs), "时间 (s)"
    return np.arange(n), "采样点"


def _visible(x, start, end):
    m = np.ones(len(x), dtype=bool)
    if start:
        m &= x >= start
    if end is not None:
        m &= x <= end
    return m


def _envelope_p2p(y, fs):
    """包络峰峰值：先低通到 20 Hz 去掉斩波，再取峰峰。"""
    if fs:
        env = filter_signal(y, "lowpass", cutoff=20, order=2, fs=fs)
    else:
        env = filter_signal(y, "moving_average", window=max(3, len(y) // 500))
    return float(np.ptp(env))


def amplitude_stats(y, fs=None):
    """返回均值和三种幅度指标。"""
    return {
        "mean": float(np.mean(y)),
        "p2p": float(np.ptp(y)),
        "std": float(np.std(y)),
        "env_p2p": _envelope_p2p(y, fs),
    }


def print_stats(stats, columns, labels=("A", "B")):
    """按列打印幅度对比表，最后一列是 A/B 的峰峰倍率。"""
    print(f"\n{'列':<4}{'数据源':<12}{'均值':>9}{'峰峰':>9}"
          f"{'标准差':>10}{'包络峰峰':>10}{'A/B':>8}")
    for col in columns:
        a, b = stats["A"][col], stats["B"][col]
        for lab, s in zip(labels, (a, b)):
            ratio = f"{a['p2p'] / b['p2p']:.2f}" if s is a and b["p2p"] else ""
            print(f"{col:<4}{lab:<12}{s['mean']:>9.3f}{s['p2p']:>9.3f}"
                  f"{s['std']:>10.4f}{s['env_p2p']:>10.3f}{ratio:>8}")


# ---------------------------------------------------------------- 绘图

def _style(ax, col):
    ax.set_facecolor(SURFACE)
    ax.set_ylabel(f"{col} (G)", color=INK_SECONDARY)
    ax.grid(True, color=GRID, linewidth=0.6, alpha=0.6)
    ax.tick_params(colors=INK_SECONDARY, labelsize=9)
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    for side in ("left", "bottom"):
        ax.spines[side].set_color(GRID)


def _draw_stage(curves, x_a, x_b, m_a, m_b, labels, columns, stats,
                title, xlabel, dpi, save_path, p2p_key="p2p"):
    """画一张“某阶段”的对比图；curves = {"A": df, "B": df}。

    p2p_key 决定图例里标注哪个幅度：原始阶段用 "p2p"，滤波后用 "filt_p2p"。
    """
    n = len(columns)
    fig, axes = plt.subplots(
        n, 1, figsize=(10, 2.4 * n), sharex=True, squeeze=False, facecolor=SURFACE
    )
    axes = axes[:, 0]

    for ax, col in zip(axes, columns):
        ax.plot(x_a[m_a], curves["A"][col][m_a], color=SOURCE_COLORS[0],
                linewidth=1.2, label=labels[0])
        ax.plot(x_b[m_b], curves["B"][col][m_b], color=SOURCE_COLORS[1],
                linewidth=1.2, label=labels[1])
        _style(ax, col)

        # 每张子图单独标出该列的峰峰值，直接读幅度不用回头查表
        ax.text(0.995, 0.97,
                f"峰峰  {labels[0]} {stats['A'][col][p2p_key]:.3f} G"
                f"  ·  {labels[1]} {stats['B'][col][p2p_key]:.3f} G",
                transform=ax.transAxes, ha="right", va="top",
                fontsize=8.5, color=INK_SECONDARY,
                bbox=dict(facecolor=SURFACE, edgecolor="none", alpha=0.85, pad=2))

    axes[-1].set_xlabel(xlabel, color=INK_SECONDARY)

    handles, leg_labels = axes[0].get_legend_handles_labels()
    fig.legend(handles, leg_labels, loc="upper center", ncol=2, frameon=False,
               fontsize=9.5, labelcolor=INK_PRIMARY, bbox_to_anchor=(0.5, 0.985))
    if title:
        fig.suptitle(title, color=INK_PRIMARY, fontsize=12, y=1.0)
    fig.tight_layout(rect=(0, 0, 1, 0.94))

    if save_path:
        fig.savefig(save_path, dpi=dpi, facecolor=SURFACE, bbox_inches="tight")
        print(f"已保存图片: {save_path}")
    return fig


def _draw_amplitude(stats, labels, columns, title, dpi, save_path):
    """峰峰值柱状图：左面板原始，右面板滤波后。"""
    panels = [("原始", "raw"), ("滤波后", "filtered")]
    fig, axes = plt.subplots(1, 2, figsize=(10, 3.6), facecolor=SURFACE)
    x = np.arange(len(columns))
    width = 0.36

    for ax, (stage_name, key) in zip(axes, panels):
        for j, (lab, src) in enumerate(zip(labels, ("A", "B"))):
            vals = [stats[src][c]["p2p" if key == "raw" else "filt_p2p"] for c in columns]
            ax.bar(x + (j - 0.5) * width, vals, width * 0.92,
                   color=SOURCE_COLORS[j], label=lab)
            for xi, v in zip(x + (j - 0.5) * width, vals):
                ax.annotate(f"{v:.3f}", xy=(xi, v), xytext=(0, 3),
                            textcoords="offset points", ha="center",
                            fontsize=8, color=INK_SECONDARY)

        ax.set_xticks(x, columns)
        ax.set_ylabel("峰峰值 (G)", color=INK_SECONDARY)
        ax.set_title(stage_name, color=INK_PRIMARY, fontsize=10)
        ax.set_facecolor(SURFACE)
        ax.grid(True, axis="y", color=GRID, linewidth=0.6, alpha=0.6)
        ax.set_axisbelow(True)
        ax.tick_params(colors=INK_SECONDARY, labelsize=9)
        for side in ("top", "right"):
            ax.spines[side].set_visible(False)
        for side in ("left", "bottom"):
            ax.spines[side].set_color(GRID)
        ax.legend(frameon=False, fontsize=9, labelcolor=INK_PRIMARY)

    if title:
        fig.suptitle(title, color=INK_PRIMARY, fontsize=12)
    fig.tight_layout(rect=(0, 0, 1, 0.92))
    if save_path:
        fig.savefig(save_path, dpi=dpi, facecolor=SURFACE, bbox_inches="tight")
        print(f"已保存图片: {save_path}")
    return fig


# ---------------------------------------------------------------- 主函数

def plot_compare(
    csv_a,
    csv_b,
    labels=("数据 A", "数据 B"),
    fs=None,
    columns=None,
    method="lowpass",
    cutoff=150,
    order=4,
    window=51,
    start=0.0,
    end=None,
    title=None,
    save_prefix=None,
    dpi=150,
    show=True,
):
    """两份数据分别做“原始对比”和“滤波后对比”，并汇总峰峰值。

    所有幅度统计都只统计显示区间（start/end），保证和图上看到的一致。

    Parameters
    ----------
    csv_a, csv_b : str
        两份数据的路径，列名需一致。
    labels : tuple[str, str]
        图例里显示的两个数据源名称。
    fs : float | None
        采样率 (Hz)，两份数据共用。为 None 时横轴为采样点。
    columns : list[str] | None
        要对比的列，默认两份数据的公共列。
    method, cutoff, order, window
        透传给 filter_signal 的滤波参数，两份数据用同一套。
    start, end : float
        显示区间，同时也是统计区间。
    title : str | None
        figure 标题前缀。
    save_prefix : str | None
        给定时保存三张图：{save_prefix}_raw.png / _filtered.png / _amplitude.png。
    dpi, show
        同 plot_waveform。

    Returns
    -------
    figs : dict
        {"raw": Figure, "filtered": Figure, "amplitude": Figure}
    stats : dict
        {"A": {列: {mean, p2p, std, env_p2p, filt_p2p}}, "B": {...}}
    """
    df_a = pd.read_csv(csv_a)
    df_b = pd.read_csv(csv_b)

    if columns is None:
        columns = [c for c in df_a.columns if c in df_b.columns]
        if not columns:
            raise KeyError(f"两个文件没有公共列: {list(df_a.columns)} / {list(df_b.columns)}")

    for name, df in (("A", df_a), ("B", df_b)):
        missing = [c for c in columns if c not in df.columns]
        if missing:
            raise KeyError(f"{name} 缺少列 {missing}；可用列 {list(df.columns)}")

    x_a, xlabel = _time_axis(len(df_a), fs)
    x_b, _ = _time_axis(len(df_b), fs)
    m_a, m_b = _visible(x_a, start, end), _visible(x_b, start, end)
    if not m_a.any() and not m_b.any():
        raise ValueError("start/end 区间内没有数据，请检查范围。")

    # 滤波用整段数据，避免边界效应；统计和显示只用区间内的部分
    filtered = {}
    for key, df in (("A", df_a), ("B", df_b)):
        filtered[key] = {c: filter_signal(df[c].to_numpy(), method=method,
                                          cutoff=cutoff, order=order,
                                          window=window, fs=fs)
                         for c in columns}

    stats = {"A": {}, "B": {}}
    for key, df, m in (("A", df_a, m_a), ("B", df_b, m_b)):
        for col in columns:
            s = amplitude_stats(df[col].to_numpy()[m], fs)
            s["filt_p2p"] = float(np.ptp(filtered[key][col][m]))
            stats[key][col] = s
    print_stats(stats, columns, labels)

    figs = {}
    figs["raw"] = _draw_stage(
        {k: {c: df[c].to_numpy() for c in columns}
         for k, df in (("A", df_a), ("B", df_b))},
        x_a, x_b, m_a, m_b, labels, columns, stats,
        f"{title} · 原始" if title else "原始数据对比",
        xlabel, dpi, f"{save_prefix}_raw.png" if save_prefix else None,
        p2p_key="p2p",
    )
    figs["filtered"] = _draw_stage(
        filtered, x_a, x_b, m_a, m_b, labels, columns, stats,
        f"{title} · 滤波后" if title else "滤波后数据对比",
        xlabel, dpi, f"{save_prefix}_filtered.png" if save_prefix else None,
        p2p_key="filt_p2p",
    )
    figs["amplitude"] = _draw_amplitude(
        stats, labels, columns,
        f"{title} · 峰峰值幅度" if title else "峰峰值幅度对比",
        dpi, f"{save_prefix}_amplitude.png" if save_prefix else None,
    )

    if show:
        plt.show()

    return figs, stats


if __name__ == "__main__":
    # 采样率 500 Hz；5 V 记录约 91 s、磁场记录 38 s，
    # 幅度统计截到两条记录的公共时段 0–38 s，保证可比
    plot_compare(
        "vofa+_coil_5v.csv",
        "coil_magnetic.csv",
        labels=("5 V", "磁场记录"),
        fs=500,
        method="lowpass",
        cutoff=5,
        order=4,
        start=0.0,
        end=38.0,
        title="5 V 与磁场记录",
        save_prefix="compare_5v_magnetic",
    )
