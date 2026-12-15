"""第一步（验证版）：已知时序先验 + 块差分，验证/补全跳变沿。

已知结构（每个符号 1 个发送周期 + 1 个保持周期）：
- 符号起点（周期边界）：幅度从上一符号的目标值跌回 0 → 一个**下降沿**；
- 符号内的相位时刻 t_ratio：幅度从 0 跳到目标值 → 一个**上升沿**；
- t_ratio 只可能取 12 个已知相位之一（标准方形 16-QAM）。

本脚本把"块平均差分"作为阶跃强度，把 12 个相位 + 周期边界作为先验：
1. 计算块差分 step[n]；
2. 分别折叠出"上升强度"与"下降强度"曲线；
3. 扫描网格偏移 φ0：让 12 个候选相位上的上升强度 + 边界上的下降强度最大；
4. 每个符号只在先验位置上取沿；
5. 与自由检测对比：确认、漏检、网格外误检、先验补回的弱沿。

用法：
    python verify_edges_prior.py
    python verify_edges_prior.py data/rotate_with_180_both_bias_dc.csv --symbol-ms 2000
    python verify_edges_prior.py --save-csv
"""

import argparse
import os
import sys

import matplotlib
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from matplotlib import font_manager

# 与本文件同目录的 find_edges_block.py（-I 模式下需手动加入 sys.path）
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from find_edges_block import block_step, detect_edges


def trend_free_step(y, w):
    """对线性趋势不敏感的台阶检测（对比块差分）。

        step[n] = M2 − (2·M1 − M0)

      M0 = mean(y[n−2w : n−w])
      M1 = mean(y[n−w : n])
      M2 = mean(y[n : n+w])

    正弦的线性斜率会被 2·M1 − M0 预测掉（step≈0）；
    真正的台阶在 M2 与 M1 之间出现，step≈阶跃高度。
    """
    y = np.asarray(y, float)
    n = len(y)
    cs = np.concatenate([[0.0], np.cumsum(y)])
    idx = np.arange(n)

    def bmean(a, b):
        a = np.clip(a, 0, n)
        b = np.clip(b, 0, n)
        return (cs[b] - cs[a]) / np.maximum(b - a, 1)

    m2 = bmean(idx, idx + w)
    m1 = bmean(idx - w, idx)
    m0 = bmean(idx - 2 * w, idx - w)
    return m2 - 2.0 * m1 + m0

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

TWO_PI = 2.0 * np.pi
PI = np.pi


def standard_16qam_phase_fracs():
    """标准方形 16-QAM 的 12 个相位（t_ratio = θ/2π），升序。"""
    a13 = np.arctan(1.0 / 3.0)
    a3 = np.arctan(3.0)
    fracs = [
        0.125, 0.375, 0.625, 0.875,
        a13 / TWO_PI, a3 / TWO_PI,
        (PI - a3) / TWO_PI, (PI - a13) / TWO_PI,
        (PI + a13) / TWO_PI, (PI + a3) / TWO_PI,
        (TWO_PI - a3) / TWO_PI, (TWO_PI - a13) / TWO_PI,
    ]
    return np.array(sorted(fracs))


def build_sequence(kind="std"):
    """已知发送序列（按固件星座表顺序，t_ratio = θ/2π）。

    std  : qam16_constellation 的 16 个符号
    alt  : qam16_constellation_alt（>0.5 的相位减 0.5）
    both : std/alt 交错（debug_coil_16qam_both）
    """
    a13 = np.arctan(1.0 / 3.0)
    a3 = np.arctan(3.0)
    f13 = a13 / TWO_PI
    f3 = a3 / TWO_PI
    fm3 = (PI - a3) / TWO_PI
    fm13 = (PI - a13) / TWO_PI
    std = [0.125, 0.125, 0.375, 0.375, 0.625, 0.625, 0.875, 0.875,
           f13, f3, fm3, fm13,
           (PI + a13) / TWO_PI, (PI + a3) / TWO_PI,
           (TWO_PI - a3) / TWO_PI, (TWO_PI - a13) / TWO_PI]
    alt = [0.125, 0.125, 0.375, 0.375, 0.125, 0.125, 0.375, 0.375,
           f13, f3, fm3, fm13, f13, f3, fm3, fm13]

    if kind == "std":
        return np.array(std)
    if kind == "alt":
        return np.array(alt)
    if kind == "uniform":
        # 旧版：12 个相位均匀分布 k/12
        return np.array([k / 12.0 for k in range(12)]
                        + [1 / 12.0, 4 / 12.0, 7 / 12.0, 10 / 12.0])
    out = []
    for s, a in zip(std, alt):
        out.extend([s, a])
    return np.array(out)


def main():
    parser = argparse.ArgumentParser(
        description="已知时序先验 + 块差分，验证跳变沿")
    parser.add_argument("csv", nargs="?",
                        default="data/rotate_with_bias_dc.csv")
    parser.add_argument("--column", default="Ib")
    parser.add_argument("--fs", type=float, default=500.0)
    parser.add_argument("--symbol-ms", type=float, default=2000.0,
                        help="符号周期（默认 2000 ms = 发送 1000 + 保持 1000）")
    parser.add_argument("--send-ms", type=float, default=1000.0,
                        help="发送周期（相位 t_ratio 的基准，默认 1000 ms）")
    parser.add_argument("--window-ms", type=float, default=10.0,
                        help="台阶检测窗口（默认 10 ms）")
    parser.add_argument("--detector", choices=["block", "trendfree"], default="block",
                        help="台阶检测器：block=块差分（默认，本数据上更准），"
                             "trendfree=线性趋势无关（实验性）")
    parser.add_argument("--tol-ms", type=float, default=10.0,
                        help="候选位置允许的抖动（默认 25 ms，块差分峰值会比真实沿晚约半个窗）")
    parser.add_argument("--free-thr", type=float, default=0.05,
                        help="自由检测阈值（默认 0.05）")
    parser.add_argument("--prior-thr", type=float, default=0.02,
                        help="先验检测强度门限（默认 0.02）")
    parser.add_argument("--phi0", type=int, default=0,
                        help="网格偏移（采样点）。默认 0：数据第一个点就是周期起点；"
                             "传 -1 则从数据自动估计")
    parser.add_argument("--max-symbols", type=int, default=0)
    parser.add_argument("--sequence",
                        choices=["std", "alt", "both", "uniform"], default="std",
                        help="已知发送序列：std=原星座表，alt=alt 表，both=交错，"
                             "uniform=旧版均匀 12 相位（默认 std）")
    parser.add_argument("--seq-offset", type=int, default=-1,
                        help="已知序列起始偏移（默认 -1 = 自动搜索最佳对齐）")
    parser.add_argument("--match-tol-ms", type=float, default=40.0,
                        help="期望/检测匹配的时间容差（默认 40 ms）")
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

    # ---- 1) 台阶检测 ------------------------------------------------------
    w = max(1, int(round(args.window_ms * fs / 1000.0)))
    if args.detector == "trendfree":
        step = trend_free_step(y, w)
    else:
        step = block_step(y, w)

    # ---- 2) 折叠出上升/下降强度，估计网格 --------------------------------
    P = int(round(args.symbol_ms * fs / 1000.0))
    if P < 10:
        raise ValueError("符号周期太小")
    n_period = len(step) // P
    if n_period < 1:
        raise RuntimeError("数据不足一个符号周期")

    seg = step[: n_period * P].reshape(n_period, P)
    fold_pos = np.mean(np.maximum(seg, 0.0), axis=0)    # 上升强度
    fold_neg = np.mean(np.maximum(-seg, 0.0), axis=0)   # 下降强度

    fracs = standard_16qam_phase_fracs()
    # 相位 t_ratio 的基准是"发送周期"(--send-ms)，不是整个符号周期
    send_len = args.send_ms * fs / 1000.0
    offsets = np.round(fracs * send_len).astype(int) % P

    # 网格偏移：
    #   - 数据已预处理（第一个点 = 周期起点）时，phi0 = 0；
    #   - 传 --phi0 -1 时退回从数据自动估计。
    if args.phi0 >= 0:
        phi0 = args.phi0 % P
    else:
        # 12 个相位处应出现上升沿，相位 0（周期边界）处应出现下降沿
        score = fold_neg.copy()          # 边界下降
        for off in offsets:
            score += np.roll(fold_pos, -off)
        phi0 = int(np.argmax(score))
    cand = (phi0 + offsets) % P

    print(f"[INFO] 符号周期 = {P} 点 ({args.symbol_ms:g} ms)，"
          f"网格偏移 φ0 = {phi0} ({phi0/fs*1000:.2f} ms)")
    print(f"[INFO] 相位候选 (t_ratio): {np.round(fracs, 4).tolist()}")
    print(f"[INFO] 候选位置 (周期内 ms): "
          f"{np.round(cand / fs * 1000.0, 1).tolist()}")

    # ---- 3) 自由检测（对比基准） ----------------------------------------
    free_pos, free_step, free_kind, _, _ = detect_edges(
        step, fs, abs_thr=args.free_thr, mad_k=0.0,
        merge_ms=10.0, min_gap_ms=20.0)
    free_t = free_pos / fs
    free_rise = free_pos[free_kind > 0]
    free_fall = free_pos[free_kind < 0]
    print(f"[INFO] 自由检测：{len(free_pos)} 个沿 "
          f"(上升 {len(free_rise)} / 下降 {len(free_fall)})")

    # ---- 4) 先验检测 ------------------------------------------------------
    tol = max(1, int(args.tol_ms * fs / 1000.0))
    n_sym = (len(step) - phi0) // P
    if args.max_symbols > 0:
        n_sym = min(n_sym, args.max_symbols)

    def local_max(idx, lo, hi):
        lo, hi = max(0, lo), min(len(step), hi)
        if hi <= lo:
            return None
        k = int(np.argmax(np.abs(step[lo:hi])))
        return lo + k, float(step[lo + k])

    rec = []   # (symbol, phase_idx, rel_ms, rise_step, fall_step, valid)
    for k in range(n_sym):
        base = phi0 + k * P

        # 符号内相位沿：12 个候选里取最大的"上升"台阶
        best = None
        for j, c in enumerate(cand):
            r = local_max(c, base + c - tol, base + c + tol + 1)
            if r is None:
                continue
            p, v = r
            if best is None or v > best[1]:
                best = (j, v, p)
        if best is None:
            continue

        # 周期边界：相位 0 处的下降台阶
        b = local_max(0, base - tol, base + tol + 1)
        fall = min(0.0, b[1]) if b is not None else 0.0

        j, v, p = best
        ok = v >= args.prior_thr
        rec.append((k, j, (p - base) / fs * 1000.0, v, fall, ok))

    n_ok = sum(1 for r in rec if r[5])
    n_ph = sum(1 for r in rec if r[3] >= args.prior_thr)
    n_bd = sum(1 for r in rec if r[4] <= -args.prior_thr)
    print(f"[INFO] 先验检测：处理 {len(rec)} 个符号，"
          f"相位上升沿达标 {n_ph}，边界下降沿达标 {n_bd}")

    # ---- 4b) 已知序列 vs 检测序列 ----------------------------------------
    ks = np.array([r[0] for r in rec], dtype=int)
    js = np.array([r[1] for r in rec], dtype=int)
    rels = np.array([r[2] for r in rec])
    oks = np.array([r[5] for r in rec], dtype=bool)
    det_frac = fracs[js]

    seq = build_sequence(args.sequence)

    def eval_offset(off):
        exp = seq[(ks + off) % len(seq)]
        m = np.isclose(det_frac, exp, atol=1e-3)
        return int(m.sum()), exp, m

    if args.seq_offset >= 0:
        off = args.seq_offset
        n_match, exp_frac, match = eval_offset(off)
    else:
        best = max(range(len(seq)), key=lambda o: eval_offset(o)[0])
        off = best
        n_match, exp_frac, match = eval_offset(off)

    total = len(rec)
    print(f"[INFO] 已知序列 ({args.sequence}) 起始偏移 = {off}，"
          f"匹配 {n_match}/{total} ({100.0*n_match/max(total,1):.1f}%)")
    if n_match < total:
        bad = np.flatnonzero(~match)[:10]
        print("[INFO] 前 10 个不匹配（符号 / 期望 t_ratio / 检测 t_ratio）:")
        for i in bad:
            print(f"   {ks[i]:4d}  {exp_frac[i]:.4f}  {det_frac[i]:.4f}")


    # ---- 5) 与自由检测对比 ------------------------------------------------
    tol_t = args.tol_ms / 1000.0
    cand_t = np.array([(phi0 + k * P + c) / fs
                       for k in range(n_sym) for c in cand])
    bd_t = np.array([(phi0 + k * P) / fs for k in range(n_sym)])

    def match_rate(edges, grid):
        if len(edges) == 0 or len(grid) == 0:
            return 0, len(edges)
        m = 0
        for e in edges:
            if np.min(np.abs(grid - e)) <= tol_t:
                m += 1
        return m, len(edges)

    mr, nr = match_rate(free_rise / fs, cand_t)
    mf, nf = match_rate(free_fall / fs, bd_t)
    print(f"[INFO] 自由上升沿命中相位网格：{mr}/{nr}")
    print(f"[INFO] 自由下降沿命中周期边界：{mf}/{nf}")
    print(f"[INFO] 自由检测中不在任何先验位置上的："
          f"{int((nr - mr) + (nf - mf))} 个（疑似误检）")

    # 先验找到、但自由检测漏掉的弱沿
    recovered = 0
    for k, j, _, v, _, ok in rec:
        if not ok:
            continue
        p = phi0 + k * P + cand[j]
        if np.min(np.abs(free_pos - p)) > tol:
            recovered += 1
    print(f"[INFO] 先验补回的弱上升沿：{recovered}")

    # ---- 6) 输出 ----------------------------------------------------------
    prefix = args.out_prefix or args.csv.rsplit(".", 1)[0] + "_prior"
    period_ms = np.arange(P) / fs * 1000.0

    # 图 1：折叠强度 + 候选位置 + 边界
    fig, ax = plt.subplots(figsize=(13, 3.8), facecolor=SURFACE)
    ax.plot(period_ms, fold_pos, color=BLUE, linewidth=1.2,
            label="折叠上升强度")
    ax.plot(period_ms, fold_neg, color=GREEN_MARK, linewidth=1.2,
            label="折叠下降强度")
    for i, c in enumerate(cand):
        ax.axvline(c / fs * 1000.0, color=RED, linestyle="--",
                   linewidth=0.9, alpha=0.7,
                   label="12 个相位候选" if i == 0 else None)
    ax.axvline(phi0 / fs * 1000.0, color=ORANGE, linewidth=1.6,
               label="周期边界 φ0")
    ax.set_xlabel("周期内时间 (ms)", color=INK_SECONDARY)
    ax.set_ylabel("强度均值", color=INK_SECONDARY)
    ax.grid(True, color=GRID, linewidth=0.5, alpha=0.5)
    ax.legend(loc="upper right", frameon=False, fontsize=9)
    ax.set_facecolor(SURFACE)
    fig.tight_layout()
    fig.savefig(f"{prefix}_folded.png", dpi=args.dpi,
                facecolor=SURFACE, bbox_inches="tight")

    # 图 2：几个符号放大
    n_show = min(4, n_sym)
    show_idx = np.linspace(0, n_sym - 1, n_show).astype(int)
    fig, axes = plt.subplots(n_show, 1, figsize=(13, 2.6 * n_show),
                             facecolor=SURFACE)
    axes = np.atleast_1d(axes)
    for ax, k in zip(axes, show_idx):
        lo = phi0 + k * P
        hi = min(len(y), lo + P)
        tt = np.arange(hi - lo) / fs * 1000.0
        ax.plot(tt, y[lo:hi], color=BLUE, linewidth=1.0)
        for c in cand:
            ax.axvline(c / fs * 1000.0, color=RED, linestyle=":",
                       linewidth=0.8, alpha=0.5)
        ax.axvline(0, color=ORANGE, linewidth=1.2, alpha=0.8)
        m_free = (free_pos >= lo) & (free_pos < hi)
        ax.plot((free_pos[m_free] - lo) / fs * 1000.0,
                y[free_pos[m_free]], "o", mfc="none", mec=GRAY,
                markersize=5, label="自由检测")
        for kk, j, rel, v, fall, ok in rec:
            if kk != k:
                continue
            color = ORANGE if ok else GRAY
            ax.axvline(rel, color=color, linewidth=1.6, alpha=0.9)
            ax.plot(rel, y[lo + int(rel / 1000.0 * fs)], "^",
                    color=color, markersize=6)
            # 标注：该沿距离周期起点(0 ms)的时间
            ax.annotate("", xy=(rel, 0.88), xytext=(0, 0.88),
                        xycoords=ax.get_xaxis_transform(),
                        arrowprops=dict(arrowstyle="<->", color=color, lw=1.0))
            ax.text(rel + 12, 0.90,
                    f"Δ={rel:.0f} ms\n"
                    f"t_ratio={rel/args.send_ms:.3f}（标称 {fracs[j]:.3f}）",
                    transform=ax.get_xaxis_transform(),
                    ha="left", va="bottom", fontsize=8, color=color)
        # 给顶部标注留空间
        ymin, ymax = ax.get_ylim()
        ax.set_ylim(ymin, ymax + 0.18 * (ymax - ymin))
        ax.set_xlim(0, tt[-1])
        ax.grid(True, color=GRID, linewidth=0.5, alpha=0.5)
        ax.set_ylabel(args.column, color=INK_SECONDARY)
        ax.set_title(f"符号 {k}", color=INK_PRIMARY, fontsize=10)
        ax.set_facecolor(SURFACE)
        if k == show_idx[0]:
            ax.legend(loc="upper right", frameon=False, fontsize=8)
    axes[-1].set_xlabel("符号内时间 (ms)", color=INK_SECONDARY)
    fig.tight_layout()
    fig.savefig(f"{prefix}_zoom.png", dpi=args.dpi,
                facecolor=SURFACE, bbox_inches="tight")

    # 图 2b：全信号 + 已知序列 + 检测序列
    bd_idx = phi0 + ks * P
    det_idx = bd_idx + np.round(rels / 1000.0 * fs).astype(int)
    exp_idx = bd_idx + np.round(exp_frac * args.send_ms * fs / 1000.0).astype(int)
    keep = ((det_idx >= 0) & (det_idx < len(y))
            & (exp_idx >= 0) & (exp_idx < len(y))
            & (bd_idx < len(y)))
    bd_idx, det_idx, exp_idx = bd_idx[keep], det_idx[keep], exp_idx[keep]
    oks_k, match_k = oks[keep], match[keep]

    fig, ax = plt.subplots(figsize=(16, 4.8), facecolor=SURFACE)
    ax.plot(t, y, color=BLUE, linewidth=0.3, label=args.column)
    ax.plot(bd_idx / fs, y[bd_idx], "v", color=GREEN_MARK, markersize=2.5,
            label=f"边界下降沿 ({len(bd_idx)})")
    # 已知序列：期望相位位置
    ax.plot(exp_idx / fs, y[exp_idx], "x", color=INK_PRIMARY, markersize=4,
            markeredgewidth=0.8, label=f"已知序列相位 ({len(exp_idx)})")
    # 检测序列：匹配=绿色，不匹配=红色
    ax.plot(det_idx[match_k] / fs, y[det_idx[match_k]], "^", color=ORANGE,
            markersize=3.2, label=f"检测·匹配 ({int(match_k.sum())})")
    ax.plot(det_idx[~match_k] / fs, y[det_idx[~match_k]], "^", color=RED,
            markersize=4.2, label=f"检测·不匹配 ({int((~match_k).sum())})")
    ax.plot(det_idx[~oks_k] / fs, y[det_idx[~oks_k]], "o", mfc="none",
            mec=GRAY, markersize=4, label=f"弱沿 ({int((~oks_k).sum())})")
    ax.set_xlabel("时间 (s)", color=INK_SECONDARY)
    ax.set_ylabel(args.column, color=INK_SECONDARY)
    ax.grid(True, color=GRID, linewidth=0.5, alpha=0.5)
    ax.legend(loc="upper right", frameon=False, fontsize=8, ncol=2)
    ax.set_facecolor(SURFACE)
    fig.tight_layout()
    fig.savefig(f"{prefix}_all_points.png", dpi=args.dpi,
                facecolor=SURFACE, bbox_inches="tight")

    # 图 2c：已知序列 vs 检测序列（逐符号对照）
    fig, ax = plt.subplots(figsize=(16, 3.6), facecolor=SURFACE)
    ax.step(ks, exp_frac, where="mid", color=BLUE, linewidth=1.0,
            label=f"已知序列 ({args.sequence}, offset={off})")
    ax.plot(ks, det_frac, "o", color=ORANGE, markersize=3.2,
            label="检测序列")
    ax.plot(ks[~match], det_frac[~match], "o", mfc="none", mec=RED,
            markersize=8, markeredgewidth=1.4, label="不匹配")
    ax.set_xlabel("符号序号", color=INK_SECONDARY)
    ax.set_ylabel("t_ratio", color=INK_SECONDARY)
    ax.set_ylim(-0.02, 1.02)
    ax.grid(True, color=GRID, linewidth=0.5, alpha=0.5)
    ax.legend(loc="upper right", frameon=False, fontsize=9)
    ax.set_facecolor(SURFACE)
    ax2 = ax.twinx()
    ax2.set_ylim(-0.02 * 360, 1.02 * 360)
    ax2.set_ylabel("相位 (°)", color=INK_SECONDARY)
    ax2.tick_params(colors=INK_SECONDARY)
    fig.tight_layout()
    fig.savefig(f"{prefix}_sequence.png", dpi=args.dpi,
                facecolor=SURFACE, bbox_inches="tight")

    # 图 3：选中的相位分布
    js = np.array([r[1] for r in rec])
    if len(js):
        fig, ax = plt.subplots(figsize=(10, 3.0), facecolor=SURFACE)
        counts = np.bincount(js, minlength=len(cand))
        ax.bar(np.arange(len(cand)), counts, color=BLUE, alpha=0.85)
        ax.set_xticks(np.arange(len(cand)))
        ax.set_xticklabels([f"{f*360:.1f}°" for f in fracs],
                           rotation=45, fontsize=8)
        ax.set_xlabel("候选相位", color=INK_SECONDARY)
        ax.set_ylabel("出现次数", color=INK_SECONDARY)
        ax.grid(True, color=GRID, linewidth=0.5, alpha=0.5, axis="y")
        ax.set_facecolor(SURFACE)
        fig.tight_layout()
        fig.savefig(f"{prefix}_phase_hist.png", dpi=args.dpi,
                    facecolor=SURFACE, bbox_inches="tight")

    if args.save_csv:
        out = pd.DataFrame({
            "symbol": [r[0] for r in rec],
            "cand_index": [r[1] for r in rec],
            "phase_frac": [fracs[r[1]] for r in rec],
            "rel_ms": [r[2] for r in rec],
            "rise_step": [r[3] for r in rec],
            "fall_step": [r[4] for r in rec],
            "valid": [r[5] for r in rec],
            "expected_frac": exp_frac,
            "match": match,
        })
        path = f"{prefix}.csv"
        out.to_csv(path, index=False)
        print(f"[INFO] 判决表已保存: {path}")

    print(f"[INFO] 图片已保存，前缀: {prefix}_*.png")
    if not args.no_show:
        plt.show()


if __name__ == "__main__":
    main()
