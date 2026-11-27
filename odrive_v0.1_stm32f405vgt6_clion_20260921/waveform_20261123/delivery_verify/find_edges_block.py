"""第一步（改进版）：用"块平均差分"找突变位置（上升沿 / 下降沿）。

单点差分 dy = y[n+1] − y[n] 对缓变的小台阶不敏感。
这里改成比较跳变前后两段均值：

    step[n] = mean(y[n : n+w]) − mean(y[n−w : n])

- 台阶高度 h 完整保留（只要窗长 w 大于过渡时间）；
- 噪声下降约 √w → 信噪比提升 √w 倍；
- 对小幅度、缓慢的沿效果最好。

输出：全信号标记图、局部放大图、沿间隔直方图，可选 CSV。

用法：
    python find_edges_block.py
    python find_edges_block.py data/16qam_with_rotate.csv --window-ms 10
    python find_edges_block.py --abs-thr 0.01 --mad-k 5 --save-csv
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


def block_step(y, w):
    """step[n] = mean(y[n:n+w]) − mean(y[n-w:n])，O(N)。"""
    y = np.asarray(y, float)
    n = len(y)
    cs = np.concatenate([[0.0], np.cumsum(y)])
    idx = np.arange(n)

    r_end = np.minimum(idx + w, n)
    r_mean = (cs[r_end] - cs[idx]) / np.maximum(r_end - idx, 1)

    l_start = np.maximum(idx - w, 0)
    l_mean = (cs[idx] - cs[l_start]) / np.maximum(idx - l_start, 1)

    return r_mean - l_mean


def detect_edges(step, fs, abs_thr, mad_k, merge_ms, min_gap_ms):
    """在块差分信号上检测沿，返回 (索引, step 值, 类型, 阈值, σ)。"""
    med = np.median(step)
    mad = np.median(np.abs(step - med))
    sigma = 1.4826 * mad if mad > 0 else np.std(step)
    thr = max(abs_thr, mad_k * sigma)

    idx = np.flatnonzero(np.abs(step) > thr)
    if len(idx) == 0:
        return (np.array([], dtype=int), np.array([]),
                np.array([], dtype=int), thr, sigma)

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

    cand = []
    for s, e in clusters:
        j = s + int(np.argmax(np.abs(step[s:e + 1])))
        cand.append((j, float(step[j])))

    min_gap = max(1, int(min_gap_ms * fs / 1000.0))
    kept = []
    for j, d in cand:
        if kept and j - kept[-1][0] < min_gap:
            if abs(d) > abs(kept[-1][1]):
                kept[-1] = (j, d)
        else:
            kept.append((j, d))

    if not kept:
        return (np.array([], dtype=int), np.array([]),
                np.array([], dtype=int), thr, sigma)

    pos = np.array([p for p, _ in kept], dtype=int)
    slope = np.array([d for _, d in kept])
    kind = np.where(slope > 0, 1, -1)
    return pos, slope, kind, thr, sigma


def estimate_phi0(y, fs, P, S, fracs, window_ms=10.0):
    """自动估计符号网格偏移 φ0（第一个周期起点所在的采样相位）。

    折叠 |step| 到周期 P，扫描 φ0，使：
        12 个候选相位处的上升强度 + 边界处的下降强度
    之和最大。
    """
    w = max(1, int(round(window_ms * fs / 1000.0)))
    step = block_step(y, w)
    n = len(step) // P
    if n < 1:
        return 0
    seg = step[:n * P].reshape(n, P)
    fold_pos = np.clip(seg, 0, None).mean(axis=0)
    fold_neg = np.clip(-seg, 0, None).mean(axis=0)
    offs = np.round(fracs * S).astype(int) % P
    score = fold_neg.copy()
    for off in offs:
        score += np.roll(fold_pos, -off)
    return int(np.argmax(score))


def main():
    data_path = "delivery_verify/data/16qam_with_rotate_180.csv"
    data_path = "data_20261125/rotate_with_bias.csv"
    parser = argparse.ArgumentParser(
        description="块平均差分找突变位置（上升沿/下降沿）")
    parser.add_argument("csv", nargs="?",
                        default= data_path)
    parser.add_argument("--column", default="Ib")
    parser.add_argument("--fs", type=float, default=500.0)
    parser.add_argument("--window-ms", type=float, default=8.0,
                        help="块平均窗口（默认 10 ms）")
    parser.add_argument("--abs-thr", type=float, default=0.05,
                        help="差分绝对阈值（默认 0.05；调低可提高灵敏度，"
                             "但会把正弦的缓慢斜率也当成沿）")
    parser.add_argument("--mad-k", type=float, default=0.0,
                        help="MAD 倍数（默认 0：只用固定阈值；"
                             "信号自身斜率会抬高 MAD，导致小沿漏检）")
    parser.add_argument("--merge-ms", type=float, default=10.0,
                        help="连续过阈值点合并窗（默认 10 ms）")
    parser.add_argument("--min-gap-ms", type=float, default=20.0,
                        help="相邻沿最小间隔（默认 20 ms）")
    parser.add_argument("--zoom-count", type=int, default=4)
    parser.add_argument("--scan", action="store_true",
                        help="打印不同窗口下的检出数量对比")
    parser.add_argument("--save-csv", action="store_true")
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

    # ---- 可选：不同窗口的检出数量对比 -----------------------------------
    if args.scan:
        print("窗口(ms)  沿数量  上升  下降")
        for wms in [0.0, 2.0, 5.0, 10.0, 20.0, 50.0]:
            w = max(1, int(round(wms * fs / 1000.0)))
            st = block_step(y, w) if w > 1 else np.diff(y, prepend=y[0])
            p, s, k, _, _ = detect_edges(st, fs, args.abs_thr, args.mad_k,
                                         args.merge_ms, args.min_gap_ms)
            print(f"{wms:7.1f}  {len(p):6d}  {int((k > 0).sum()):4d}  "
                  f"{int((k < 0).sum()):4d}")

    w = max(1, int(round(args.window_ms * fs / 1000.0)))
    step = block_step(y, w)

    pos, slope, kind, thr, sigma = detect_edges(
        step, fs, args.abs_thr, args.mad_k,
        args.merge_ms, args.min_gap_ms)

    if len(pos) == 0:
        print("[WARN] 没有检测到突变，降低 --abs-thr / --mad-k 或增大窗口")
        return

    rise = pos[kind > 0]
    fall = pos[kind < 0]
    print(f"[INFO] 块窗口 = {w} 点 ({args.window_ms:g} ms)，"
          f"σ = {sigma:.5f}，阈值 = {thr:.5f}")
    print(f"[INFO] 检出 {len(pos)} 个沿：上升 {len(rise)}，下降 {len(fall)}")
    if len(pos) > 1:
        dt = np.diff(pos) / fs
        print(f"[INFO] 沿间隔：中位数 {np.median(dt)*1000:.1f} ms，"
              f"最小 {dt.min()*1000:.1f} ms，最大 {dt.max()*1000:.1f} ms")

    print("\n前 20 个沿（时间 s / 类型 / step 值）:")
    for i in range(min(20, len(pos))):
        print(f"  {pos[i]/fs:9.3f}  {'上升' if kind[i] > 0 else '下降'}"
              f"  step={slope[i]:+.4f}")

    prefix = args.out_prefix or args.csv.rsplit(".", 1)[0] + "_blockedges"

    # ---- 图 1：全信号 + 沿 ----------------------------------------------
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

    # ---- 图 2：局部放大 ------------------------------------------------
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

    # ---- 图 3：块差分布 + 阈值 -----------------------------------------
    fig, ax = plt.subplots(figsize=(15, 3.2), facecolor=SURFACE)
    ax.plot(t, step, color=ORANGE, linewidth=0.4, label=f"块差分 (w={w})")
    ax.axhline(thr, color=RED, linestyle="--", linewidth=0.8, label="阈值")
    ax.axhline(-thr, color=RED, linestyle="--", linewidth=0.8)
    ax.set_xlabel("时间 (s)", color=INK_SECONDARY)
    ax.set_ylabel("step", color=INK_SECONDARY)
    ax.grid(True, color=GRID, linewidth=0.5, alpha=0.5)
    ax.legend(loc="upper right", frameon=False, fontsize=9)
    ax.set_facecolor(SURFACE)
    fig.tight_layout()
    fig.savefig(f"{prefix}_step.png", dpi=args.dpi,
                facecolor=SURFACE, bbox_inches="tight")

    # ---- 图 4：沿间隔直方图 --------------------------------------------
    if len(pos) > 2:
        dt = np.diff(pos) / fs * 1000.0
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
            "step": slope,
        })
        path = f"{prefix}.csv"
        out.to_csv(path, index=False)
        print(f"[INFO] 沿列表已保存: {path}")

    print(f"[INFO] 图片已保存，前缀: {prefix}_*.png")
    if not args.no_show:
        plt.show()


if __name__ == "__main__":
    main()
