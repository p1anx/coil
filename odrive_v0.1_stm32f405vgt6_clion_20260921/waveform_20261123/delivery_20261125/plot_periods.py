"""按 2s 周期分段绘制原始数据（phi0=0，每段 2000ms）。

输出：
  plots/<base>_periods_stack.png   所有周期的堆叠图
  plots/<base>_periods_first.png   前几个周期的折线图
  plots/<base>_periods_mean.png    跨周期均值/标准差

用法：
    python plot_periods.py data/rotate_with_180_bias_dc.csv
    python plot_periods.py data/rotate_with_180_bias_dc.csv --dc median
    python plot_periods.py data/rotate_with_180_bias_dc.csv --dc none   # 保留原始直流
"""

import argparse
import os

import matplotlib
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from matplotlib import font_manager

_CJK = ["Noto Sans CJK SC", "Noto Sans CJK JP", "Source Han Sans SC",
        "WenQuanYi Micro Hei", "Microsoft YaHei", "SimHei", "Droid Sans Fallback"]
_avail = {f.name for f in font_manager.fontManager.ttflist}
_cjk = [f for f in _CJK if f in _avail]
if _cjk:
    plt.rcParams["font.sans-serif"] = _cjk + ["DejaVu Sans"]
plt.rcParams["axes.unicode_minus"] = False

SURFACE = "#fcfcfb"
GRID = "#d9d8d4"
INK_SECONDARY = "#52514e"
BLUE = "#2a78d6"
RED = "#e34948"
ORANGE = "#eb6834"


def main():

    data_path = "data/rotate_with_180_bias_dc.csv"
    data_path = "delivery_20261125/data/rotate_with_180_bias_dc.csv"
    ap = argparse.ArgumentParser(description="按 2s 周期分段绘制原始数据")
    ap.add_argument("csv", nargs="?",
                    default=data_path,
                    help="CSV 路径（默认 data/rotate_with_180_bias_dc.csv）")
    ap.add_argument("--column", default="Ib")
    ap.add_argument("--fs", type=float, default=500.0)
    ap.add_argument("--period-ms", type=float, default=2000.0)
    ap.add_argument("--phi0", type=int, default=0)
    ap.add_argument("--dc", choices=["mean", "median", "none"], default="mean",
                    help="去直流方式：mean=减全局均值（默认），"
                         "median=减全局中位数，none=不去")
    ap.add_argument("--first", type=int, default=8, help="前几个周期用折线图")
    ap.add_argument("--save-csv", action="store_true",
                    help="把分段的原始数据保存为 CSV（每行一个周期）")
    ap.add_argument("--dpi", type=int, default=150)
    ap.add_argument("--no-show", action="store_true")
    args = ap.parse_args()
    if args.no_show:
        matplotlib.use("Agg")

    df = pd.read_csv(args.csv)
    y = df[args.column].to_numpy(float)
    if args.dc == "mean":
        dc = float(np.mean(y))
    elif args.dc == "median":
        dc = float(np.median(y))
    else:
        dc = 0.0
    if args.dc != "none":
        y = y - dc
        print(f"[INFO] 去直流（{args.dc}）：offset = {dc:+.5f}")
    fs = args.fs
    P = int(round(args.period_ms * fs / 1000.0))
    phi0 = args.phi0 % P

    n = (len(y) - phi0) // P
    seg = y[phi0:phi0 + n * P].reshape(n, P)
    t = np.arange(P) / fs * 1000.0
    print(f"[INFO] 数据 {len(y)} 点，周期 {P} 点，共 {n} 段")

    base = os.path.basename(args.csv).rsplit(".", 1)[0]
    out_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "plots")
    os.makedirs(out_dir, exist_ok=True)
    prefix = os.path.join(out_dir, base + "_periods")

    # ---- 全记录原始波形（全部采样点）+ 2s 分段竖线 ----------------------
    fig, ax = plt.subplots(figsize=(18, 4.5), facecolor=SURFACE)
    ax.plot(np.arange(len(y)), y, color=BLUE, linewidth=0.25)
    for k in range(n + 1):
        ax.axvline(phi0 + k * P, color=RED, linewidth=0.35, alpha=0.55,
                   label="分段（每 2s）" if k == 0 else None)
    ax.set_xlabel("采样点", color=INK_SECONDARY)
    ax.set_ylabel(args.column, color=INK_SECONDARY)
    ax.set_xlim(0, len(y) - 1)
    ax.grid(True, color=GRID, linewidth=0.4, alpha=0.4)
    ax.set_facecolor(SURFACE)
    dc_note = "" if args.dc == "none" else "，已去直流"
    ax.set_title(f"{base}：全部原始波形（{len(y)} 点，红线 = 每 {args.period_ms:g} ms 分段"
                 f"{dc_note}）", color="k")
    ax.legend(loc="upper right", frameon=False, fontsize=9)
    fig.tight_layout()
    fig.savefig(f"{prefix}_full_raw.png", dpi=args.dpi,
                facecolor=SURFACE, bbox_inches="tight")

    # ---- 堆叠图 ----------------------------------------------------------
    fig, ax = plt.subplots(figsize=(14, 7), facecolor=SURFACE)
    vmin, vmax = np.percentile(seg, [2, 98])
    im = ax.imshow(seg, aspect="auto", cmap="viridis", vmin=vmin, vmax=vmax,
                   extent=[0, args.period_ms, n, 0])
    ax.set_xlabel("周期内时间 (ms)", color=INK_SECONDARY)
    ax.set_ylabel("周期序号", color=INK_SECONDARY)
    ax.set_title(f"{base}：按 {args.period_ms:g} ms 分段", color="k")
    fig.colorbar(im, ax=ax, label=args.column)
    fig.tight_layout()
    fig.savefig(f"{prefix}_stack.png", dpi=args.dpi,
                facecolor=SURFACE, bbox_inches="tight")

    # ---- 前几个周期的折线 ------------------------------------------------
    m = min(args.first, n)
    fig, axes = plt.subplots(m, 1, figsize=(13, 1.9 * m), facecolor=SURFACE,
                             sharex=True, sharey=True)
    axes = np.atleast_1d(axes)
    for k, ax in enumerate(axes):
        ax.plot(t, seg[k], color=BLUE, linewidth=0.9)
        ax.grid(True, color=GRID, linewidth=0.5, alpha=0.5)
        ax.set_facecolor(SURFACE)
        ax.set_ylabel(args.column, fontsize=8, color=INK_SECONDARY)
        ax.set_title(f"周期 {k}", fontsize=9)
    axes[-1].set_xlabel("周期内时间 (ms)", color=INK_SECONDARY)
    fig.tight_layout()
    fig.savefig(f"{prefix}_first.png", dpi=args.dpi,
                facecolor=SURFACE, bbox_inches="tight")

    # ---- 跨周期均值/标准差 ----------------------------------------------
    mean = seg.mean(axis=0)
    std = seg.std(axis=0)
    fig, ax = plt.subplots(figsize=(13, 3.8), facecolor=SURFACE)
    ax.plot(t, mean, color=RED, linewidth=1.4, label="跨周期均值")
    ax.fill_between(t, mean - std, mean + std, color=RED, alpha=0.15,
                    linewidth=0)
    ax.set_xlabel("周期内时间 (ms)", color=INK_SECONDARY)
    ax.set_ylabel(args.column, color=INK_SECONDARY)
    ax.grid(True, color=GRID, linewidth=0.5, alpha=0.5)
    ax.legend(loc="upper right", frameon=False, fontsize=9)
    ax.set_facecolor(SURFACE)
    fig.tight_layout()
    fig.savefig(f"{prefix}_mean.png", dpi=args.dpi,
                facecolor=SURFACE, bbox_inches="tight")

    print(f"[INFO] 图片已保存，前缀: {prefix}_*.png")

    # ---- 保存分段原始数据 -------------------------------------------------
    if args.save_csv:
        data_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data")
        os.makedirs(data_dir, exist_ok=True)
        meta = pd.DataFrame({
            "period": np.arange(n),
            "start_index": phi0 + np.arange(n) * P,
            "start_s": (phi0 + np.arange(n) * P) / fs,
        })
        seg_df = pd.DataFrame(seg, columns=[f"s{i}" for i in range(P)])
        out = pd.concat([meta, seg_df], axis=1)
        path = os.path.join(data_dir, base + "_periods.csv")
        out.to_csv(path, index=False)
        print(f"[INFO] 分段数据已保存: {path}  ({n} 行 × {P} 点)")

    if not args.no_show:
        plt.show()


if __name__ == "__main__":
    main()
