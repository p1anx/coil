"""按 gap 段去除直流（预处理）。

每个周期开头是幅度为 0 的 gap，用它估计直流，再把整段波形的这个
直流扣掉。默认用全部周期 gap 直流的中位数，得到一个全局常数；
也可以选 per-period（逐周期）或 interp（插值）。

用法：
    cd delivery_20261125
    python remove_dc_gap.py data/rotate_with_180_bias.csv
    python remove_dc_gap.py data/rotate_with_180_bias.csv --mode per-period

输出：
    data/<输入文件名>_dc.csv      去直流后的数据
    plots/<输入文件名>_dc_full.png    全量前后对比
    plots/<输入文件名>_dc_periods.png 每周期 gap 直流
    plots/<输入文件名>_dc_zoom.png    第一个周期局部（标出 gap 窗）
"""

import argparse
import os

import matplotlib
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from matplotlib import font_manager

from dc_gap import gap_dc_per_period, robust_global_dc

# ---------------------------------------------------------------------------
# 中文与配色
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
INK_SECONDARY = "#52514e"
BLUE = "#2a78d6"
RED = "#e34948"
GREEN_MARK = "#1baf7a"


def first_step_ms(y, fs, P, dc, search_start_ms=5.0, thr=0.05, run=4):
    """每个周期内第一次连续 run 个点偏离 dc 超过 thr 的位置（ms）。"""
    s0 = int(round(search_start_ms * fs / 1000.0))
    n = len(y) // P
    out = np.full(n, np.nan)
    for k in range(n):
        seg = y[k * P:(k + 1) * P]
        if len(seg) <= s0:
            continue
        above = np.abs(seg[s0:] - dc) > thr
        cnt = 0
        for i, a in enumerate(above):
            if a:
                cnt += 1
                if cnt >= run:
                    out[k] = (s0 + i - (run - 1)) / fs * 1000.0
                    break
            else:
                cnt = 0
    return out


def main():
    data_path = "test_threshold_20261126/data/rotate_with_bias.csv"
    ap = argparse.ArgumentParser(description="按 gap 段估计并去除直流")
    ap.add_argument("csv", nargs="?", default=data_path,
                    help="输入 CSV（默认 data/rotate_with_180_bias.csv）")
    ap.add_argument("--column", default="Ib")
    ap.add_argument("--fs", type=float, default=500.0)
    ap.add_argument("--period-ms", type=float, default=2000.0)
    ap.add_argument("--phi0", type=int, default=0,
                    help="第一个周期起点（采样点，默认 0）")
    ap.add_argument("--gap-start-ms", type=float, default=20.0)
    ap.add_argument("--gap-end-ms", type=float, default=55.0)
    ap.add_argument("--mode", choices=["global", "per-period", "interp"],
                    default="global",
                    help="global=全局常数（默认）；per-period=逐周期；interp=插值")
    ap.add_argument("--out", default=None,
                    help="输出 CSV（默认 <输入>_dc.csv）")
    ap.add_argument("--no-save", action="store_true")
    ap.add_argument("--dpi", type=int, default=150)
    ap.add_argument("--no-show", action="store_true")
    args = ap.parse_args()

    if args.no_show:
        matplotlib.use("Agg")

    df = pd.read_csv(args.csv)
    if args.column not in df.columns:
        raise KeyError(f"CSV 中没有列 {args.column}，可用列: {list(df.columns)}")
    y = df[args.column].to_numpy(float)
    fs = args.fs
    P = int(round(args.period_ms * fs / 1000.0))
    phi0 = args.phi0 % P if P > 0 else 0

    dc = gap_dc_per_period(y, fs=fs, period_ms=args.period_ms, phi0=phi0,
                           gap_start_ms=args.gap_start_ms,
                           gap_end_ms=args.gap_end_ms)
    n = len(dc)
    if n == 0:
        raise RuntimeError("没有完整周期，检查 --fs / --period-ms / --phi0")

    dc_med, good = robust_global_dc(dc)
    v = dc[np.isfinite(dc)]
    sigma = 1.4826 * np.median(np.abs(v - dc_med)) if len(v) else 0.0
    if args.mode == "global":
        y_dc = y - dc_med
    elif args.mode == "per-period":
        base = np.full(len(y), dc_med)
        for k in range(n):
            if np.isfinite(dc[k]):
                b = phi0 + k * P
                base[b:min(b + P, len(y))] = dc[k]
        y_dc = y - base
    else:
        centers = phi0 + (np.arange(n) + 0.5) * P
        ok = np.isfinite(dc)
        base = np.interp(np.arange(len(y)), centers[ok], dc[ok])
        y_dc = y - base

    print(f"[INFO] 数据 {len(y)} 点，周期 {P} 点，共 {n} 段")
    print(f"[INFO] gap 窗 [{args.gap_start_ms:g}, {args.gap_end_ms:g}) ms")
    print(f"[INFO] gap 直流：中位数 {dc_med:+.5f}，均值 {np.mean(v):+.5f}，"
          f"std {np.std(v):.5f}，范围 [{np.min(v):+.5f}, {np.max(v):+.5f}]")
    print(f"[INFO] 离群周期（>5σ）：{int((~good & np.isfinite(dc)).sum())}/{n}")
    print(f"[INFO] 去直流方式：{args.mode}；去后范围 "
          f"[{y_dc.min():+.4f}, {y_dc.max():+.4f}]")

    # 检查 gap 窗是否碰到了台阶
    noise = np.median([np.std(y[k * P + int(args.gap_start_ms * fs / 1000.0):
                                k * P + int(args.gap_end_ms * fs / 1000.0)])
                       for k in range(n)])
    thr = max(0.05, 6.0 * noise)
    steps = first_step_ms(y, fs, P, dc_med, search_start_ms=args.gap_end_ms,
                          thr=thr)
    if np.isfinite(steps).any():
        s_min = np.nanmin(steps)
        print(f"[INFO] 台阶检测（阈值 {thr:.3f}）：{int(np.isfinite(steps).sum())}/{n}，"
              f"最早 {s_min:.1f} ms，中位 {np.nanmedian(steps):.1f} ms")
        if s_min < args.gap_end_ms + 5.0:
            print("[WARN] 最早台阶距 gap 窗终点过近，建议减小 --gap-end-ms")
    else:
        print("[WARN] 没有检测到台阶，检查阈值或数据")

    # ---- 输出 CSV --------------------------------------------------------
    if not args.no_save:
        out = args.out
        if out is None:
            base, ext = os.path.splitext(args.csv)
            out = base + "_dc" + (ext if ext else ".csv")
        out_df = df.copy()
        out_df[args.column] = y_dc
        out_df.to_csv(out, index=False, float_format="%.6f")
        print(f"[INFO] 已保存: {out}")

    # ---- 图 --------------------------------------------------------------
    here = os.path.dirname(os.path.abspath(__file__))
    out_dir = os.path.join(here, "plots")
    os.makedirs(out_dir, exist_ok=True)
    prefix = os.path.join(out_dir,
                          os.path.basename(args.csv).rsplit(".", 1)[0] + "_dc")
    t = np.arange(len(y)) / fs

    # 全量前后
    fig, axes = plt.subplots(2, 1, figsize=(16, 6), sharex=True,
                             facecolor=SURFACE)
    axes[0].plot(t, y, color=BLUE, linewidth=0.25)
    axes[0].axhline(dc_med, color=RED, linestyle="--", linewidth=0.9,
                    label=f"gap 直流 {dc_med:+.4f}")
    axes[0].set_ylabel(args.column, color=INK_SECONDARY)
    axes[0].legend(loc="upper right", frameon=False, fontsize=9)
    axes[1].plot(t, y_dc, color=BLUE, linewidth=0.25)
    axes[1].axhline(0.0, color=RED, linestyle="--", linewidth=0.9)
    axes[1].set_ylabel(args.column + "（去直流）", color=INK_SECONDARY)
    axes[1].set_xlabel("时间 (s)", color=INK_SECONDARY)
    for ax in axes:
        ax.grid(True, color=GRID, linewidth=0.4, alpha=0.4)
        ax.set_facecolor(SURFACE)
    fig.suptitle(f"{os.path.basename(args.csv)}：gap 直流去除（{args.mode}）",
                 color="k")
    fig.tight_layout()
    fig.savefig(prefix + "_full.png", dpi=args.dpi, facecolor=SURFACE,
                bbox_inches="tight")

    # 每周期 gap 直流
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(14, 4), facecolor=SURFACE,
                                   gridspec_kw={"width_ratios": [3, 1]})
    kk = np.arange(n)
    ax1.plot(kk, dc, color=BLUE, linewidth=0.9)
    ax1.axhline(dc_med, color=RED, linestyle="--", linewidth=1.0,
                label=f"全局 {dc_med:+.5f}")
    if sigma > 0:
        ax1.fill_between([0, n - 1], dc_med - 3 * sigma, dc_med + 3 * sigma,
                         color=RED, alpha=0.10, linewidth=0)
    ax1.set_xlabel("周期序号", color=INK_SECONDARY)
    ax1.set_ylabel("gap 直流", color=INK_SECONDARY)
    ax1.grid(True, color=GRID, linewidth=0.5, alpha=0.5)
    ax1.legend(loc="upper right", frameon=False, fontsize=9)
    ax1.set_facecolor(SURFACE)
    ax2.hist(v, bins=40, color=BLUE, alpha=0.8)
    ax2.axvline(dc_med, color=RED, linestyle="--", linewidth=1.0)
    ax2.set_xlabel("gap 直流", color=INK_SECONDARY)
    ax2.set_ylabel("数量", color=INK_SECONDARY)
    ax2.grid(True, color=GRID, linewidth=0.5, alpha=0.5)
    ax2.set_facecolor(SURFACE)
    fig.tight_layout()
    fig.savefig(prefix + "_periods.png", dpi=args.dpi, facecolor=SURFACE,
                bbox_inches="tight")

    # 第一个周期局部（前 600 ms），标出 gap 窗
    W = min(len(y), int(600 * fs / 1000.0))
    tw = np.arange(W) / fs * 1000.0
    fig, axes = plt.subplots(2, 1, figsize=(13, 6), sharex=True,
                             facecolor=SURFACE)
    axes[0].plot(tw, y[:W], color=BLUE, linewidth=1.0)
    axes[0].axhline(dc_med, color=RED, linestyle="--", linewidth=1.0,
                    label="估计的 gap 直流")
    axes[0].axvspan(args.gap_start_ms, args.gap_end_ms, color=GREEN_MARK,
                    alpha=0.18, linewidth=0, label="gap 估计窗")
    axes[0].set_ylabel(args.column, color=INK_SECONDARY)
    axes[0].legend(loc="upper left", frameon=False, fontsize=8)
    axes[1].plot(tw, y_dc[:W], color=BLUE, linewidth=1.0)
    axes[1].axhline(0.0, color=RED, linestyle="--", linewidth=1.0)
    axes[1].set_ylabel(args.column + "（去直流）", color=INK_SECONDARY)
    axes[1].set_xlabel("周期内时间 (ms)", color=INK_SECONDARY)
    for ax in axes:
        ax.grid(True, color=GRID, linewidth=0.5, alpha=0.5)
        ax.set_facecolor(SURFACE)
    fig.tight_layout()
    fig.savefig(prefix + "_zoom.png", dpi=args.dpi, facecolor=SURFACE,
                bbox_inches="tight")

    print(f"[INFO] 图片已保存，前缀: {prefix}_*.png")

    if not args.no_show:
        plt.show()


if __name__ == "__main__":
    main()
