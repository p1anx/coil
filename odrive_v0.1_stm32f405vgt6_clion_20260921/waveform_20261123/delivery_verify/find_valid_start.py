"""找到每个周期里"有效数据"的起点，并截取其后 1s 信号。

适用：换了新数据后，原来基于 12 候选相位的 GLRT 无法定位台阶；
这里改用**数据驱动**的方法：

1. 每个周期（默认 2s，phi0=0）先取边界后 10~40ms 的平段中值作为基线；
2. 阈值 = max(abs_thr, k × 基线段的 std)；
3. 从 40ms 之后找第一次连续 N 个点 |y − 基线| > 阈值的位置，
   作为该周期的"有效数据起点"（即幅度台阶）；
4. 从该起点截取 1s；
5. 按"离最近的标准相位"分组绘图。

用法：
    python find_valid_start.py data/16qam_with_rotate_180.csv
    python find_valid_start.py --abs-thr 0.07 --base-start-ms 10 --base-end-ms 40
"""

import argparse
import os
import sys

import matplotlib
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from matplotlib import font_manager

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
ORANGE = "#eb6834"
GREEN_MARK = "#1baf7a"
GRAY = "#8a8985"

TWO_PI = 2.0 * np.pi
FRACS = np.array([0.0512, 0.125, 0.1988, 0.3012, 0.375, 0.4488,
                  0.5512, 0.625, 0.6988, 0.8012, 0.875, 0.9488])


def find_starts(y, fs, P, base_start_ms=10.0, base_end_ms=40.0,
                abs_thr=0.07, k_sigma=5.0, run=4, search_start_ms=40.0):
    """返回每个周期的 (起点索引, 起点相对周期/m s, 基线, 阈值)。"""
    b0 = int(round(base_start_ms * fs / 1000.0))
    b1 = int(round(base_end_ms * fs / 1000.0))
    s0 = int(round(search_start_ms * fs / 1000.0))
    out = []
    for k in range(len(y) // P):
        b = k * P
        base = float(np.median(y[b + b0:b + b1]))
        thr = max(abs_thr, k_sigma * float(np.std(y[b + b0:b + b1])))
        seg = y[b:b + P] - base
        above = np.abs(seg) > thr
        run_cnt = 0
        idx = -1
        for i in range(s0, len(above)):
            if above[i]:
                run_cnt += 1
                if run_cnt >= run:
                    idx = i - (run - 1)
                    break
            else:
                run_cnt = 0
        out.append((k, b + idx if idx >= 0 else -1, idx, base, thr))
    return out


def main():
    data_path = "delivery_verify/data/16qam_with_rotate_180.csv"

    data_path = "data_20261125/rotate_with_bias.csv"
    parser = argparse.ArgumentParser(description="找有效数据起点并截取 1s")
    parser.add_argument("csv", nargs="?",
                        default=data_path)
    parser.add_argument("--column", default="Ib")
    parser.add_argument("--fs", type=float, default=500.0)
    parser.add_argument("--period-ms", type=float, default=2000.0)
    parser.add_argument("--win-ms", type=float, default=1000.0,
                        help="从起点截取的长度（默认 1000ms）")
    parser.add_argument("--phi0", type=int, default=0,
                        help="第一个周期起点的采样位置（默认 0）")
    parser.add_argument("--base-start-ms", type=float, default=20.0)
    parser.add_argument("--base-end-ms", type=float, default=80.0)
    parser.add_argument("--abs-thr", type=float, default=0.07)
    parser.add_argument("--k-sigma", type=float, default=5.0)
    parser.add_argument("--run", type=int, default=4,
                        help="连续超过阈值的点数（默认 4）")
    parser.add_argument("--delay-ms", type=float, default=0.0,
                        help="起点之后再延迟多少毫秒开始截取")
    parser.add_argument("--out-prefix", default=None)
    parser.add_argument("--save-csv", action="store_true")
    parser.add_argument("--dpi", type=int, default=150)
    parser.add_argument("--no-show", action="store_true")
    args = parser.parse_args()

    if args.no_show:
        matplotlib.use("Agg")

    df = pd.read_csv(args.csv)
    if args.column not in df.columns:
        raise KeyError(f"CSV 中没有列 {args.column}")
    y = df[args.column].to_numpy(float)
    fs = args.fs
    P = int(round(args.period_ms * fs / 1000.0))
    W = int(round(args.win_ms * fs / 1000.0))
    phi0 = args.phi0 % P
    t = np.arange(len(y)) / fs

    base = args.csv.rsplit(".", 1)[0]
    prefix = args.out_prefix or os.path.join(
        "plots", os.path.basename(args.csv).rsplit(".", 1)[0] + "_valid")
    os.makedirs(os.path.dirname(prefix) or ".", exist_ok=True)

    # 用 phi0 偏移后的数据做周期切分
    res = find_starts(y[phi0:], fs, P, args.base_start_ms, args.base_end_ms,
                      args.abs_thr, args.k_sigma, args.run)
    ok = [(k, st, rel, b, thr) for (k, st, rel, b, thr) in res if st >= 0]
    print(f"[INFO] 周期数 {len(res)}，找到起点 {len(ok)}")

    starts_abs = np.array([st + phi0 for _, st, _, _, _ in ok])
    rel_ms = np.array([rel / fs * 1000.0 for _, _, rel, _, _ in ok])
    # 离最近标准相位的误差
    d = np.min(np.abs(rel_ms[:, None] - FRACS[None, :] * 1000.0), axis=1)
    print(f"[INFO] 起点相对周期位置：中位数 {np.median(rel_ms):.0f} ms，"
          f"距离最近候选：中位数 {np.median(d):.0f} ms，"
          f"≤30ms {np.mean(d <= 30)*100:.1f}%")

    # 截取 1s 段（可加延迟）
    dly = int(round(args.delay_ms * fs / 1000.0))
    segs = []
    for st in starts_abs:
        s = st + dly
        seg = y[s:s + W]
        if len(seg) == W:
            segs.append(seg)
    segs = np.array(segs)
    print(f"[INFO] 截取到 {len(segs)} 段 1s 信号")

    # ---- 图 1：全信号 + 起点 ---------------------------------------------
    fig, ax = plt.subplots(figsize=(16, 4.2), facecolor=SURFACE)
    ax.plot(t, y, color=BLUE, linewidth=0.3)
    ax.plot(starts_abs / fs, y[starts_abs], "^", color=RED, markersize=3,
            label=f"有效数据起点 ({len(starts_abs)})")
    ax.set_xlabel("时间 (s)", color=INK_SECONDARY)
    ax.set_ylabel(args.column, color=INK_SECONDARY)
    ax.grid(True, color=GRID, linewidth=0.5, alpha=0.5)
    ax.legend(loc="upper right", frameon=False, fontsize=9)
    ax.set_facecolor(SURFACE)
    fig.tight_layout()
    fig.savefig(f"{prefix}_starts.png", dpi=args.dpi,
                facecolor=SURFACE, bbox_inches="tight")

    # ---- 图 2：局部放大（前 4 个周期） -----------------------------------
    n_show = min(4, len(ok))
    fig, axes = plt.subplots(n_show, 1, figsize=(13, 2.6 * n_show),
                             facecolor=SURFACE)
    axes = np.atleast_1d(axes)
    for ax, (k, st, rel, b, thr) in zip(axes, ok[:n_show]):
        lo = phi0 + k * P
        hi = min(len(y), lo + P)
        tt = (np.arange(hi - lo)) / fs * 1000.0
        ax.plot(tt, y[lo:hi], color=BLUE, linewidth=1.0)
        ax.axhline(b, color=GRAY, linestyle="--", linewidth=0.8,
                   label="基线")
        ax.axhline(b + thr, color=RED, linestyle=":", linewidth=0.8,
                   label="阈值")
        ax.axvline(rel / fs * 1000.0, color=ORANGE, linewidth=1.6,
                   label="起点")
        ax.set_xlim(0, tt[-1])
        ax.grid(True, color=GRID, linewidth=0.5, alpha=0.5)
        ax.set_facecolor(SURFACE)
        ax.set_ylabel(args.column, color=INK_SECONDARY)
        ax.set_title(f"周期 {k}：起点 {rel/fs*1000:.0f} ms", fontsize=9)
        if k == ok[0][0]:
            ax.legend(loc="upper right", frameon=False, fontsize=8)
    axes[-1].set_xlabel("周期内时间 (ms)", color=INK_SECONDARY)
    fig.tight_layout()
    fig.savefig(f"{prefix}_zoom.png", dpi=args.dpi,
                facecolor=SURFACE, bbox_inches="tight")

    # ---- 图 3：截取的 1s 段叠加 -----------------------------------------
    tw = np.arange(W) / fs * 1000.0
    fig, ax = plt.subplots(figsize=(13, 4.5), facecolor=SURFACE)
    ax.plot(tw, segs.T, color=ORANGE, linewidth=0.4, alpha=0.12)
    ax.plot(tw, segs.mean(axis=0), color=RED, linewidth=1.8, label="均值")
    ax.set_xlabel("相对起点的时间 (ms)", color=INK_SECONDARY)
    ax.set_ylabel(args.column, color=INK_SECONDARY)
    ax.grid(True, color=GRID, linewidth=0.5, alpha=0.5)
    ax.legend(loc="upper right", frameon=False, fontsize=9)
    ax.set_facecolor(SURFACE)
    fig.tight_layout()
    fig.savefig(f"{prefix}_segments.png", dpi=args.dpi,
                facecolor=SURFACE, bbox_inches="tight")

    # ---- 图 4：按最近的标准相位分组 -------------------------------------
    ph_idx = np.argmin(np.abs(rel_ms[:, None] - FRACS[None, :] * 1000.0),
                       axis=1)
    fig, axes = plt.subplots(4, 3, figsize=(15, 9.5), facecolor=SURFACE,
                             sharex=True, sharey=True)
    axes = axes.ravel()
    for j, ax in enumerate(axes):
        m = ph_idx == j
        if m.any():
            ax.plot(tw, segs[m].T, color=BLUE, linewidth=0.35, alpha=0.2)
            ax.plot(tw, segs[m].mean(axis=0), color=RED, linewidth=1.3)
            ax.set_title(f"相位 {FRACS[j]:.3f}（n={int(m.sum())}）", fontsize=9)
        else:
            ax.set_title(f"相位 {FRACS[j]:.3f}（n=0）", fontsize=9)
        ax.grid(True, color=GRID, linewidth=0.5, alpha=0.5)
        ax.set_facecolor(SURFACE)
    for ax in axes:
        ax.set_xlabel("相对起点的时间 (ms)", fontsize=8, color=INK_SECONDARY)
    fig.tight_layout()
    fig.savefig(f"{prefix}_by_phase.png", dpi=args.dpi,
                facecolor=SURFACE, bbox_inches="tight")

    # ---- CSV --------------------------------------------------------------
    if args.save_csv:
        os.makedirs("data", exist_ok=True)
        meta = pd.DataFrame({
            "period": [k for k, *_ in ok],
            "start_index": starts_abs,
            "start_ms_in_period": rel_ms,
            "nearest_phase_frac": FRACS[ph_idx],
            "dist_ms": d,
        })
        seg_df = pd.DataFrame(segs, columns=[f"s{i}" for i in range(W)])
        out = pd.concat([meta, seg_df], axis=1)
        path = os.path.join("data",
                            os.path.basename(args.csv).rsplit(".", 1)[0]
                            + "_valid_start.csv")
        out.to_csv(path, index=False)
        print(f"[INFO] 已保存: {path}")

    print(f"[INFO] 图片已保存，前缀: {prefix}_*.png")
    if not args.no_show:
        plt.show()


if __name__ == "__main__":
    main()
