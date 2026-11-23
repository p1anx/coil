"""按固定 2 s 周期对 Ib 数据分段，并画"分段图 + 原图"。

约定：采样率 500 Hz，2 s 周期 = 1000 个采样点，从第一个采样点开始切分，
不做相位对齐（与 extract_periods.py 的自动对齐不同）。

输出一张图，上下两栏：
  上：Ib 原始波形（横轴为时间），交替底色标出每个 2 s 周期，顶部标周期序号；
  下：按周期拆开的小图阵列，每格一个周期，横轴为周期内时间 0–2 s。

用法：
    python segment_ib_2s.py
    python segment_ib_2s.py period_2s_1Hz_16qam.csv --fs 500 --period 2
"""

import argparse

import matplotlib
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from matplotlib import font_manager
from matplotlib.ticker import MultipleLocator

# ---------------------------------------------------------------------------
# 中文字体：从候选里挑第一个系统已安装的，避免中文显示成方框
# ---------------------------------------------------------------------------
_CJK_CANDIDATES = [
    "Noto Sans CJK SC", "Noto Sans CJK JP", "Source Han Sans SC",
    "WenQuanYi Micro Hei", "WenQuanYi Zen Hei", "Microsoft YaHei",
    "SimHei", "Droid Sans Fallback",
]
_available = {f.name for f in font_manager.fontManager.ttflist}
_cjk = [f for f in _CJK_CANDIDATES if f in _available]
if _cjk:
    plt.rcParams["font.sans-serif"] = _cjk + ["DejaVu Sans"]
plt.rcParams["axes.unicode_minus"] = False

SURFACE = "#fcfcfb"
GRID = "#d9d8d4"
INK_PRIMARY = "#0b0b0b"
INK_SECONDARY = "#52514e"
BLUE = "#2a78d6"
PERIOD_TINT = "#eef2f7"   # 交替周期的浅底色
BOUNDARY = "#c9c8c3"      # 周期分界线


def segment_periods(csv_path, column="Ib", fs=500.0, period_s=2.0):
    """读取 CSV，按固定 period_s 秒切分指定列。

    Returns
    -------
    t : ndarray       全序列时间（s）
    y : ndarray       全序列数据
    segments : ndarray 形状 (n_full, n_per)，仅含完整周期
    n_per : int       每周期采样点数
    """
    df = pd.read_csv(csv_path)
    if column not in df.columns:
        raise KeyError(f"CSV 中不存在列 {column}；可用列: {list(df.columns)}")

    y = df[column].to_numpy(float)
    n_per = int(round(fs * period_s))
    if n_per <= 0:
        raise ValueError("fs * period_s 必须为正。")

    t = np.arange(len(y)) / fs
    n_full = len(y) // n_per
    if n_full == 0:
        raise ValueError(f"数据只有 {len(y)} 点，不足一个周期（{n_per} 点）。")

    segments = y[: n_full * n_per].reshape(n_full, n_per)
    return t, y, segments, n_per


def plot_segments(csv_path, column="Ib", fs=500.0, period_s=2.0,
                  out_path=None, dpi=150, ncols=8):
    t, y, segments, n_per = segment_periods(csv_path, column, fs, period_s)

    n_full = len(segments)
    n_rest = len(y) - n_full * n_per
    t_in = np.arange(n_per) / fs
    t_per = np.arange(n_full + 1) * period_s

    nrows = int(np.ceil(n_full / ncols))

    fig = plt.figure(figsize=(14, 7.6 + 0.62 * nrows), facecolor=SURFACE)
    gs = fig.add_gridspec(2, 1, height_ratios=[1.0, nrows * 0.52],
                          hspace=0.13, left=0.07, right=0.98,
                          top=0.93, bottom=0.06)

    # ------------------------------------------------------------------
    # 上栏：原图 + 周期分段
    # ------------------------------------------------------------------
    ax = fig.add_subplot(gs[0])
    ax.set_facecolor(SURFACE)

    # 交替底色，让每段 2 s 一眼可分
    for k in range(0, n_full, 2):
        ax.axvspan(k * period_s, (k + 1) * period_s, color=PERIOD_TINT,
                   linewidth=0, zorder=0)

    ax.plot(t, y, color=BLUE, linewidth=0.45, zorder=3, label=column)

    for xb in t_per[: n_full + 1]:
        ax.axvline(xb, color=BOUNDARY, linewidth=0.6, zorder=2)

    ax.set_xlim(0, t[-1])
    ax.set_xlabel("时间 (s)", color=INK_SECONDARY)
    ax.set_ylabel(f"{column} (A)", color=INK_SECONDARY)
    ax.grid(True, axis="y", color=GRID, linewidth=0.6, alpha=0.6)
    ax.tick_params(colors=INK_SECONDARY, labelsize=9)
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    for side in ("left", "bottom"):
        ax.spines[side].set_color(GRID)
    ax.legend(loc="upper right", frameon=False, fontsize=9,
              labelcolor=INK_PRIMARY)

    # 顶部：周期序号（标在每段中点）
    top = ax.secondary_xaxis("top")
    top.set_xticks((np.arange(n_full) + 0.5) * period_s)
    top.set_xticklabels([str(k + 1) for k in range(n_full)], fontsize=6,
                        color=INK_SECONDARY)
    top.set_xlabel("周期序号（每段 2 s）", color=INK_SECONDARY,
                   fontsize=9, labelpad=4)
    top.tick_params(length=0, pad=1)
    top.spines["top"].set_visible(False)

    note = (f"采样率 {fs:g} Hz，周期 {period_s:g} s = {n_per} 点，"
            f"共 {n_full} 个完整周期")
    if n_rest:
        note += f"（末尾 {n_rest} 点不足一周期，未计入分段）"
    ax.set_title(note, color=INK_PRIMARY, fontsize=11, loc="left", pad=22)

    # ------------------------------------------------------------------
    # 下栏：分段小图阵列，每格一个周期
    # ------------------------------------------------------------------
    sub = gs[1].subgridspec(nrows, ncols, hspace=0.42, wspace=0.16)

    ymin = np.nanmin(segments) - 0.03 * np.ptp(segments)
    ymax = np.nanmax(segments) + 0.03 * np.ptp(segments)

    first_ax = None
    for k in range(nrows * ncols):
        r, c = divmod(k, ncols)
        axk = fig.add_subplot(sub[r, c], sharey=first_ax)
        if first_ax is None:
            first_ax = axk
        axk.set_facecolor(SURFACE)

        if k < n_full:
            axk.plot(t_in, segments[k], color=BLUE, linewidth=0.5)
            axk.set_ylim(ymin, ymax)
            axk.text(0.03, 0.90, f"#{k + 1}", transform=axk.transAxes,
                     fontsize=7, color=INK_SECONDARY, va="top")
            axk.tick_params(labelsize=6, colors=INK_SECONDARY, length=2)

            axk.xaxis.set_major_locator(MultipleLocator(0.5))
            if c == 0:
                axk.set_yticks([0.5, 1.0, 1.5, 2.0])
                axk.tick_params(labelleft=True)
            else:
                axk.tick_params(labelleft=False)
            if r != nrows - 1:
                axk.tick_params(labelbottom=False)
        else:
            axk.set_visible(False)
            continue

        for side in ("top", "right"):
            axk.spines[side].set_visible(False)
        for side in ("left", "bottom"):
            axk.spines[side].set_color(GRID)
            axk.spines[side].set_linewidth(0.6)

    # 下栏公共轴标题
    fig.text(0.5, 0.015, "周期内时间 (s)", ha="center",
             color=INK_SECONDARY, fontsize=10)
    fig.text(0.012, 0.36, f"{column} (A)", va="center", rotation=90,
             color=INK_SECONDARY, fontsize=10)

    if out_path:
        fig.savefig(out_path, dpi=dpi, facecolor=SURFACE,
                    bbox_inches="tight")
        print(f"已保存图片: {out_path}")

    print(f"[INFO] 采样率 {fs:g} Hz，每周期 {n_per} 点，完整周期 {n_full} 个，"
          f"丢弃末尾 {n_rest} 点")
    ptp = np.ptp(segments, axis=1)
    print(f"[INFO] 各周期峰峰值: 最小 {ptp.min():.4f}，最大 {ptp.max():.4f}，"
          f"均值 {ptp.mean():.4f}")

    return fig, segments


def main():
    parser = argparse.ArgumentParser(
        description="按固定 2 s 周期对 Ib 分段并作图（采样率 500 Hz）")
    parser.add_argument("csv", nargs="?",
                        default="period_2s_1Hz_16qam_ok.csv",
                        help="CSV 文件路径（默认 period_2s_1Hz_16qam.csv）")
    parser.add_argument("--column", default="Ib", help="要绘制的列（默认 Ib）")
    parser.add_argument("--fs", type=float, default=500.0,
                        help="采样率 Hz（默认 500）")
    parser.add_argument("--period", type=float, default=2.0,
                        help="周期长度 s（默认 2）")
    parser.add_argument("--out", default=None,
                        help="保存路径（默认 <csv名>_<列名>_2s_segments.png）")
    parser.add_argument("--dpi", type=int, default=150)
    parser.add_argument("--no-show", action="store_true",
                        help="不弹出窗口（默认保存后不显示）")
    args = parser.parse_args()

    matplotlib.use("Agg")   # 脚本只负责出图，不弹窗

    out = args.out
    if out is None:
        out = (args.csv.rsplit(".", 1)[0]
               + f"_{args.column}_{args.period:g}s_segments.png")

    plot_segments(args.csv, column=args.column, fs=args.fs,
                  period_s=args.period, out_path=out, dpi=args.dpi)


if __name__ == "__main__":
    main()
