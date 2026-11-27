"""用 GLRT 检测结果提取"有效信号"（每个符号的发送周期波形）。

流程：
1. 沿用 verify_glrt.py 的 GLRT：保持周期拟合正弦，在 12 个候选相位里
   找幅度台阶最可能的位置，并给出 score / 置信度；
2. 过滤有效符号（--score-thr、--confident-only）；
3. 提取每个有效符号的发送周期（1 s）波形，可按符号边界或按检测到的台阶对齐；
4. 输出：叠加图、堆叠图、对齐到台阶的叠加图、CSV。

用法：
    python extract_valid_symbols.py
    python extract_valid_symbols.py --confident-only
    python extract_valid_symbols.py --score-thr 5 --save-csv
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
from verify_glrt import (estimate_f0, fit_sine, build_sequence,
                         standard_16qam_phase_fracs)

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


def detect_symbols(y, fs, f0, P, S, phi0, fracs, n_sym, uncertain_gap):
    """GLRT：每个符号返回 (k, j, score, c, a, b, uncertain, score2)。"""
    w = TWO_PI * f0 / fs
    offs = np.round(fracs * S).astype(int)
    offs = np.clip(offs, 1, S - 2)
    rows = []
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
        e2 = (send - c) ** 2
        r2 = (send - pred) ** 2
        sse0 = float(np.sum(e2))
        scores = sse0 - (np.cumsum(e2)[offs - 1]
                         + (np.sum(r2) - np.cumsum(r2)[offs - 1]))
        order = np.argsort(scores)[::-1]
        j, j2 = int(order[0]), int(order[1])
        adjacent = abs(fracs[j] - fracs[j2]) < 0.09
        uncertain = bool(adjacent and (scores[j] - scores[j2])
                         < uncertain_gap * max(scores[j], 1e-9))
        rows.append((k, j, float(scores[j]), c, a, b,
                     uncertain, float(scores[j2])))
    return rows, offs


def main():

    data_path = "delivery_verify/data/16qam_with_rotate_180.csv"
    parser = argparse.ArgumentParser(
        description="用 GLRT 结果提取有效符号波形")
    parser.add_argument("csv", nargs="?",
                        default=data_path)
    parser.add_argument("--column", default="Ib")
    parser.add_argument("--fs", type=float, default=500.0)
    parser.add_argument("--f-rot", type=float, default=0.0)
    parser.add_argument("--symbol-ms", type=float, default=2000.0)
    parser.add_argument("--send-ms", type=float, default=1000.0)
    parser.add_argument("--phi0", type=int, default=0)
    parser.add_argument("--uncertain-gap", type=float, default=0.15)
    parser.add_argument("--score-thr", type=float, default=0.0,
                        help="只保留 score ≥ 该值的符号（默认 0）")
    parser.add_argument("--segment", choices=["send", "full"], default="send",
                        help="提取的段长：send=发送周期 1s（默认），"
                             "full=整个符号周期 2s（发送+保持）")
    parser.add_argument("--confident-only", action="store_true",
                        help="只保留非不确定符号")
    parser.add_argument("--sequence",
                        choices=["std", "alt", "both", "uniform"], default="std")
    parser.add_argument("--out-prefix", default=None)
    parser.add_argument("--save-csv", action="store_true")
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
    P = int(round(args.symbol_ms * fs / 1000.0))
    S = int(round(args.send_ms * fs / 1000.0))
    phi0 = args.phi0 % P
    if S < 20 or P < 2 * S:
        raise ValueError("周期参数不合法：需要 symbol >= 2 × send")
    fracs = standard_16qam_phase_fracs()
    n_sym = (len(y) - phi0) // P

    print(f"[INFO] 载波 f_rot = {f0:.4f} Hz，符号 {n_sym} 个")
    rows, offs = detect_symbols(y, fs, f0, P, S, phi0, fracs, n_sym,
                                args.uncertain_gap)
    if not rows:
        raise RuntimeError("没有解出符号")

    ks = np.array([r[0] for r in rows], dtype=int)
    js = np.array([r[1] for r in rows], dtype=int)
    scores = np.array([r[2] for r in rows])
    uncertain = np.array([r[6] for r in rows], dtype=bool)
    det_frac = fracs[js]

    # 有效信号过滤
    keep = scores >= args.score_thr
    if args.confident_only:
        keep &= ~uncertain
    print(f"[INFO] 总符号 {len(rows)}，score 中位数 {np.median(scores):.2f}")
    print(f"[INFO] 有效符号 {int(keep.sum())}（score≥{args.score_thr:g}"
          f"{'，排除不确定' if args.confident_only else ''}）")

    if keep.sum() == 0:
        raise RuntimeError("没有有效符号，放宽 --score-thr 或去掉 --confident-only")

    kk = ks[keep]
    jj = js[keep]
    ff = det_frac[keep]
    bases = phi0 + kk * P

    # 按符号边界对齐：send=发送周期（S 点），full=整个符号（P 点）
    seg_len = P if args.segment == "full" else S
    seg_send = np.array([y[b:b + seg_len] for b in bases])
    # 按检测到的台阶对齐：从台阶开始取 S 点（延伸到保持周期）
    seg_step = np.array([
        y[b + offs[j]: b + offs[j] + S]
        for b, j in zip(bases, jj)
    ])
    seg_send = seg_send[:, :seg_len]
    seg_step = seg_step[:, :S]

    t_send = np.arange(seg_len) / fs * 1000.0
    t_step = np.arange(S) / fs * 1000.0   # 0 = 检测到的台阶
    seg_label = ("符号内时间 (ms)" if args.segment == "full"
                 else "发送周期内时间 (ms)")

    # 已知序列匹配（仅作标注）
    seq = build_sequence(args.sequence)
    best_off = max(range(len(seq)),
                   key=lambda o: np.isclose(ff, seq[(kk + o) % len(seq)],
                                            atol=1e-3).sum())
    exp_frac = seq[(kk + best_off) % len(seq)]
    match = np.isclose(ff, exp_frac, atol=1e-3)

    prefix = args.out_prefix or args.csv.rsplit(".", 1)[0] + "_valid"

    # ---- 图 1：按符号边界对齐的叠加 --------------------------------------
    fig, ax = plt.subplots(figsize=(13, 4.5), facecolor=SURFACE)
    ax.plot(t_send, seg_send.T, color=BLUE, linewidth=0.4, alpha=0.18)
    ax.plot(t_send, seg_send.mean(axis=0), color=RED, linewidth=1.8,
            label=f"均值（{len(seg_send)} 个有效符号）")
    std = seg_send.std(axis=0)
    mean = seg_send.mean(axis=0)
    ax.fill_between(t_send, mean - std, mean + std, color=RED, alpha=0.12,
                    linewidth=0)
    ax.set_xlabel(seg_label, color=INK_SECONDARY)
    ax.set_ylabel(args.column, color=INK_SECONDARY)
    ax.grid(True, color=GRID, linewidth=0.5, alpha=0.5)
    ax.legend(loc="upper right", frameon=False, fontsize=9)
    ax.set_facecolor(SURFACE)
    fig.tight_layout()
    fig.savefig(f"{prefix}_overlay.png", dpi=args.dpi,
                facecolor=SURFACE, bbox_inches="tight")

    # ---- 图 2：堆叠图 ----------------------------------------------------
    fig, ax = plt.subplots(figsize=(13, 6), facecolor=SURFACE)
    vmin, vmax = np.percentile(seg_send, [2, 98])
    im = ax.imshow(seg_send, aspect="auto", cmap="viridis",
                   vmin=vmin, vmax=vmax,
                   extent=[t_send[0], t_send[-1], len(seg_send), 0])
    ax.set_xlabel(seg_label, color=INK_SECONDARY)
    ax.set_ylabel("有效符号序号", color=INK_SECONDARY)
    ax.set_title(f"{args.column} 有效符号堆叠", color=INK_PRIMARY)
    fig.colorbar(im, ax=ax, label=args.column)
    fig.tight_layout()
    fig.savefig(f"{prefix}_stack.png", dpi=args.dpi,
                facecolor=SURFACE, bbox_inches="tight")

    # ---- 图 3：对齐到检测台阶的叠加 --------------------------------------
    fig, ax = plt.subplots(figsize=(13, 4.5), facecolor=SURFACE)
    ax.plot(t_step, seg_step.T, color=ORANGE, linewidth=0.4, alpha=0.18)
    ax.plot(t_step, seg_step.mean(axis=0), color=RED, linewidth=1.8,
            label=f"均值（对齐到台阶，{len(seg_step)} 个）")
    ax.axvline(0, color=GREEN_MARK, linestyle="--", linewidth=1.0,
               label="检测到的台阶")
    ax.set_xlabel("相对检测台阶的时间 (ms)", color=INK_SECONDARY)
    ax.set_ylabel(args.column, color=INK_SECONDARY)
    ax.grid(True, color=GRID, linewidth=0.5, alpha=0.5)
    ax.legend(loc="upper right", frameon=False, fontsize=9)
    ax.set_facecolor(SURFACE)
    fig.tight_layout()
    fig.savefig(f"{prefix}_after_step.png", dpi=args.dpi,
                facecolor=SURFACE, bbox_inches="tight")

    # ---- 图 4：按检测相位分组 --------------------------------------------
    fig, axes = plt.subplots(4, 3, figsize=(15, 9.5), facecolor=SURFACE,
                             sharex=True)
    axes = axes.ravel()
    for j in range(len(fracs)):
        ax = axes[j]
        mask = jj == j
        if mask.any():
            segs = seg_send[mask]
            ax.plot(t_send, segs.T, color=BLUE, linewidth=0.4, alpha=0.25)
            ax.plot(t_send, segs.mean(axis=0), color=RED, linewidth=1.4)
            ax.axvline(offs[j] / fs * 1000.0, color=ORANGE, linestyle="--",
                       linewidth=1.0)
            ax.set_title(f"相位 {fracs[j]:.3f}（n={int(mask.sum())}）",
                         fontsize=9, color=INK_PRIMARY)
        else:
            ax.set_title(f"相位 {fracs[j]:.3f}（n=0）", fontsize=9)
        ax.grid(True, color=GRID, linewidth=0.5, alpha=0.5)
        ax.set_facecolor(SURFACE)
    for ax in axes:
        ax.set_xlabel(seg_label, fontsize=8, color=INK_SECONDARY)
    fig.tight_layout()
    fig.savefig(f"{prefix}_by_phase.png", dpi=args.dpi,
                facecolor=SURFACE, bbox_inches="tight")

    # ---- CSV --------------------------------------------------------------
    if args.save_csv:
        meta = pd.DataFrame({
            "symbol": kk,
            "phase_frac": ff,
            "expected_frac": exp_frac,
            "match": match,
            "score": scores[keep],
            "uncertain": uncertain[keep],
        })
        seg = pd.DataFrame(seg_send,
                           columns=[f"s{i}" for i in range(seg_len)])
        out = pd.concat([meta, seg], axis=1)
        path = f"{prefix}.csv"
        out.to_csv(path, index=False)
        print(f"[INFO] 已保存: {path}")

    print(f"[INFO] 匹配已知序列：{int(match.sum())}/{len(match)}，"
          f"offset={best_off}")
    print(f"[INFO] 图片已保存，前缀: {prefix}_*.png")
    if not args.no_show:
        plt.show()


if __name__ == "__main__":
    main()
