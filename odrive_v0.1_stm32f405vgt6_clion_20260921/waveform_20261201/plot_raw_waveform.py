"""绘制 16QAM 采集的原始波形：只画 Ib 列，横轴为原始采样点，不做时间换算。

CSV 格式：第一行是列名（如 Ia,Ib,Id），之后每行一个采样点。

用法：
    python plot_raw_waveform.py
    python plot_raw_waveform.py period_2s_1Hz_16qam.csv
    python plot_raw_waveform.py --start 20000 --end 30000   # 按采样点裁剪
"""

import argparse
import os

import matplotlib
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from matplotlib import font_manager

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
RED = "#e34948"


def plot_raw_waveform(csv_path, column="Ib", start=None, end=None,
                      show_mean=False, out_path=None, dpi=150, show=True):
    """绘制单列原始波形，横轴为采样点序号。

    Parameters
    ----------
    csv_path : str
        CSV 文件路径。
    column : str
        要绘制的列，默认 Ib。
    start, end : int | None
        采样点起止范围（含端点），用于裁剪显示区间。
    show_mean : bool
        是否画出均值虚线。
    out_path : str | None
        图片保存路径；给定时保存。
    """
    df = pd.read_csv(csv_path)
    if column not in df.columns:
        raise KeyError(f"CSV 中不存在列 {column}；可用列: {list(df.columns)}")

    y = df[column].to_numpy(float)
    x = np.arange(len(y))   # 原始采样点序号

    mask = np.ones(len(y), dtype=bool)
    if start is not None:
        mask &= x >= start
    if end is not None:
        mask &= x <= end
    if not mask.any():
        raise ValueError("start/end 区间内没有数据，请检查范围。")

    fig, ax = plt.subplots(figsize=(14, 4.5), facecolor=SURFACE)
    ax.plot(x[mask], y[mask], color=BLUE, linewidth=0.7, label=column)

    if show_mean:
        mean = float(np.mean(y[mask]))
        ax.axhline(mean, color=RED, linewidth=1.0, linestyle="--",
                   alpha=0.8, label=f"均值 {mean:.4f}")

    ax.set_xlabel("采样点", color=INK_SECONDARY)
    ax.set_ylabel(column, color=INK_SECONDARY)
    ax.grid(True, color=GRID, linewidth=0.6, alpha=0.6)
    ax.set_facecolor(SURFACE)
    ax.tick_params(colors=INK_SECONDARY, labelsize=9)
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    for side in ("left", "bottom"):
        ax.spines[side].set_color(GRID)
    ax.legend(loc="upper right", frameon=False, fontsize=9,
              labelcolor=INK_PRIMARY)
    ax.set_title(csv_path.split("/")[-1], color=INK_PRIMARY, fontsize=12)
    fig.tight_layout()

    if out_path:
        fig.savefig(out_path, dpi=dpi, facecolor=SURFACE, bbox_inches="tight")
        print(f"已保存图片: {out_path}")

    if show:
        plt.show()

    return fig, ax


def main():
    # data_path = "data/16qam_with_rotate_180_both.csv"
    # data_path = "data/16qam_with_rotate.csv"
    # data_path = "delivery_verify/data/16qam_with_rotate_180.csv"
    # data_path = ""
    # data_path = "data_20261125/rotate_with_bias.csv"

    # data_path = "data_20261125/rotate_with_180_bias.csv"

    data_path = "main_threshold/data/5hz_rotate_flag.csv"
    data_path = "main_threshold/data/qam_i_rotate.csv"
    data_path = "main_threshold/data/5hz_rotate_flag_180.csv"
    data_path = "prior_start/data/tmag5273_20261215_153118.csv"
    columm = "Ib"
    columm = "field_mT"
    parser = argparse.ArgumentParser(description="绘制单列原始波形（横轴为采样点）")
    parser.add_argument("csv", nargs="?",
                        default= data_path,
                        help="CSV 文件路径（默认 period_2s_1Hz_16qam.csv）")
    parser.add_argument("--column", default=columm, help="要绘制的列（默认 Ib）")
    parser.add_argument("--start", type=int, default=None, help="起始采样点")
    parser.add_argument("--end", type=int, default=None, help="结束采样点")
    parser.add_argument("--mean", action="store_true", help="叠加均值虚线")
    parser.add_argument("--out", default=None, help="保存路径（默认 <csv名>_<列名>.png）")
    parser.add_argument("--dpi", type=int, default=150)
    parser.add_argument("--no-show", action="store_true", help="不弹出窗口")
    args = parser.parse_args()

    if args.no_show:
        matplotlib.use("Agg")

    out = args.out
    if out is None:
        # 图和原始数据分开放：data/ 旁的 plots/，否则同级 plots/
        d, f = os.path.split(args.csv.rsplit(".", 1)[0])
        d = (os.path.dirname(d) if os.path.basename(d) == "data" else d) or "."
        out = os.path.join(d, "plots", f + f"_{args.column}.png")
        os.makedirs(os.path.dirname(out), exist_ok=True)

    plot_raw_waveform(
        args.csv,
        column=args.column,
        start=args.start,
        end=args.end,
        show_mean=args.mean,
        out_path=out,
        dpi=args.dpi,
        show=not args.no_show,
    )


if __name__ == "__main__":
    main()
