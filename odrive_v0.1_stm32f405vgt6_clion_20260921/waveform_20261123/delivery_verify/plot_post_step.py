"""提取"红色竖线（检测到的台阶）之后"的有效信号波形。

对每个 2s 符号：
- 台阶之前的 gap 段（红色竖线左侧）直接屏蔽（设为 NaN）；
- 只保留台阶之后的调制波形；
- 输出：按相位分组、堆叠图、对齐到台阶的叠加图、CSV。

用法：
    python plot_post_step.py
    python plot_post_step.py --confident-only
    python plot_post_step.py --score-thr 5 --save-csv
"""

import argparse
import os
import sys
import warnings

import matplotlib
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from matplotlib import font_manager

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from verify_glrt import estimate_f0, standard_16qam_phase_fracs
from extract_valid_symbols import detect_symbols
from extract_templates import kmeans1d, constellation_table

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


def main():

    data_path = "delivery_verify/data/16qam_with_rotate_180.csv"

    data_path = "data_20261125/rotate_with_bias.csv"
    parser = argparse.ArgumentParser(description="提取台阶之后的有效信号波形")
    parser.add_argument("csv", nargs="?", default=data_path)
    parser.add_argument("--column", default="Ib")
    parser.add_argument("--fs", type=float, default=500.0)
    parser.add_argument("--f-rot", type=float, default=0.0)
    parser.add_argument("--symbol-ms", type=float, default=2000.0)
    parser.add_argument("--send-ms", type=float, default=1000.0)
    parser.add_argument("--phi0", type=int, default=-1,
                        help="符号网格偏移（采样点）；-1 = 自动估计（默认）")
    parser.add_argument("--uncertain-gap", type=float, default=0.15)
    parser.add_argument("--score-thr", type=float, default=0.0)
    parser.add_argument("--confident-only", action="store_true")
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

    f0 = args.f_rot if args.f_rot > 0 else estimate_f0(y, fs)
    P = int(round(args.symbol_ms * fs / 1000.0))
    S = int(round(args.send_ms * fs / 1000.0))
    fracs = standard_16qam_phase_fracs()
    if args.phi0 < 0:
        from find_edges_block import estimate_phi0
        phi0 = estimate_phi0(y, fs, P, S, fracs)
        print(f"[INFO] 自动估计 phi0 = {phi0} ({phi0/fs*1000:.1f} ms)")
    else:
        phi0 = args.phi0 % P
    n_sym = (len(y) - phi0) // P

    rows, offs = detect_symbols(y, fs, f0, P, S, phi0, fracs, n_sym,
                                args.uncertain_gap)
    if not rows:
        raise RuntimeError("没有解出符号")

    ks = np.array([r[0] for r in rows], dtype=int)
    js = np.array([r[1] for r in rows], dtype=int)
    scores = np.array([r[2] for r in rows])
    avals = np.array([r[4] for r in rows])
    bvals = np.array([r[5] for r in rows])
    uncertain = np.array([r[6] for r in rows], dtype=bool)
    amps = np.hypot(avals, bvals)

    keep = scores >= args.score_thr
    if args.confident_only:
        keep &= ~uncertain
    if keep.sum() == 0:
        raise RuntimeError("没有有效符号")
    ks, js, amps = ks[keep], js[keep], amps[keep]
    scores_k = scores[keep]

    print(f"[INFO] 载波 {f0:.4f} Hz，有效符号 {len(ks)}")

    # 每个符号：完整 2s，台阶之前设为 NaN
    segs = np.full((len(ks), P), np.nan)
    for i, (k, j) in enumerate(zip(ks, js)):
        base = phi0 + k * P
        seg = y[base:base + P].astype(float).copy()
        seg[:offs[j]] = np.nan
        segs[i, :len(seg)] = seg

    t_ms = np.arange(P) / fs * 1000.0
    # 图输出到 plots/，数据 CSV 输出到 data/
    base = os.path.basename(args.csv).rsplit(".", 1)[0]
    os.makedirs("plots", exist_ok=True)
    os.makedirs("data", exist_ok=True)
    prefix = args.out_prefix or os.path.join("plots", base + "_post")

    # 幅度 3 档 + (相位, 档) -> 16 类
    centers, levels = kmeans1d(amps, k=3)
    table = constellation_table()

    def class_of(frac, level):
        for idx, (f, lv) in enumerate(table):
            if lv == level and abs(f - frac) < 1e-3:
                return idx
        return -1

    cls = np.array([class_of(fracs[j], lv) for j, lv in zip(js, levels)])
    print(f"[INFO] 幅度中心 = {np.round(centers, 4)}，比例 1 : "
          f"{centers[1]/centers[0]:.3f} : {centers[2]/centers[0]:.3f}")
    print(f"[INFO] 映射到 16 类：{int((cls >= 0).sum())}/{len(cls)}")

    # 竖线之后恰好 1s 的波形（以台阶为 0 点）
    seg1s = np.full((len(ks), S), np.nan)
    for i, (k, j) in enumerate(zip(ks, js)):
        b = phi0 + k * P + offs[j]
        seg = y[b:b + S]
        seg1s[i, :len(seg)] = seg
    t1 = np.arange(S) / fs * 1000.0

    # ---- 图 1：按相位分组（只显示台阶之后） ------------------------------
    fig, axes = plt.subplots(4, 3, figsize=(15, 9.5), facecolor=SURFACE,
                             sharex=True, sharey=True)
    axes = axes.ravel()
    for jj in range(len(fracs)):
        ax = axes[jj]
        m = js == jj
        if m.any():
            seg = segs[m]
            ax.plot(t_ms, seg.T, color=BLUE, linewidth=0.4, alpha=0.25)
            with np.errstate(invalid="ignore"):
                mean = np.nanmean(seg, axis=0)
            ax.plot(t_ms, mean, color=RED, linewidth=1.4)
            ax.axvline(offs[jj] / fs * 1000.0, color=ORANGE, linestyle="--",
                       linewidth=1.0)
            ax.set_title(f"相位 {fracs[jj]:.3f}（n={int(m.sum())}）",
                         fontsize=9, color=INK_PRIMARY)
        else:
            ax.set_title(f"相位 {fracs[jj]:.3f}（n=0）", fontsize=9)
        ax.grid(True, color=GRID, linewidth=0.5, alpha=0.5)
        ax.set_facecolor(SURFACE)
    for ax in axes:
        ax.set_xlabel("符号内时间 (ms)", fontsize=8, color=INK_SECONDARY)
    _vmin, _vmax = np.nanpercentile(segs, [1, 99])
    _pad = 0.05 * (_vmax - _vmin)
    for ax in axes:
        ax.set_ylim(_vmin - _pad, _vmax + _pad)
    fig.tight_layout()
    fig.savefig(f"{prefix}_by_phase.png", dpi=args.dpi,
                facecolor=SURFACE, bbox_inches="tight")

    # ---- 图 2：堆叠（台阶之前为空白） ------------------------------------
    fig, ax = plt.subplots(figsize=(14, 6), facecolor=SURFACE)
    cmap = plt.get_cmap("viridis").copy()
    cmap.set_bad(SURFACE)
    vmin, vmax = np.nanpercentile(segs, [2, 98])
    im = ax.imshow(np.ma.masked_invalid(segs), aspect="auto", cmap=cmap,
                   vmin=vmin, vmax=vmax,
                   extent=[t_ms[0], t_ms[-1], len(segs), 0])
    ax.set_xlabel("符号内时间 (ms)", color=INK_SECONDARY)
    ax.set_ylabel("有效符号序号", color=INK_SECONDARY)
    ax.set_title(f"{args.column}：台阶之后的有效信号", color=INK_PRIMARY)
    fig.colorbar(im, ax=ax, label=args.column)
    fig.tight_layout()
    fig.savefig(f"{prefix}_stack.png", dpi=args.dpi,
                facecolor=SURFACE, bbox_inches="tight")

    # ---- 图 3：对齐到台阶的叠加 ------------------------------------------
    steps_ms = np.array([offs[j] for j in js]) / fs * 1000.0
    t_rel = t_ms[None, :] - steps_ms[:, None]     # (n_sym, P)，0 = 台阶
    fig, ax = plt.subplots(figsize=(13, 4.5), facecolor=SURFACE)
    for i in range(len(segs)):
        ax.plot(t_rel[i], segs[i], color=ORANGE, linewidth=0.4, alpha=0.15)
    # 对每个相对时间点做 nanmean
    grid = np.linspace(-50, 1200, 800)
    means = np.full(len(grid), np.nan)
    for gi, g in enumerate(grid):
        vals = []
        for i in range(len(segs)):
            idx = np.searchsorted(t_rel[i], g)
            if 0 <= idx < P and np.isfinite(segs[i, idx]):
                vals.append(segs[i, idx])
        if vals:
            means[gi] = np.mean(vals)
    ax.plot(grid, means, color=RED, linewidth=1.8, label="均值")
    ax.axvline(0, color=GREEN_MARK, linestyle="--", linewidth=1.0,
               label="检测到的台阶")
    ax.set_xlim(-50, 1200)
    ax.set_xlabel("相对检测台阶的时间 (ms)", color=INK_SECONDARY)
    ax.set_ylabel(args.column, color=INK_SECONDARY)
    ax.grid(True, color=GRID, linewidth=0.5, alpha=0.5)
    ax.legend(loc="upper right", frameon=False, fontsize=9)
    ax.set_facecolor(SURFACE)
    fig.tight_layout()
    fig.savefig(f"{prefix}_aligned.png", dpi=args.dpi,
                facecolor=SURFACE, bbox_inches="tight")

    # ---- 图 4：按相位 + 幅度分 16 类（只显示台阶之后） -------------------
    fig, axes = plt.subplots(4, 4, figsize=(16, 11), facecolor=SURFACE,
                             sharex=True, sharey=True)
    axes = axes.ravel()
    for cidx, (f, lv) in enumerate(table):
        ax = axes[cidx]
        m = cls == cidx
        if m.any():
            seg = segs[m]
            ax.plot(t_ms, seg.T, color=BLUE, linewidth=0.35, alpha=0.2)
            with warnings.catch_warnings():
                warnings.simplefilter("ignore", RuntimeWarning)
                mean = np.nanmean(seg, axis=0)
            ax.plot(t_ms, mean, color=RED, linewidth=1.3)
            ax.axvline(f * S / fs * 1000.0, color=ORANGE, linestyle="--",
                       linewidth=1.0)
        ax.set_title(f"类 {cidx}：φ={f:.3f}, 档={lv}\nn={int(m.sum())}",
                     fontsize=9, color=INK_PRIMARY)
        if m.any():
            # 标注该类的峰峰值，便于比较幅度
            with warnings.catch_warnings():
                warnings.simplefilter("ignore", RuntimeWarning)
                p2p = float(np.nanmax(mean) - np.nanmin(mean))
            ax.text(0.03, 0.95, f"峰峰值 {p2p:.2f}",
                    transform=ax.transAxes, fontsize=8, color=INK_SECONDARY,
                    va="top")
        ax.grid(True, color=GRID, linewidth=0.5, alpha=0.5)
        ax.set_facecolor(SURFACE)
    for ax in axes:
        ax.set_xlabel("符号内时间 (ms)", fontsize=8, color=INK_SECONDARY)
    # 统一纵轴尺度，才能看出不同幅度档的差别
    _vmin, _vmax = np.nanpercentile(segs, [1, 99])
    _pad = 0.05 * (_vmax - _vmin)
    for ax in axes:
        ax.set_ylim(_vmin - _pad, _vmax + _pad)
    fig.tight_layout()
    fig.savefig(f"{prefix}_classes.png", dpi=args.dpi,
                facecolor=SURFACE, bbox_inches="tight")

    # ---- 图 5：竖线之后 1s 的波形（按 16 类） ----------------------------
    fig, axes = plt.subplots(4, 4, figsize=(16, 11), facecolor=SURFACE,
                             sharex=True, sharey=True)
    axes = axes.ravel()
    for cidx, (f, lv) in enumerate(table):
        ax = axes[cidx]
        m = cls == cidx
        if m.any():
            seg = seg1s[m]
            ax.plot(t1, seg.T, color=BLUE, linewidth=0.35, alpha=0.2)
            with warnings.catch_warnings():
                warnings.simplefilter("ignore", RuntimeWarning)
                mean = np.nanmean(seg, axis=0)
            ax.plot(t1, mean, color=RED, linewidth=1.3)
            p2p = float(np.nanmax(mean) - np.nanmin(mean))
            ax.text(0.03, 0.95, f"峰峰值 {p2p:.2f}",
                    transform=ax.transAxes, fontsize=8,
                    color=INK_SECONDARY, va="top")
        ax.set_title(f"类 {cidx}：φ={f:.3f}, 档={lv}\nn={int(m.sum())}",
                     fontsize=9, color=INK_PRIMARY)
        ax.grid(True, color=GRID, linewidth=0.5, alpha=0.5)
        ax.set_facecolor(SURFACE)
    _vmin, _vmax = np.nanpercentile(seg1s, [1, 99])
    _pad = 0.05 * (_vmax - _vmin)
    for ax in axes:
        ax.set_xlabel("相对竖线的时间 (ms)", fontsize=8, color=INK_SECONDARY)
        ax.set_ylim(_vmin - _pad, _vmax + _pad)
    fig.tight_layout()
    fig.savefig(f"{prefix}_classes_1s.png", dpi=args.dpi,
                facecolor=SURFACE, bbox_inches="tight")

    # ---- 图 6：竖线之后 1s 的全部叠加 -----------------------------------
    fig, ax = plt.subplots(figsize=(13, 4.5), facecolor=SURFACE)
    ax.plot(t1, seg1s.T, color=ORANGE, linewidth=0.4, alpha=0.15)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)
        mean1 = np.nanmean(seg1s, axis=0)
    ax.plot(t1, mean1, color=RED, linewidth=1.8, label="均值")
    ax.axvline(0, color=GREEN_MARK, linestyle="--", linewidth=1.0,
               label="检测到的竖线")
    ax.set_xlabel("相对竖线的时间 (ms)", color=INK_SECONDARY)
    ax.set_ylabel(args.column, color=INK_SECONDARY)
    ax.grid(True, color=GRID, linewidth=0.5, alpha=0.5)
    ax.legend(loc="upper right", frameon=False, fontsize=9)
    ax.set_facecolor(SURFACE)
    fig.tight_layout()
    fig.savefig(f"{prefix}_aligned_1s.png", dpi=args.dpi,
                facecolor=SURFACE, bbox_inches="tight")

    if args.save_csv:
        meta = pd.DataFrame({
            "symbol": ks,
            "cand_index": js,
            "phase_frac": fracs[js],
            "amp_level": levels,
            "class": cls,
            "amp": amps,
            "step_ms": np.array([offs[j] for j in js]) / fs * 1000.0,
            "score": scores_k,
        })
        seg_df = pd.DataFrame(segs, columns=[f"s{i}" for i in range(P)])
        out = pd.concat([meta, seg_df], axis=1)
        path = os.path.join("data", base + "_post.csv")
        out.to_csv(path, index=False)
        print(f"[INFO] 已保存: {path}")

        seg1_df = pd.DataFrame(seg1s, columns=[f"s{i}" for i in range(S)])
        out1 = pd.concat([meta, seg1_df], axis=1)
        path1 = os.path.join("data", base + "_post_1s.csv")
        out1.to_csv(path1, index=False)
        print(f"[INFO] 已保存: {path1}")

    print(f"[INFO] 图片已保存，前缀: {prefix}_*.png")
    if not args.no_show:
        plt.show()


if __name__ == "__main__":
    main()
