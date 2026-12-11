"""提取相位起点之后的 1 s 波形并显示。

流程：
1. 读已去直流的数据；
2. 每个周期用阈值法找相位起点（复用 threshold_start.detect_start）；
3. 从起点截取 --win-ms（默认 1000 ms）的波形；
4. 输出：
   - plots/<名>_seg_stack.png    所有段堆叠（横轴=起点后时间，纵轴=段号）
   - plots/<名>_seg_overlay.png  所有段叠加 + 均值
   - plots/<名>_seg_first.png    前几个周期逐条显示（附拟合幅度）
   - data/<名>_segments.csv      每段一行（--save-csv）

用法：
    cd waveform_20261123
    python test_threshold_20261126/segments_threshold.py
    python test_threshold_20261126/segments_threshold.py --win-ms 1000 --first 8
"""

import argparse
import os

import matplotlib
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from matplotlib import font_manager

from threshold_start import detect_start
from verify_glrt import fit_sine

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
ORANGE = "#eb6834"

TWO_PI = 2.0 * np.pi


def main():
    # data_file = "rotate_with_bias_dc.csv"
    data_file = "5hz_rotate.csv"
    data_path = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                             "data", data_file)
    ap = argparse.ArgumentParser(description="提取相位起点后 1s 波形")
    ap.add_argument("csv", nargs="?", default=data_path)
    ap.add_argument("--column", default="Ib")
    ap.add_argument("--fs", type=float, default=500.0)
    ap.add_argument("--period-ms", type=float, default=2000.0)
    ap.add_argument("--send-ms", type=float, default=1000.0)
    ap.add_argument("--phi0", type=int, default=0)
    ap.add_argument("--thr", type=float, default=0.05)
    ap.add_argument("--guard-ms", type=float, default=30.0)
    ap.add_argument("--run", type=int, default=1)
    ap.add_argument("--signed", action="store_true")
    ap.add_argument("--win-ms", type=float, default=1000.0,
                    help="从起点截取的长度（默认 1000 ms）")
    ap.add_argument("--f-rot", type=float, default=1.0,
                    help="只用于给每条波形估计幅度（默认 1 Hz）")
    ap.add_argument("--first", type=int, default=8,
                    help="逐条显示前几个周期（默认 8）")
    ap.add_argument("--save-csv", action="store_true")
    ap.add_argument("--out-prefix", default=None)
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
    S = int(round(args.send_ms * fs / 1000.0))
    W = int(round(args.win_ms * fs / 1000.0))
    w = TWO_PI * args.f_rot / fs
    phi0 = args.phi0 % P
    n = (len(y) - phi0) // P
    if n <= 0:
        raise RuntimeError("没有完整周期，检查 --fs / --period-ms / --phi0")

    segs, ks, starts, idx_abs, tr = [], [], [], [], []
    for k in range(n):
        b = phi0 + k * P
        st = detect_start(y[b:b + P], fs, args.guard_ms, args.thr,
                          args.run, args.signed)
        if st < 0:
            continue
        s = b + st
        if s + W > len(y):
            continue
        segs.append(y[s:s + W])
        ks.append(k)
        starts.append(st)
        idx_abs.append(s)
        tr.append(st / S)

    if not segs:
        raise RuntimeError("没有提取到任何段，检查 --thr / --guard-ms")

    segs = np.array(segs)
    ks = np.array(ks, dtype=int)
    starts = np.array(starts, dtype=int)
    idx_abs = np.array(idx_abs, dtype=int)
    tr = np.array(tr)

    amps = np.array([
        float(np.hypot(*fit_sine(seg, np.arange(len(seg)), w)[1:]))
        for seg in segs
    ])

    print(f"[INFO] 周期 {n}，提取 {len(segs)} 段，每段 {W} 点 "
          f"({args.win_ms:g} ms)")
    print(f"[INFO] 起点相对发送周期：中位 {np.median(tr):.4f}，"
          f"范围 [{tr.min():.4f}, {tr.max():.4f}]")
    print(f"[INFO] 拟合幅度：中位 {np.median(amps):.4f}，"
          f"范围 [{amps.min():.4f}, {amps.max():.4f}]")

    base = os.path.basename(args.csv).rsplit(".", 1)[0]
    here = os.path.dirname(os.path.abspath(__file__))
    prefix = args.out_prefix or os.path.join(here, "plots", base + "_seg")
    os.makedirs(os.path.dirname(prefix), exist_ok=True)
    tw = np.arange(W) / fs * 1000.0

    # ---- 图 1：所有段堆叠 ----------------------------------------------
    fig, ax = plt.subplots(figsize=(14, 7), facecolor=SURFACE)
    vmin, vmax = np.percentile(segs, [2, 98])
    im = ax.imshow(segs, aspect="auto", cmap="viridis", vmin=vmin, vmax=vmax,
                   extent=[0, args.win_ms, len(segs), 0])
    ax.set_xlabel("相位起点后时间 (ms)", color=INK_SECONDARY)
    ax.set_ylabel("符号序号", color=INK_SECONDARY)
    ax.set_title(f"{base}：起点后 {args.win_ms:g} ms 波形（{len(segs)} 段，"
                 f"thr={args.thr:g} V，guard={args.guard_ms:g} ms）", color="k")
    fig.colorbar(im, ax=ax, label=args.column)
    fig.tight_layout()
    fig.savefig(prefix + "_stack.png", dpi=args.dpi, facecolor=SURFACE,
                bbox_inches="tight")

    # ---- 图 2：所有段叠加 + 均值 ---------------------------------------
    fig, ax = plt.subplots(figsize=(13, 4.5), facecolor=SURFACE)
    ax.plot(tw, segs.T, color=ORANGE, linewidth=0.35, alpha=0.10)
    ax.plot(tw, segs.mean(axis=0), color=RED, linewidth=1.6, label="均值")
    ax.axhline(0, color=GRID, linewidth=0.6)
    ax.set_xlabel("相位起点后时间 (ms)", color=INK_SECONDARY)
    ax.set_ylabel(args.column, color=INK_SECONDARY)
    ax.grid(True, color=GRID, linewidth=0.4, alpha=0.4)
    ax.legend(loc="upper right", frameon=False, fontsize=9)
    ax.set_facecolor(SURFACE)
    ax.set_title(f"{base}：所有段叠加（{len(segs)} 段）", color="k")
    fig.tight_layout()
    fig.savefig(prefix + "_overlay.png", dpi=args.dpi, facecolor=SURFACE,
                bbox_inches="tight")

    # ---- 图 3：前几个周期逐条 ------------------------------------------
    m = min(args.first, len(segs))
    fig, axes = plt.subplots(m, 1, figsize=(13, 1.8 * m), facecolor=SURFACE,
                             sharex=True, sharey=True)
    axes = np.atleast_1d(axes)
    for i, ax in enumerate(axes):
        ax.plot(tw, segs[i], color=BLUE, linewidth=0.9)
        ax.axhline(0, color=GRID, linewidth=0.6)
        ax.set_ylabel(args.column, fontsize=8, color=INK_SECONDARY)
        ax.set_title(f"符号 {ks[i]}：起点 {starts[i]/fs*1000:.0f} ms，"
                     f"t_ratio={tr[i]:.4f}，幅度 {amps[i]:.3f}", fontsize=9)
        ax.grid(True, color=GRID, linewidth=0.4, alpha=0.4)
        ax.set_facecolor(SURFACE)
    axes[-1].set_xlabel("相位起点后时间 (ms)", color=INK_SECONDARY)
    fig.tight_layout()
    fig.savefig(prefix + "_first.png", dpi=args.dpi, facecolor=SURFACE,
                bbox_inches="tight")

    print(f"[INFO] 图片已保存，前缀: {prefix}_*.png")

    if args.save_csv:
        meta = pd.DataFrame({
            "symbol": ks,
            "start_index": idx_abs,
            "start_ms": starts / fs * 1000.0,
            "t_ratio": tr,
            "amp": amps,
        })
        seg_df = pd.DataFrame(segs, columns=[f"s{i}" for i in range(W)])
        out = pd.concat([meta, seg_df], axis=1)
        data_dir = os.path.join(here, "data")
        os.makedirs(data_dir, exist_ok=True)
        path = os.path.join(data_dir, base + "_segments.csv")
        out.to_csv(path, index=False, float_format="%.6f")
        print(f"[INFO] 已保存: {path}  ({len(segs)} 行 × {W} 点)")

    if not args.no_show:
        plt.show()


if __name__ == "__main__":
    main()
