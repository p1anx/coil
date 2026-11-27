"""阈值法提取相位起点 + 星座图。

流程：
1. 读已去直流的数据；
2. 每个周期用 threshold_start.detect_start 找第一个 |y| > thr 的点，
   作为该符号的相位起点；
3. 从起点截取 --win-ms（默认 1000 ms）做正弦拟合
       y ≈ c + a·cos(ωn) + b·sin(ωn)
   得到幅度 A = √(a² + b²)；
4. 相位 θ = 2π × (起点索引 / 发送周期采样点数)；
5. 星座点 (I, Q) = A·(cos θ, sin θ)，同时画极坐标 (θ, A)；
6. 叠加理想星座（--table std|alt），幅度按内圈中心归一化。

用法：
    cd waveform_20261123
    python test_threshold_20261126/constellation_threshold.py
    python test_threshold_20261126/constellation_threshold.py --compensate
    python test_threshold_20261126/constellation_threshold.py --table std

输出：
    plots/<名>_thr_const.png       极坐标 + I/Q + t_ratio–幅度
    plots/<名>_thr_const_err.png   相位误差分布
    data/<名>_thr_const.csv        每符号幅度/相位（--save-csv）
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
from extract_templates import constellation_table, kmeans1d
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
INK_SECONDARY = "#52514e"
BLUE = "#2a78d6"
RED = "#e34948"
ORANGE = "#eb6834"
GENTER_MARK = "#1baf7a"

TWO_PI = 2.0 * np.pi


def wrap_pi(x):
    return (x + np.pi) % TWO_PI - np.pi


def table_alt():
    """alt 星座的 (phase_frac, amp_level)，幅度符号忽略（只用于画理想点）。"""
    a13 = np.arctan(1.0 / 3.0) / TWO_PI
    a3 = np.arctan(3.0) / TWO_PI
    return [
        (0.125, 0), (0.125, 2), (0.375, 0), (0.375, 2),
        (0.125, 0), (0.125, 2), (0.375, 0), (0.375, 2),
        (a13, 1), (a3, 1), (0.5 - a3, 1), (0.5 - a13, 1),
        (a13, 1), (a3, 1), (0.5 - a3, 1), (0.5 - a13, 1),
    ]


def main():
    data_path = "test_threshold_20261126/data/rotate_with_180_bias_dc.csv"
    data_path = "test_threshold_20261126/data/rotate_with_bias_dc.csv"
    ap = argparse.ArgumentParser(description="阈值法相位起点 + 星座图")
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
                    help="从起点截取的拟合长度（默认 1000 ms）")
    ap.add_argument("--f-rot", type=float, default=1.0)
    ap.add_argument("--table", choices=["std", "alt"], default="std",
                    help="理想星座表（默认 std：原始 16-QAM，全相位、正幅度）")
    ap.add_argument("--compensate", action="store_true",
                    help="用相位误差中位数做整体旋转补偿")
    ap.add_argument("--sequence", choices=["none", "std", "alt", "both"],
                    default="std",
                    help="已知序列；默认 std（当前默认数据 rotate_with_bias_dc）；"
                         "180 数据请传 alt")
    ap.add_argument("--seq-offset", type=int, default=-1,
                    help="已知序列偏移，-1 = 自动搜索")
    ap.add_argument("--no-unfold", dest="unfold", action="store_false",
                    help="不展开 alt 的折叠相位（默认展开）")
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

    rows = []
    for k in range(n):
        b = phi0 + k * P
        st = detect_start(y[b:b + P], fs, args.guard_ms, args.thr,
                          args.run, args.signed)
        if st < 0:
            continue
        s = b + st
        if s + W > len(y):
            continue
        n_idx = np.arange(s, s + W)
        c, a, bb = fit_sine(y[s:s + W], n_idx, w)
        if not np.all(np.isfinite([c, a, bb])):
            continue
        amp = float(np.hypot(a, bb))
        tr = st / S
        rows.append((k, st, s, tr, amp))

    if not rows:
        raise RuntimeError("没有解出符号，检查 --thr / --guard-ms")

    ks = np.array([r[0] for r in rows], dtype=int)
    starts = np.array([r[1] for r in rows], dtype=int)
    idx_abs = np.array([r[2] for r in rows], dtype=int)
    tr = np.array([r[3] for r in rows])
    amps = np.array([r[4] for r in rows])
    centers, _ = kmeans1d(amps, 3)
    r0 = centers[0] if centers[0] > 0 else 1.0
    r_norm = amps / r0

    fracs = standard_16qam_phase_fracs()

    # 先用折叠相位与已知 alt 序列对齐（自动搜索偏移）
    d_fold = np.abs(tr[:, None] - fracs[None, :])
    nearest_fold = fracs[np.argmin(d_fold, axis=1)]
    seq = None
    off = -1
    match = None
    if args.sequence != "none":
        seq = build_sequence(args.sequence)
        if args.seq_offset >= 0:
            off = args.seq_offset
        else:
            def score(o):
                exp = seq[(ks + o) % len(seq)]
                return int(np.isclose(nearest_fold, exp, atol=1e-3).sum())
            off = max(range(len(seq)), key=score)
        exp = seq[(ks + off) % len(seq)]
        match = np.isclose(nearest_fold, exp, atol=1e-3)
        print(f"[INFO] 已知序列 ({args.sequence}) 偏移 {off}，"
              f"匹配 {int(match.sum())}/{len(match)} "
              f"({100*match.mean():.1f}%)")

    # 展开：alt 表把原始相位 >0.5 的符号折到前半周期（并用负幅度表示）。
    # 按原表恢复：折叠符号相位 +0.5 周期；幅度保持测量正值，不用负幅度。
    std_seq = build_sequence("std")
    tr_plot = tr.copy()
    folded = np.zeros(len(tr), dtype=bool)
    if args.unfold and args.sequence in ("alt", "both"):
        idx = (ks + off) % len(seq)
        if args.sequence == "alt":
            folded = std_seq[idx] > 0.5
        else:
            # both：偶数位置 std，奇数位置 alt；只有 alt 且原相位 >0.5 才折叠
            folded = (idx % 2 == 1) & (std_seq[idx // 2] > 0.5)
        tr_plot[folded] += 0.5
        print(f"[INFO] 已把 {int(folded.sum())}/{len(tr)} 个折叠符号展开到原始相位"
              f"（+0.5 周期，幅度保持正值）")
    elif args.unfold and args.sequence == "none":
        print("[WARN] 未提供 --sequence alt/both，无法判断折叠关系；"
              "按折叠相位绘制（可加 --no-unfold 关闭此提示）")

    theta = TWO_PI * tr_plot
    theta2 = theta % TWO_PI

    d = np.abs(tr_plot[:, None] - fracs[None, :])
    j = np.argmin(d, axis=1)
    nearest_frac = fracs[j]
    dist_ms = d[np.arange(len(j)), j] * args.send_ms
    err = wrap_pi(theta2 - TWO_PI * nearest_frac)

    offset = float(np.median(err)) if args.compensate else 0.0
    if args.compensate:
        theta2 = wrap_pi(theta2 - offset)
        err = wrap_pi(theta2 - TWO_PI * nearest_frac)

    print(f"[INFO] 周期 {n}，检出 {len(rows)}")
    print(f"[INFO] 幅度中心（内/中/外）：{centers[0]:.4f} / {centers[1]:.4f} / "
          f"{centers[2]:.4f}，比例 1 : {centers[1]/r0:.2f} : {centers[2]/r0:.2f}")
    print(f"[INFO] 相位误差：中位数 {np.degrees(np.median(err)):+.1f}°，"
          f"std {np.degrees(np.std(err)):.1f}°，"
          f"距最近标准相位中位 {np.median(dist_ms):.1f} ms，"
          f"≤20 ms {100*np.mean(dist_ms <= 20):.0f}%")
    if args.compensate:
        print(f"[INFO] 已补偿整体旋转 {np.degrees(offset):+.2f}°")

    # 与理想星座表最近邻分类
    tab = table_alt() if args.table == "alt" else constellation_table()
    frac_tab = np.array([t[0] for t in tab])
    lev_tab = np.array([t[1] for t in tab])
    ring = centers[lev_tab]
    cost = ((amps[:, None] - ring[None, :]) / ring[None, :]) ** 2 \
        + wrap_pi(theta2[:, None] - TWO_PI * frac_tab[None, :]) ** 2
    lab = np.argmin(cost, axis=1)
    print(f"[INFO] 最近理想点（{args.table} 表）分类结果：")
    uniq, cnt = np.unique(np.stack([frac_tab[lab], lev_tab[lab]], axis=1),
                          axis=0, return_counts=True)
    order = np.lexsort((uniq[:, 1], uniq[:, 0]))
    for i in order:
        f, lv = uniq[i]
        print(f"   phase={f:.4f}  level={int(lv)}  n={int(cnt[i])}")

    # ---- 图 1：极坐标 + I/Q + t_ratio–幅度 ------------------------------
    base = os.path.basename(args.csv).rsplit(".", 1)[0]
    here = os.path.dirname(os.path.abspath(__file__))
    prefix = args.out_prefix or os.path.join(here, "plots", base + "_thr_const")
    os.makedirs(os.path.dirname(prefix), exist_ok=True)

    fig = plt.figure(figsize=(18, 5.8), facecolor=SURFACE)

    axp = fig.add_subplot(1, 3, 1, projection="polar")
    axp.scatter(theta2, r_norm, s=14, color=BLUE, alpha=0.75,
                label=f"测量 ({len(rows)})")
    axp.scatter(TWO_PI * frac_tab, centers[lev_tab] / r0, s=70, marker="x",
                color=RED, linewidths=1.2, label=f"理想 ({args.table})")
    for c in centers / r0:
        axp.plot(np.linspace(0, TWO_PI, 200), np.full(200, c),
                 color=GRID, linestyle="--", linewidth=0.7)
    axp.set_title("极坐标星座（θ = 2π·t_ratio）", fontsize=10)
    axp.legend(loc="upper right", bbox_to_anchor=(1.15, 1.12), frameon=False,
               fontsize=8)

    axi = fig.add_subplot(1, 3, 2)
    axi.scatter(r_norm * np.cos(theta2), r_norm * np.sin(theta2), s=14,
                color=BLUE, alpha=0.75)
    axi.scatter(centers[lev_tab] / r0 * np.cos(TWO_PI * frac_tab),
                centers[lev_tab] / r0 * np.sin(TWO_PI * frac_tab),
                s=70, marker="x", color=RED, linewidths=1.2)
    axi.axhline(0, color=GRID, linewidth=0.6)
    axi.axvline(0, color=GRID, linewidth=0.6)
    axi.set_aspect("equal")
    axi.set_xlabel("I（归一化）", color=INK_SECONDARY)
    axi.set_ylabel("Q（归一化）", color=INK_SECONDARY)
    axi.set_title("I/Q 星座", fontsize=10)

    axm = fig.add_subplot(1, 3, 3)
    axm.scatter(tr_plot, r_norm, s=14, color=BLUE, alpha=0.75)
    for f in fracs:
        axm.axvline(f, color=RED, linewidth=0.6, alpha=0.5)
    for c in centers / r0:
        axm.axhline(c, color=GRID, linestyle="--", linewidth=0.7)
    axm.set_xlim(0, 1)
    axm.set_xlabel("t_ratio（原始相位，0~1）", color=INK_SECONDARY)
    axm.set_ylabel("归一化幅度", color=INK_SECONDARY)
    axm.set_title("相位–幅度平面", fontsize=10)

    for ax in [axi, axm]:
        ax.grid(True, color=GRID, linewidth=0.4, alpha=0.4)
        ax.set_facecolor(SURFACE)
    fig.tight_layout()
    fig.savefig(prefix + ".png", dpi=args.dpi, facecolor=SURFACE,
                bbox_inches="tight")

    # ---- 图 2：相位误差 ------------------------------------------------
    fig, axes = plt.subplots(1, 2, figsize=(13, 3.8), facecolor=SURFACE)
    axes[0].hist(np.degrees(err), bins=60, color=BLUE, alpha=0.85)
    axes[0].axvline(0, color=RED, linestyle="--", linewidth=0.9)
    axes[0].set_xlabel("相位误差 (°)", color=INK_SECONDARY)
    axes[0].set_ylabel("数量", color=INK_SECONDARY)
    axes[1].plot(ks, np.degrees(err), ".", color=BLUE, markersize=4)
    axes[1].axhline(0, color=RED, linestyle="--", linewidth=0.9)
    axes[1].set_xlabel("周期序号", color=INK_SECONDARY)
    axes[1].set_ylabel("相位误差 (°)", color=INK_SECONDARY)
    for ax in axes:
        ax.grid(True, color=GRID, linewidth=0.4, alpha=0.4)
        ax.set_facecolor(SURFACE)
    fig.tight_layout()
    fig.savefig(prefix + "_err.png", dpi=args.dpi, facecolor=SURFACE,
                bbox_inches="tight")

    print(f"[INFO] 图片已保存，前缀: {prefix}*.png")

    if args.save_csv:
        out = pd.DataFrame({
            "period": ks,
            "start_index": idx_abs,
            "start_ms": starts / fs * 1000.0,
            "t_ratio": tr,
            "t_ratio_orig": tr_plot,
            "folded": folded,
            "amp": amps,
            "amp_norm": r_norm,
            "theta_deg": np.degrees(theta2),
            "I": r_norm * np.cos(theta2),
            "Q": r_norm * np.sin(theta2),
            "nearest_frac": nearest_frac,
            "dist_ms": dist_ms,
            "class_frac": frac_tab[lab],
            "class_level": lev_tab[lab],
            "phase_err_deg": np.degrees(err),
        })
        data_dir = os.path.join(here, "data")
        os.makedirs(data_dir, exist_ok=True)
        path = os.path.join(data_dir, base + "_thr_const.csv")
        out.to_csv(path, index=False, float_format="%.6f")
        print(f"[INFO] 已保存: {path}")

    if not args.no_show:
        plt.show()


if __name__ == "__main__":
    main()
