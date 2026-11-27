"""GLRT 版相位检测：用"正弦模型"解释掉载波，只检测幅度台阶。

思路（每个符号 = 发送周期 1000ms + 保持周期 1000ms）：

1. 保持周期里幅度恒定，先用它拟合出本符号的载波模型
       y(t) ≈ c + a·cos(ωt) + b·sin(ωt)
   得到直流 c 和载波正弦（ω = 2π·f_rot）；
2. 在发送周期里，对 12 个候选相位 t_j 分别假设：
       t <  t_j : 只有直流 c（gap）
       t >= t_j : c + a·cos + b·sin（调制段）
3. 计算每个候选的残差平方和 SSE_j，
       score_j = SSE(无台阶) − SSE_j
   取 score 最大的候选作为该符号的相位。

正弦的斜率和曲率都被模型解释掉，不会被误判为台阶；
同时只搜索 12 个已知位置，弱台阶也能检出。

用法：
    python verify_glrt.py
    python verify_glrt.py --sequence std --save-csv
    python verify_glrt.py --f-rot 1.0 --symbol-ms 2000 --send-ms 1000
"""

import argparse
import os
import sys

import matplotlib
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from matplotlib import font_manager

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from verify_edges_prior import build_sequence, standard_16qam_phase_fracs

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


def estimate_f0(y, fs, fmin=0.2, fmax=3.0):
    x = y - y.mean()
    n = len(x)
    spec = np.abs(np.fft.rfft(x * np.hanning(n)))
    freqs = np.fft.rfftfreq(n, 1.0 / fs)
    band = (freqs >= fmin) & (freqs <= fmax)
    idx = int(np.flatnonzero(band)[np.argmax(spec[band])])
    f0 = freqs[idx]
    if 0 < idx < len(spec) - 1:
        a, b, c = spec[idx - 1], spec[idx], spec[idx + 1]
        den = a - 2 * b + c
        if den != 0:
            f0 += 0.5 * (a - c) / den * (freqs[1] - freqs[0])
    return f0


def fit_sine(y, n, w):
    """最小二乘拟合 y ≈ c + a·cos(w·n) + b·sin(w·n)，返回 (c, a, b)。"""
    X = np.column_stack([np.ones(len(n)), np.cos(w * n), np.sin(w * n)])
    coef, *_ = np.linalg.lstsq(X, y, rcond=None)
    return coef


def main():
    data_path = "delivery_verify/data/16qam_with_rotate_180.csv"
    data_path = "data_20261125/rotate_with_bias.csv"
    data_path = "data_20261125/rotate_with_180_bias.csv"
    parser = argparse.ArgumentParser(description="GLRT 正弦模型相位检测")
    parser.add_argument("csv", nargs="?",
                        default=data_path)
    parser.add_argument("--column", default="Ib")
    parser.add_argument("--fs", type=float, default=500.0)
    parser.add_argument("--f-rot", type=float, default=0.0,
                        help="载波频率 Hz，0 = 自动估计")
    parser.add_argument("--symbol-ms", type=float, default=2000.0)
    parser.add_argument("--send-ms", type=float, default=1000.0,
                        help="发送周期（相位 t_ratio 的基准，默认 1000 ms）")
    parser.add_argument("--phi0", type=int, default=-1,
                        help="第一个符号起点（采样点），默认 0")
    parser.add_argument("--sequence",
                        choices=["none", "std", "alt", "both", "uniform"], default="none")
    parser.add_argument("--seq-offset", type=int, default=-1,
                        help="已知序列偏移，-1 = 自动搜索")
    parser.add_argument("--score-thr", type=float, default=0.0,
                        help="score 门限（score 小于它的判为无效），默认 0")
    parser.add_argument("--uncertain-gap", type=float, default=0.15,
                        help="与次优候选的 score 差距占比低于该值时标为不确定（默认 0.15）")
    parser.add_argument("--max-symbols", type=int, default=0)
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

    f0 = args.f_rot if args.f_rot > 0 else estimate_f0(y, fs)
    w = TWO_PI * f0 / fs                      # rad / sample
    print(f"[INFO] 载波 f_rot = {f0:.4f} Hz")

    P = int(round(args.symbol_ms * fs / 1000.0))
    S = int(round(args.send_ms * fs / 1000.0))
    if S < 20 or P < 2 * S:
        raise ValueError("周期参数不合法：需要 symbol >= 2 × send")
    fracs = standard_16qam_phase_fracs()
    if args.phi0 < 0:
        from find_edges_block import estimate_phi0
        phi0 = estimate_phi0(y, fs, P, S, fracs)
        print(f"[INFO] 自动估计 phi0 = {phi0} ({phi0/fs*1000:.1f} ms)")
    else:
        phi0 = args.phi0 % P
    offs = np.round(fracs * S).astype(int)
    offs = np.clip(offs, 1, S - 2)

    n_sym = (len(y) - phi0) // P
    if args.max_symbols > 0:
        n_sym = min(n_sym, args.max_symbols)
    print(f"[INFO] 符号周期 {P} 点 ({args.symbol_ms:g} ms)，"
          f"发送周期 {S} 点 ({args.send_ms:g} ms)，符号数 {n_sym}")
    print(f"[INFO] 候选相位 t_ratio: {np.round(fracs, 4).tolist()}")

    rows = []      # (k, j, score, sse0, c, a, b)
    for k in range(n_sym):
        base = phi0 + k * P
        send = y[base:base + S]
        hold = y[base + S:base + P]
        if len(send) < S or len(hold) < S // 2:
            continue

        n_hold = (base + S) + np.arange(len(hold))
        c, a, b = fit_sine(hold, n_hold, w)
        if not np.all(np.isfinite([c, a, b])):
            continue

        n_send = base + np.arange(S)
        pred = c + a * np.cos(w * n_send) + b * np.sin(w * n_send)
        e2 = (send - c) ** 2          # 假设无台阶：只有直流
        r2 = (send - pred) ** 2       # 假设已是调制段

        sse0 = float(np.sum(e2))
        scores = sse0 - (np.cumsum(e2)[offs - 1]
                         + (np.sum(r2) - np.cumsum(r2)[offs - 1]))
        order = np.argsort(scores)[::-1]
        j = int(order[0])
        j2 = int(order[1])
        adjacent = abs(fracs[j] - fracs[j2]) < 0.09   # 相邻候选（约 27°）
        uncertain = bool(adjacent
                         and (scores[j] - scores[j2])
                         < args.uncertain_gap * max(scores[j], 1e-9))
        rows.append((k, j, float(scores[j]), sse0, c, a, b,
                     uncertain, float(scores[j2])))

    if not rows:
        raise RuntimeError("没有解出符号，检查 fs / 周期 / phi0")

    ks = np.array([r[0] for r in rows], dtype=int)
    js = np.array([r[1] for r in rows], dtype=int)
    scores = np.array([r[2] for r in rows])
    score2 = np.array([r[8] for r in rows])
    uncertain = np.array([r[7] for r in rows], dtype=bool)
    det_frac = fracs[js]
    print(f"[INFO] 处理符号 {len(rows)}，score 中位数 = {np.median(scores):.2f}，"
          f"最大 = {scores.max():.2f}")
    print(f"[INFO] 相邻候选不确定（score 差距 <15%）：{int(uncertain.sum())} 个")

    # 分数门限
    if args.score_thr > 0:
        valid = scores >= args.score_thr
    else:
        valid = np.ones(len(rows), dtype=bool)
    print(f"[INFO] score ≥ {args.score_thr:g} 的有效符号：{int(valid.sum())}/{len(rows)}")

    # ---- 与已知序列对比（--sequence none 时跳过） -------------------------
    if args.sequence == "none":
        off = -1
        n_match = 0
        exp_frac = np.full(len(rows), np.nan)
        match = np.zeros(len(rows), dtype=bool)
        print("[INFO] 未提供已知序列（--sequence none），跳过匹配统计")
        seq = None
    else:
        seq = build_sequence(args.sequence)

    if seq is not None:
        def eval_offset(off):
            exp = seq[(ks + off) % len(seq)]
            m = np.isclose(det_frac, exp, atol=1e-3)
            return int(m.sum()), exp, m

        if args.seq_offset >= 0:
            off = args.seq_offset
            n_match, exp_frac, match = eval_offset(off)
        else:
            off = max(range(len(seq)), key=lambda o: eval_offset(o)[0])
            n_match, exp_frac, match = eval_offset(off)

        print(f"[INFO] 已知序列 ({args.sequence}) 偏移 = {off}，"
              f"匹配 {n_match}/{len(rows)} ({100.0*n_match/len(rows):.1f}%)")
        v = valid
        if v.any():
            print(f"[INFO] 只统计有效符号：匹配 {int((match & v).sum())}/{int(v.sum())} "
                  f"({100.0*(match & v).sum()/v.sum():.1f}%)")
        conf = valid & ~uncertain
        if conf.any():
            print(f"[INFO] 排除不确定后（{int(conf.sum())} 个）：匹配 "
                  f"{int((match & conf).sum())}/{int(conf.sum())} "
                  f"({100.0*(match & conf).sum()/conf.sum():.1f}%)")
        bad = np.flatnonzero(~match)[:10]
        if len(bad):
            print("[INFO] 前 10 个不匹配（符号 / 期望 / 检测）:")
            for i in bad:
                print(f"   {ks[i]:4d}  {exp_frac[i]:.4f}  {det_frac[i]:.4f}")

    prefix = args.out_prefix or args.csv.rsplit(".", 1)[0] + "_glrt"

    # ---- 图 1：已知序列 vs 检测序列 --------------------------------------
    fig, ax = plt.subplots(figsize=(16, 3.6), facecolor=SURFACE)
    if seq is not None:
        ax.step(ks, exp_frac, where="mid", color=BLUE, linewidth=1.0,
                label=f"已知序列 ({args.sequence}, offset={off})")
    ax.plot(ks, det_frac, "o", color=ORANGE, markersize=3.2, label="检测序列")
    if seq is not None:
        ax.plot(ks[~match], det_frac[~match], "o", mfc="none", mec=RED,
                markersize=8, markeredgewidth=1.4, label="不匹配")
    ax.plot(ks[uncertain], det_frac[uncertain], "o", mfc="none", mec=GRAY,
            markersize=11, markeredgewidth=1.0, label="相邻候选不确定")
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

    # ---- 图 2：全信号 + 已知/检测 ----------------------------------------
    bd_idx = phi0 + ks * P
    det_idx = bd_idx + offs[js]
    if seq is not None:
        exp_idx = bd_idx + np.round(exp_frac * S).astype(int)
        keep = (det_idx < len(y)) & (exp_idx < len(y)) & (bd_idx < len(y))
        bd_idx, det_idx, exp_idx = bd_idx[keep], det_idx[keep], exp_idx[keep]
        match_k, valid_k = match[keep], valid[keep]
    else:
        keep = (det_idx < len(y)) & (bd_idx < len(y))
        bd_idx, det_idx = bd_idx[keep], det_idx[keep]
        valid_k = valid[keep]

    fig, ax = plt.subplots(figsize=(16, 4.8), facecolor=SURFACE)
    ax.plot(t, y, color=BLUE, linewidth=0.3, label=args.column)
    ax.plot(bd_idx / fs, y[bd_idx], "v", color=GREEN_MARK, markersize=2.5,
            label=f"符号边界 ({len(bd_idx)})")
    if seq is not None:
        ax.plot(exp_idx / fs, y[exp_idx], "x", color=INK_PRIMARY, markersize=4,
                markeredgewidth=0.8, label="已知序列相位")
        ax.plot(det_idx[match_k] / fs, y[det_idx[match_k]], "^", color=ORANGE,
                markersize=3.2, label=f"检测·匹配 ({int(match_k.sum())})")
        ax.plot(det_idx[~match_k] / fs, y[det_idx[~match_k]], "^", color=RED,
                markersize=4.2, label=f"检测·不匹配 ({int((~match_k).sum())})")
    else:
        ax.plot(det_idx / fs, y[det_idx], "^", color=ORANGE, markersize=3.2,
                label=f"检测相位 ({len(det_idx)})")
        ax.plot(det_idx[~valid_k] / fs, y[det_idx[~valid_k]], "o", mfc="none",
                mec=GRAY, markersize=4,
                label=f"弱沿 ({int((~valid_k).sum())})")
    ax.set_xlabel("时间 (s)", color=INK_SECONDARY)
    ax.set_ylabel(args.column, color=INK_SECONDARY)
    ax.grid(True, color=GRID, linewidth=0.5, alpha=0.5)
    ax.legend(loc="upper right", frameon=False, fontsize=8, ncol=2)
    ax.set_facecolor(SURFACE)
    fig.tight_layout()
    fig.savefig(f"{prefix}_all_points.png", dpi=args.dpi,
                facecolor=SURFACE, bbox_inches="tight")

    # ---- 图 3：几个符号的原理放大 ----------------------------------------
    n_show = min(4, len(rows))
    show_idx = np.linspace(0, len(rows) - 1, n_show).astype(int)
    fig, axes = plt.subplots(n_show, 1, figsize=(13, 2.8 * n_show),
                             facecolor=SURFACE)
    axes = np.atleast_1d(axes)
    for ax, i in zip(axes, show_idx):
        r = rows[i]
        k = r[0]
        base = phi0 + k * P
        send = y[base:base + S]
        tt = np.arange(S) / fs * 1000.0
        c, a, b = r[4], r[5], r[6]
        n_send = base + np.arange(S)
        pred = c + a * np.cos(w * n_send) + b * np.sin(w * n_send)

        ax.plot(tt, send, color=BLUE, linewidth=1.0, label="发送周期")
        ax.axhline(c, color=GRAY, linestyle="--", linewidth=0.9, label="gap 直流 c")
        ax.plot(tt, pred, color=GREEN_MARK, linestyle="--", linewidth=0.9,
                label="正弦模型")
        ax.axvline(offs[js[i]] / fs * 1000.0, color=ORANGE, linewidth=1.8)
        ax.plot(offs[js[i]] / fs * 1000.0,
                send[min(offs[js[i]], S - 1)], "^", color=ORANGE, markersize=7)
        ax.set_title(f"符号 {k}：检测 t_ratio={det_frac[i]:.3f}"
                     f"（已知 {exp_frac[i]:.3f}），score={scores[i]:.1f}",
                     color=INK_PRIMARY, fontsize=10)
        ax.set_xlim(0, tt[-1])
        ax.grid(True, color=GRID, linewidth=0.5, alpha=0.5)
        ax.set_facecolor(SURFACE)
        if i == show_idx[0]:
            ax.legend(loc="upper right", frameon=False, fontsize=8)
    axes[-1].set_xlabel("发送周期内时间 (ms)", color=INK_SECONDARY)
    fig.tight_layout()
    fig.savefig(f"{prefix}_zoom.png", dpi=args.dpi,
                facecolor=SURFACE, bbox_inches="tight")

    # ---- 图 4：score 分布 -------------------------------------------------
    fig, ax = plt.subplots(figsize=(9, 3.0), facecolor=SURFACE)
    ax.hist(scores, bins=40, color=BLUE, alpha=0.8)
    if args.score_thr > 0:
        ax.axvline(args.score_thr, color=RED, linestyle="--", linewidth=1.0)
    ax.set_xlabel("GLRT score", color=INK_SECONDARY)
    ax.set_ylabel("数量", color=INK_SECONDARY)
    ax.grid(True, color=GRID, linewidth=0.5, alpha=0.5)
    ax.set_facecolor(SURFACE)
    fig.tight_layout()
    fig.savefig(f"{prefix}_score_hist.png", dpi=args.dpi,
                facecolor=SURFACE, bbox_inches="tight")

    if args.save_csv:
        out = pd.DataFrame({
            "symbol": ks,
            "phase_frac": det_frac,
            "expected_frac": exp_frac,
            "match": match,
            "score": scores,
            "score2": score2,
            "uncertain": uncertain,
            "valid": valid,
        })
        path = f"{prefix}.csv"
        out.to_csv(path, index=False)
        print(f"[INFO] 判决表已保存: {path}")

    print(f"[INFO] 图片已保存，前缀: {prefix}_*.png")
    if not args.no_show:
        plt.show()


if __name__ == "__main__":
    main()
