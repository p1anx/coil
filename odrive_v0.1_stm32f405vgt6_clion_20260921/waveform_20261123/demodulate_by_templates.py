"""模板匹配解调：用 16 个符号类的平均波形直接判决。

做法：
1. 用 GLRT 的结果先把符号粗分成 16 类（相位 + 幅度档）；
2. 对每一类求波形和（留一法：判某个符号时，用它所在类的其它符号均值，
   避免用自己平均自己）；
3. 对每个符号波形 s(t)，计算与 16 个类模板的 MSE（去直流后），
   取最小者作为判决；
4. 与已知序列（std 表顺序）对比，统计准确率和混淆矩阵。

用法：
    python demodulate_by_templates.py
    python demodulate_by_templates.py --confident-only --save-csv
    python demodulate_by_templates.py --score-thr 5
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
from verify_glrt import estimate_f0, standard_16qam_phase_fracs, build_sequence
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
    parser = argparse.ArgumentParser(description="模板匹配解调（16 类）")
    parser.add_argument("csv", nargs="?", default="data/16qam_with_rotate.csv")
    parser.add_argument("--column", default="Ib")
    parser.add_argument("--fs", type=float, default=500.0)
    parser.add_argument("--f-rot", type=float, default=0.0)
    parser.add_argument("--symbol-ms", type=float, default=2000.0)
    parser.add_argument("--send-ms", type=float, default=1000.0)
    parser.add_argument("--phi0", type=int, default=0)
    parser.add_argument("--uncertain-gap", type=float, default=0.15)
    parser.add_argument("--score-thr", type=float, default=0.0)
    parser.add_argument("--confident-only", action="store_true")
    parser.add_argument("--no-dc", action="store_true",
                        help="不做去直流（默认会先减去各自均值）")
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

    # ---- 粗分类（GLRT 相位 + 幅度档） ------------------------------------
    centers, levels = kmeans1d(amps, k=3)
    table = constellation_table()

    def class_of(frac, level):
        for idx, (f, lv) in enumerate(table):
            if lv == level and abs(f - frac) < 1e-3:
                return idx
        return -1

    cls_glrt = np.array([class_of(fracs[j], lv)
                         for j, lv in zip(js, levels)])

    # ---- 已知序列（std 表顺序）与偏移 ------------------------------------
    seq = build_sequence(args.sequence)
    best_off = max(range(len(seq)),
                   key=lambda o: int(np.sum(cls_glrt == (ks + o) % 16)))
    expected = (ks + best_off) % 16
    acc_glrt = float(np.mean(cls_glrt == expected))

    # ---- 各类波形和（用于留一法模板） ------------------------------------
    segs = {k: y[phi0 + k * P: phi0 + k * P + S] for k in ks}
    sums = np.zeros((16, S))
    counts = np.zeros(16, dtype=int)
    for k, cidx in zip(ks, cls_glrt):
        if cidx < 0:
            continue
        sums[cidx] += segs[k]
        counts[cidx] += 1

    def prep(x):
        x = np.asarray(x, float)
        return x if args.no_dc else x - x.mean()

    # ---- 留一法模板匹配 ---------------------------------------------------
    pred = np.full(len(ks), -1, dtype=int)
    margins = np.full(len(ks), np.nan)
    for i, (k, cidx) in enumerate(zip(ks, cls_glrt)):
        s = prep(segs[k])
        dist = np.full(16, np.inf)
        for c in range(16):
            if counts[c] == 0:
                continue
            tmpl_sum = sums[c] - (segs[k] if cls_glrt[i] == c else 0.0)
            n = counts[c] - (1 if cls_glrt[i] == c else 0)
            if n <= 0:
                continue
            tmpl = prep(tmpl_sum / n)
            dist[c] = float(np.mean((s - tmpl) ** 2))
        if np.all(~np.isfinite(dist)):
            continue
        order = np.argsort(dist)
        pred[i] = int(order[0])
        if len(order) > 1:
            d0, d1 = dist[order[0]], dist[order[1]]
            margins[i] = (d1 - d0) / max(d1, 1e-12)

    valid_pred = pred >= 0
    acc_tmpl = float(np.mean(pred[valid_pred] == expected[valid_pred])) if valid_pred.any() else 0.0

    print(f"[INFO] 载波 {f0:.4f} Hz，有效符号 {len(ks)}，序列偏移 {best_off}")
    print(f"[INFO] GLRT 粗分类准确率：{acc_glrt*100:.1f}%")
    print(f"[INFO] 模板匹配（留一法）准确率：{acc_tmpl*100:.1f}% "
          f"({int((pred[valid_pred]==expected[valid_pred]).sum())}/{int(valid_pred.sum())})")
    print(f"[INFO] 判决裕量中位数 = {np.nanmedian(margins):.3f}（越小越不确定）")

    wrong = np.flatnonzero(valid_pred & (pred != expected))
    print(f"[INFO] 模板判决错误 {len(wrong)} 个")
    for i in wrong[:10]:
        print(f"   符号 {ks[i]:4d}  期望类 {expected[i]:2d}  "
              f"GLRT 类 {cls_glrt[i]:2d}  模板类 {pred[i]:2d}  "
              f"裕量 {margins[i]:.3f}")

    prefix = args.out_prefix or args.csv.rsplit(".", 1)[0] + "_tmpl"

    # ---- 图 1：混淆矩阵 ---------------------------------------------------
    cm = np.zeros((16, 16), dtype=int)
    for e, p in zip(expected[valid_pred], pred[valid_pred]):
        cm[e, p] += 1

    fig, ax = plt.subplots(figsize=(8, 7), facecolor=SURFACE)
    im = ax.imshow(cm, cmap="Blues", origin="lower")
    ax.set_xlabel("模板判决类", color=INK_SECONDARY)
    ax.set_ylabel("已知序列类", color=INK_SECONDARY)
    ax.set_xticks(range(16))
    ax.set_yticks(range(16))
    fig.colorbar(im, ax=ax, label="数量")
    ax.set_facecolor(SURFACE)
    ax.set_title(f"模板匹配混淆矩阵（准确率 {acc_tmpl*100:.1f}%）",
                 color=INK_PRIMARY)
    fig.tight_layout()
    fig.savefig(f"{prefix}_confusion.png", dpi=args.dpi,
                facecolor=SURFACE, bbox_inches="tight")

    # ---- 图 2：每类准确率 -------------------------------------------------
    per = []
    for c in range(16):
        m = (expected == c) & valid_pred
        per.append(np.mean(pred[m] == c) if m.any() else np.nan)
    fig, ax = plt.subplots(figsize=(11, 3.2), facecolor=SURFACE)
    ax.bar(range(16), np.array(per) * 100, color=BLUE, alpha=0.85)
    ax.set_xticks(range(16))
    ax.set_ylim(0, 105)
    ax.set_xlabel("符号类", color=INK_SECONDARY)
    ax.set_ylabel("准确率 (%)", color=INK_SECONDARY)
    ax.grid(True, color=GRID, linewidth=0.5, alpha=0.5, axis="y")
    ax.set_facecolor(SURFACE)
    fig.tight_layout()
    fig.savefig(f"{prefix}_per_class.png", dpi=args.dpi,
                facecolor=SURFACE, bbox_inches="tight")

    # ---- 图 3：判决裕量分布 ----------------------------------------------
    fig, ax = plt.subplots(figsize=(9, 3.0), facecolor=SURFACE)
    ax.hist(margins[valid_pred], bins=40, color=ORANGE, alpha=0.85)
    ax.axvline(np.nanmedian(margins), color=RED, linestyle="--", linewidth=1.0)
    ax.set_xlabel("判决裕量 (d1−d0)/d1", color=INK_SECONDARY)
    ax.set_ylabel("数量", color=INK_SECONDARY)
    ax.grid(True, color=GRID, linewidth=0.5, alpha=0.5)
    ax.set_facecolor(SURFACE)
    fig.tight_layout()
    fig.savefig(f"{prefix}_margin_hist.png", dpi=args.dpi,
                facecolor=SURFACE, bbox_inches="tight")

    # ---- 图 4：星座图 -----------------------------------------------------
    theta_pred = np.array([table[c][0] if c >= 0 else np.nan
                           for c in pred]) * TWO_PI
    theta_exp = np.array([table[c][0] for c in expected]) * TWO_PI
    amp_meas = amps
    iq = amp_meas * np.exp(1j * theta_pred)

    lv_amp = np.array([centers[lv] for _, lv in table])
    iq_exp = lv_amp * np.exp(1j * np.array([f for f, _ in table]) * TWO_PI)

    std_lv = np.array([0.5, 0.5 * np.sqrt(5.0), 1.5])
    amp_norm = np.array([std_lv[table[c][1]] if c >= 0 else np.nan
                         for c in pred])
    iq_norm = amp_norm * np.exp(1j * theta_pred)
    iq_std = std_lv[[lv for _, lv in table]] * np.exp(1j * np.array(
        [f for f, _ in table]) * TWO_PI)

    correct = (pred == expected) & valid_pred
    wrong = valid_pred & ~correct

    fig, axes = plt.subplots(1, 2, figsize=(13, 6), facecolor=SURFACE)
    for ax, x, x_exp, title in [
        (axes[0], iq, iq_exp, "实测幅度"),
        (axes[1], iq_norm, iq_std, "归一化到标准三档"),
    ]:
        ax.scatter(x.real[correct], x.imag[correct], s=18, color=BLUE,
                   alpha=0.6, label=f"正确 ({int(correct.sum())})")
        ax.scatter(x.real[wrong], x.imag[wrong], s=45, color=RED,
                   alpha=0.95, label=f"错误 ({int(wrong.sum())})")
        ax.scatter(x_exp.real, x_exp.imag, s=140, facecolors="none",
                   edgecolors=RED, linewidths=1.4, label="标准 16-QAM")
        ax.set_xlabel("I", color=INK_SECONDARY)
        ax.set_ylabel("Q", color=INK_SECONDARY)
        ax.set_aspect("equal")
        ax.grid(True, color=GRID, linewidth=0.5, alpha=0.5)
        ax.set_facecolor(SURFACE)
        ax.set_title(title, color=INK_PRIMARY)
        ax.legend(loc="upper right", frameon=False, fontsize=8)
    fig.tight_layout()
    fig.savefig(f"{prefix}_constellation.png", dpi=args.dpi,
                facecolor=SURFACE, bbox_inches="tight")

    if args.save_csv:
        out = pd.DataFrame({
            "symbol": ks,
            "expected_class": expected,
            "glrt_class": cls_glrt,
            "template_class": pred,
            "correct": pred == expected,
            "margin": margins,
        })
        path = f"{prefix}.csv"
        out.to_csv(path, index=False)
        print(f"[INFO] 判决表已保存: {path}")

    print(f"[INFO] 图片已保存，前缀: {prefix}_*.png")
    if not args.no_show:
        plt.show()


if __name__ == "__main__":
    main()
