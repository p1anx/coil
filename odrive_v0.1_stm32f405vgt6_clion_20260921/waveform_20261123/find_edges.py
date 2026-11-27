"""第一步：在原始信号里找突变位置（跳变沿，上升沿 + 下降沿）。

做法：
1. 读取 CSV 指定列（默认 Ib）；
2. 计算一阶差分 dy = diff(y)；
3. 用 MAD 估计噪声，阈值 = max(abs_thr, k·σ)；
4. 把连续越过阈值的采样点聚成一个"沿"，取其中 |dy| 最大的位置；
5. 按符号分类：dy > 0 上升沿，dy < 0 下降沿；
6. 输出标记图、局部放大图、沿间隔统计，可选保存 CSV。

用法：
    python find_edges.py
    python find_edges.py data/16qam_with_rotate.csv --column Ib
    python find_edges.py --abs-thr 0.08 --mad-k 6 --min-gap-ms 20
"""

import argparse

import matplotlib
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from matplotlib import font_manager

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
INK_PRIMARY = "#0b0b0b"
INK_SECONDARY = "#52514e"
BLUE = "#2a78d6"
RED = "#e34948"
ORANGE = "#eb6834"
GREEN_MARK = "#1baf7a"
GRAY = "#8a8985"


def detect_edges(y, fs, abs_thr=0.05, mad_k=6.0,
                 merge_ms=5.0, min_gap_ms=20.0):
    """返回 (沿所在的采样索引, 该处斜率 dy, 类型 +1/-1, 阈值, σ)。

    - merge_ms : 连续过阈值的点合并为一个沿
    - min_gap_ms: 两个沿相距小于该值时只保留斜率更大的
    """
    dy = np.diff(y)
    med = np.median(dy)
    mad = np.median(np.abs(dy - med))
    sigma = 1.4826 * mad if mad > 0 else np.std(dy)
    thr = max(abs_thr, mad_k * sigma)

    idx = np.flatnonzero(np.abs(dy) > thr)
    if len(idx) == 0:
        empty = np.array([], dtype=int)
        return empty, np.array([]), np.array([], dtype=int), thr, sigma

    # 1) 连续点聚成一个沿
    merge = max(1, int(merge_ms * fs / 1000.0))
    clusters = []
    start = prev = int(idx[0])
    for i in idx[1:]:
        i = int(i)
        if i - prev <= merge:
            prev = i
        else:
            clusters.append((start, prev))
            start = prev = i
    clusters.append((start, prev))

    # 2) 每个沿取 |dy| 最大处
    cand = []
    for s, e in clusters:
        j = s + int(np.argmax(np.abs(dy[s:e + 1])))
        cand.append((j, float(dy[j])))

    # 3) 相邻过近的沿只保留更强的一个
    min_gap = max(1, int(min_gap_ms * fs / 1000.0))
    kept = []
    for j, d in cand:
        if kept and j - kept[-1][0] < min_gap:
            if abs(d) > abs(kept[-1][1]):
                kept[-1] = (j, d)
        else:
            kept.append((j, d))

    if not kept:
        empty = np.array([], dtype=int)
        return empty, np.array([]), np.array([], dtype=int), thr, sigma

    pos = np.array([p for p, _ in kept], dtype=int)
    slope = np.array([d for _, d in kept])
    kind = np.where(slope > 0, 1, -1)
    return pos, slope, kind, thr, sigma


def main():
    parser = argparse.ArgumentParser(description="找信号中的突变位置（上升沿/下降沿）")
    parser.add_argument("csv", nargs="?",
                        default="data/16qam_with_rotate.csv",
                        help="输入 CSV（默认 data/16qam_with_rotate.csv）")
    parser.add_argument("--column", default="Ib", help="信号列名（默认 Ib）")
    parser.add_argument("--fs", type=float, default=500.0, help="采样率 Hz（默认 500）")
    parser.add_argument("--abs-thr", type=float, default=0.05,
                        help="差分绝对阈值下限（默认 0.05 A/采样点）")
    parser.add_argument("--mad-k", type=float, default=6.0,
                        help="MAD 倍数：thr = k·σ（默认 6）")
    parser.add_argument("--merge-ms", type=float, default=5.0,
                        help="连续过阈值点的合并窗（默认 5 ms）")
    parser.add_argument("--min-gap-ms", type=float, default=20.0,
                        help="两个沿的最小间隔（默认 20 ms）")
    parser.add_argument("--zoom-count", type=int, default=4,
                        help="局部放大窗口数量（默认 4）")
    parser.add_argument("--save-csv", action="store_true", help="保存沿列表 CSV")
    parser.add_argument("--out-prefix", default=None)
    parser.add_argument("--dpi", type=int, default=150)
    parser.add_argument("--no-show", action="store_true")
    args = parser.parse_args()

    if args.no_show:
        matplotlib.use("Agg")

    df = pd.read_csv(args.csv)
    if args.column not in df.columns:
        raise KeyError(f"CSV 中没有列 {args.column}，可用列: {list(df.columns)}")
    y = df[args.column].to_numpy(float)
    fs = args.fs
    t = np.arange(len(y)) / fs

    pos, slope, kind, thr, sigma = detect_edges(
        y, fs,
        abs_thr=args.abs_thr,
        mad_k=args.mad_k,
        merge_ms=args.merge_ms,
        min_gap_ms=args.min_gap_ms,
    )

    if len(pos) == 0:
        print("[WARN] 没有检测到突变，尝试降低 --abs-thr 或 --mad-k")
        return

    rise = pos[kind > 0]
    fall = pos[kind < 0]
    print(f"[INFO] 噪声 σ = {sigma:.5f}，差分阈值 = {thr:.5f}")
    print(f"[INFO] 检测到 {len(pos)} 个跳变沿：上升 {len(rise)}，下降 {len(fall)}")
    if len(pos) > 1:
        dt = np.diff(pos) / fs
        print(f"[INFO] 沿间隔：中位数 {np.median(dt)*1000:.1f} ms，"
              f"最小 {dt.min()*1000:.1f} ms，最大 {dt.max()*1000:.1f} ms")

    print("\n前 20 个沿（时间 s / 类型 / dy）:")
    for i in range(min(20, len(pos))):
        print(f"  {pos[i]/fs:9.3f}  {'上升' if kind[i] > 0 else '下降'}"
              f"  dy={slope[i]:+.4f}")

    prefix = args.out_prefix or args.csv.rsplit(".", 1)[0] + "_edges"

    # ---- 图 1：原信号 + 沿标记 ------------------------------------------
    fig, ax = plt.subplots(figsize=(15, 4.5), facecolor=SURFACE)
    ax.plot(t, y, color=BLUE, linewidth=0.35)
    ax.plot(pos[kind > 0] / fs, y[pos[kind > 0]], "^", color=RED,
            markersize=3, label=f"上升沿 ({len(rise)})")
    ax.plot(pos[kind < 0] / fs, y[pos[kind < 0]], "v", color=GREEN_MARK,
            markersize=3, label=f"下降沿 ({len(fall)})")
    ax.set_xlabel("时间 (s)", color=INK_SECONDARY)
    ax.set_ylabel(args.column, color=INK_SECONDARY)
    ax.grid(True, color=GRID, linewidth=0.5, alpha=0.5)
    ax.legend(loc="upper right", frameon=False, fontsize=9)
    ax.set_facecolor(SURFACE)
    fig.tight_layout()
    fig.savefig(f"{prefix}_all.png", dpi=args.dpi,
                facecolor=SURFACE, bbox_inches="tight")

    # ---- 图 2：局部放大（围绕最强的几个沿） ------------------------------
    order = np.argsort(-np.abs(slope))
    centers = []
    for i in order:
        c = pos[i] / fs
        if all(abs(c - c2) > 5.0 for c2 in centers):
            centers.append(c)
        if len(centers) >= args.zoom_count:
            break

    n = len(centers)
    fig, axes = plt.subplots(n, 1, figsize=(13, 2.6 * n), facecolor=SURFACE)
    axes = np.atleast_1d(axes)
    for ax, c in zip(axes, centers):
        lo, hi = max(0.0, c - 2.5), min(t[-1], c + 2.5)
        m = (t >= lo) & (t <= hi)
        ax.plot(t[m], y[m], color=BLUE, linewidth=1.0)
        # 用掩码画，避免索引错位
        m_pos = (pos / fs >= lo) & (pos / fs <= hi)
        ax.plot(pos[m_pos & (kind > 0)] / fs, y[pos[m_pos & (kind > 0)]], "^",
                color=RED, markersize=5, label="上升沿")
        ax.plot(pos[m_pos & (kind < 0)] / fs, y[pos[m_pos & (kind < 0)]], "v",
                color=GREEN_MARK, markersize=5, label="下降沿")
        ax.set_xlim(lo, hi)
        ax.grid(True, color=GRID, linewidth=0.6, alpha=0.6)
        ax.set_facecolor(SURFACE)
        ax.legend(loc="upper right", frameon=False, fontsize=8)
    axes[-1].set_xlabel("时间 (s)", color=INK_SECONDARY)
    fig.tight_layout()
    fig.savefig(f"{prefix}_zoom.png", dpi=args.dpi,
                facecolor=SURFACE, bbox_inches="tight")

    # ---- 图 3：沿间隔直方图 ---------------------------------------------
    if len(pos) > 2:
        dt = np.diff(pos) / fs * 1000.0   # ms
        fig, ax = plt.subplots(figsize=(9, 3.2), facecolor=SURFACE)
        ax.hist(dt, bins=80, color=BLUE, alpha=0.8)
        ax.set_xlabel("相邻沿间隔 (ms)", color=INK_SECONDARY)
        ax.set_ylabel("数量", color=INK_SECONDARY)
        ax.grid(True, color=GRID, linewidth=0.5, alpha=0.5)
        ax.set_facecolor(SURFACE)
        fig.tight_layout()
        fig.savefig(f"{prefix}_interval_hist.png", dpi=args.dpi,
                    facecolor=SURFACE, bbox_inches="tight")

    if args.save_csv:
        out = pd.DataFrame({
            "index": pos,
            "time_s": pos / fs,
            "type": np.where(kind > 0, "rise", "fall"),
            "dy": slope,
        })
        path = f"{prefix}.csv"
        out.to_csv(path, index=False)
        print(f"[INFO] 沿列表已保存: {path}")

    print(f"[INFO] 图片已保存，前缀: {prefix}_*.png")
    if not args.no_show:
        plt.show()


if __name__ == "__main__":
    main()
