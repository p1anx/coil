"""在有效符号基础上，按"相位 + 幅度档"分成 16 类，提取模板波形。

流程：
1. 复用 verify_glrt 的 GLRT 结果（每个符号的相位、score、置信度）；
2. 从保持段的正弦拟合得到幅度 A = √(a²+b²)，对幅度做 3 档聚类
   （标准方形 16-QAM 的比例为 1 : √5 : 3）；
3. (相位, 幅度档) 组合映射到星座表的 16 个符号类；
4. 每个类内叠加所有波形并求平均，输出 16 条模板。

用法：
    python extract_templates.py
    python extract_templates.py --confident-only --save-csv
    python extract_templates.py --score-thr 5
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
from verify_glrt import estimate_f0, standard_16qam_phase_fracs
from extract_valid_symbols import detect_symbols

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


def kmeans1d(x, k=3, iters=100):
    """一维 k-means，返回升序中心和每个点的类别（0..k-1）。"""
    x = np.asarray(x, float)
    centers = np.percentile(x, np.linspace(100.0 / (2 * k),
                                          100 - 100.0 / (2 * k), k))
    labels = np.zeros(len(x), dtype=int)
    for _ in range(iters):
        labels = np.argmin(np.abs(x[:, None] - centers[None, :]), axis=1)
        new = centers.copy()
        for i in range(k):
            m = labels == i
            if m.any():
                new[i] = x[m].mean()
        if np.allclose(new, centers):
            break
        centers = new
    order = np.argsort(centers)
    remap = np.empty(k, dtype=int)
    remap[order] = np.arange(k)
    return centers[order], remap[labels]


def constellation_table():
    """(phase_frac, amp_level) 的 16 个组合，顺序与固件 qam16_constellation 一致。

    amp_level: 0=内圈，1=中圈，2=外圈
    """
    a13 = np.arctan(1.0 / 3.0)
    a3 = np.arctan(3.0)
    f13 = a13 / TWO_PI
    f3 = a3 / TWO_PI
    fm3 = (np.pi - a3) / TWO_PI
    fm13 = (np.pi - a13) / TWO_PI
    return [
        (0.125, 0), (0.125, 2), (0.375, 0), (0.375, 2),
        (0.625, 0), (0.625, 2), (0.875, 0), (0.875, 2),
        (f13, 1), (f3, 1), (fm3, 1), (fm13, 1),
        ((np.pi + a13) / TWO_PI, 1), ((np.pi + a3) / TWO_PI, 1),
        ((TWO_PI - a3) / TWO_PI, 1), ((TWO_PI - a13) / TWO_PI, 1),
    ]


def main():
    parser = argparse.ArgumentParser(description="按相位+幅度分 16 类，提取模板波形")
    parser.add_argument("csv", nargs="?",
                        default="data/rotate_with_bias_dc.csv")
    parser.add_argument("--column", default="Ib")
    parser.add_argument("--fs", type=float, default=500.0)
    parser.add_argument("--f-rot", type=float, default=0.0)
    parser.add_argument("--symbol-ms", type=float, default=2000.0)
    parser.add_argument("--send-ms", type=float, default=1000.0)
    parser.add_argument("--phi0", type=int, default=0)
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
    phi0 = args.phi0 % P
    fracs = standard_16qam_phase_fracs()
    n_sym = (len(y) - phi0) // P

    rows, offs = detect_symbols(y, fs, f0, P, S, phi0, fracs, n_sym,
                                args.uncertain_gap)
    if not rows:
        raise RuntimeError("没有解出符号")

    ks = np.array([r[0] for r in rows], dtype=int)
    js = np.array([r[1] for r in rows], dtype=int)
    scores = np.array([r[2] for r in rows])
    cvals = np.array([r[3] for r in rows])
    avals = np.array([r[4] for r in rows])
    bvals = np.array([r[5] for r in rows])
    uncertain = np.array([r[6] for r in rows], dtype=bool)

    amps = np.hypot(avals, bvals)     # 保持段正弦幅度 ≈ 目标幅度

    keep = scores >= args.score_thr
    if args.confident_only:
        keep &= ~uncertain
    if keep.sum() == 0:
        raise RuntimeError("没有有效符号")

    ks, js, amps = ks[keep], js[keep], amps[keep]
    det_frac = fracs[js]

    # ---- 幅度 3 档聚类 ----------------------------------------------------
    centers, levels = kmeans1d(amps, k=3)
    r = centers / centers[0]
    print(f"[INFO] 幅度聚类中心 = {np.round(centers, 4)}")
    print(f"[INFO] 比例 = 1 : {r[1]:.3f} : {r[2]:.3f}"
          f"  (标准 1 : 2.236 : 3)")

    # ---- (相位, 幅度档) -> 星座类 ----------------------------------------
    table = constellation_table()

    def class_of(frac, level):
        for idx, (f, lv) in enumerate(table):
            if lv == level and abs(f - frac) < 1e-3:
                return idx
        return -1

    cls = np.array([class_of(f, lv) for f, lv in zip(det_frac, levels)])
    n_invalid = int((cls < 0).sum())
    print(f"[INFO] 有效符号 {len(cls)}，能映射到星座类 {len(cls) - n_invalid}，"
          f"未知组合 {n_invalid}")

    # ---- 每类提取模板 -----------------------------------------------------
    t_send = np.arange(S) / fs * 1000.0
    templates = np.full((16, S), np.nan)
    counts = np.zeros(16, dtype=int)
    for cidx in range(16):
        m = cls == cidx
        counts[cidx] = int(m.sum())
        if not m.any():
            continue
        seg = np.array([y[phi0 + k * P: phi0 + k * P + S] for k in ks[m]])
        templates[cidx] = seg.mean(axis=0)

    print("[INFO] 各类符号数量：")
    for cidx, (f, lv) in enumerate(table):
        print(f"   class {cidx:2d}  相位 {f:.4f}  幅度档 {lv}  n={counts[cidx]}")

    prefix = args.out_prefix or args.csv.rsplit(".", 1)[0] + "_templates"

    # ---- 图 1：幅度聚类 ---------------------------------------------------
    fig, ax = plt.subplots(figsize=(9, 3.2), facecolor=SURFACE)
    ax.hist(amps, bins=50, color=BLUE, alpha=0.8)
    for cval in centers:
        ax.axvline(cval, color=RED, linestyle="--", linewidth=1.0)
    ax.set_xlabel("保持段幅度 A", color=INK_SECONDARY)
    ax.set_ylabel("数量", color=INK_SECONDARY)
    ax.grid(True, color=GRID, linewidth=0.5, alpha=0.5)
    ax.set_facecolor(SURFACE)
    fig.tight_layout()
    fig.savefig(f"{prefix}_amp_hist.png", dpi=args.dpi,
                facecolor=SURFACE, bbox_inches="tight")

    # ---- 图 2：16 个类的模板（4×4） --------------------------------------
    fig, axes = plt.subplots(4, 4, figsize=(16, 11), facecolor=SURFACE,
                             sharex=True)
    axes = axes.ravel()
    for cidx, (f, lv) in enumerate(table):
        ax = axes[cidx]
        m = cls == cidx
        if m.any():
            seg = np.array([y[phi0 + k * P: phi0 + k * P + S] for k in ks[m]])
            ax.plot(t_send, seg.T, color=BLUE, linewidth=0.35, alpha=0.18)
            ax.plot(t_send, seg.mean(axis=0), color=RED, linewidth=1.4)
            ax.axvline(f * S / fs * 1000.0, color=ORANGE, linestyle="--",
                       linewidth=1.0)
        ax.set_title(f"类 {cidx}：φ={f:.3f}, 档={lv}\n"
                     f"n={counts[cidx]}", fontsize=9, color=INK_PRIMARY)
        ax.grid(True, color=GRID, linewidth=0.5, alpha=0.5)
        ax.set_facecolor(SURFACE)
    for ax in axes:
        ax.set_xlabel("发送周期内时间 (ms)", fontsize=8, color=INK_SECONDARY)
    fig.tight_layout()
    fig.savefig(f"{prefix}_classes.png", dpi=args.dpi,
                facecolor=SURFACE, bbox_inches="tight")

    # ---- CSV --------------------------------------------------------------
    if args.save_csv:
        meta = pd.DataFrame({
            "class": np.arange(16),
            "phase_frac": [f for f, _ in table],
            "amp_level": [lv for _, lv in table],
            "count": counts,
            "amp_center": [centers[lv] for _, lv in table],
        })
        temp = pd.DataFrame(templates,
                            columns=[f"s{i}" for i in range(S)])
        out = pd.concat([meta, temp], axis=1)
        path = f"{prefix}.csv"
        out.to_csv(path, index=False)
        print(f"[INFO] 模板已保存: {path}")

    print(f"[INFO] 图片已保存，前缀: {prefix}_*.png")
    if not args.no_show:
        plt.show()


if __name__ == "__main__":
    main()
