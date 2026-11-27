"""对阈值起点后的 1 s 信号做相干解调，绘制 IEEE 格式星座图。

每个符号：
1. 阈值法找相位起点，截取 1 s；
2. 以段起点为 n = 0，最小二乘拟合
       y ≈ c + a·cos(ωn) + b·sin(ωn)
   得到相干分量 I = a、Q = b，幅度 A = √(I²+Q²)，相位 φ = atan2(Q, I)；
3. 对 z = I − jQ 取共轭，用标准 16-QAM 网格搜索全局旋转（盲对齐）；
   alt 表的“折相位 + 负幅度”在复平面上是同一个标准点，无需已知序列；
4. 只绘制 (I,Q) 星座：IEEE 单栏宽，600 dpi PNG。

与 constellation_threshold.py 的区别：
   - 那里相位直接来自“起点时间”（时域 t_ratio）；
   - 这里 I/Q 来自 1 s 正弦的相干拟合。负幅度符号会自然表现为 π 相位，
     因此不需要额外展开就能区分 16 个符号。

用法：
    cd waveform_20261123
    python main_threshold/coherent_constellation.py
    python main_threshold/coherent_constellation.py --no-align
    python main_threshold/coherent_constellation.py --save-csv

输出：
    plots/<名>_coh_const.png       IEEE 格式，600 dpi
    data/<名>_coh_const.csv        I/Q / 幅度 / 相位（--save-csv）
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
from ieee_style import apply_ieee_style, ieee_figsize, save_ieee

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

TWO_PI = 2.0 * np.pi


def wrap_pi(x):
    return (x + np.pi) % TWO_PI - np.pi


def main():
    data_file = "rotate_with_bias_dc.csv"
    # data_file = "rotate_with_180_bias_dc.csv"
    data_path = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                             "data", data_file)
    ap = argparse.ArgumentParser(description="1s 信号相干解调 + 星座图")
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
                    help="相干积分长度（默认 1000 ms = 1 个载波周期）")
    ap.add_argument("--f-rot", type=float, default=1.0)
    ap.add_argument("--no-align", dest="align", action="store_false",
                    help="不做盲对齐，显示原始 I/Q")
    ap.add_argument("--save-csv", action="store_true")
    ap.add_argument("--out-prefix", default=None)
    ap.add_argument("--dpi", type=int, default=600,
                    help="PNG 分辨率（IEEE 线条图要求 ≥600 dpi）")
    ap.add_argument("--no-show", action="store_true")
    args = ap.parse_args()

    if args.no_show:
        matplotlib.use("Agg")

    apply_ieee_style()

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
        seg = y[s:s + W]
        # n 以段起点为 0，拟合出的相位就是段起点的载波相位
        c, a, bb = fit_sine(seg, np.arange(W), w)
        if not np.all(np.isfinite([c, a, bb])):
            continue
        rows.append((k, st, s, st / S, float(a), float(bb)))

    if not rows:
        raise RuntimeError("没有解出符号，检查 --thr / --guard-ms")

    ks = np.array([r[0] for r in rows], dtype=int)
    starts = np.array([r[1] for r in rows], dtype=int)
    idx_abs = np.array([r[2] for r in rows], dtype=int)
    tr = np.array([r[3] for r in rows])
    I = np.array([r[4] for r in rows])
    Q = np.array([r[5] for r in rows])
    amps = np.hypot(I, Q)
    phi = np.arctan2(Q, I)

    centers, _ = kmeans1d(amps, 3)
    r0 = centers[0] if centers[0] > 0 else 1.0
    r_norm = amps / r0

    # ---- 盲对齐（不使用已知序列） --------------------------------------
    # 拟合得到 z = e^{−jC}·s，s 是标准 16-QAM 点。
    # alt 表的“相位折到前半周期 + 负幅度”在复平面上就是同一个 s：
    # 时间移 0.5 周期（相位 +π）与电流反向（幅度 −1）相乘正好还原，
    # 所以不需要已知序列表，直接拿标准 16-QAM 网格搜索全局旋转。
    tab = constellation_table()
    frac_tab = np.array([t[0] for t in tab])
    lev_tab = np.array([t[1] for t in tab])
    ideal = (centers[lev_tab] / r0) * np.exp(1j * TWO_PI * frac_tab)

    z = (I - 1j * Q) / r0          # 共轭：把 sin 载波造成的镜像变成旋转

    def align_cost(gamma):
        zr = z * np.exp(1j * gamma)
        d = np.abs(zr[:, None] - ideal[None, :]) ** 2
        return float(np.min(d, axis=1).sum())

    # 16-QAM 对 90° 旋转对称，只需在 [0, 90°) 内搜索
    coarse = np.deg2rad(np.arange(0.0, 90.0, 0.1))
    g0 = float(coarse[np.argmin([align_cost(g) for g in coarse])])
    fine = g0 + np.deg2rad(np.arange(-0.1, 0.1, 0.002))
    gamma = float(fine[np.argmin([align_cost(g) for g in fine])])

    z_al = z * np.exp(1j * gamma)
    if args.align:
        I_al, Q_al = np.real(z_al), np.imag(z_al)
    else:
        I_al, Q_al = np.real(z), np.imag(z)

    d = np.abs(z_al[:, None] - ideal[None, :])
    lab = np.argmin(d, axis=1)
    err = np.angle(z_al * np.conj(ideal[lab]))

    print(f"[INFO] 周期 {n}，解出 {len(rows)} 个符号，相干积分 {W} 点 "
          f"({args.win_ms:g} ms)")
    print(f"[INFO] 幅度中心（内/中/外）：{centers[0]:.4f} / {centers[1]:.4f} / "
          f"{centers[2]:.4f}，比例 1 : {centers[1]/r0:.2f} : {centers[2]/r0:.2f}")
    print(f"[INFO] 盲对齐旋转 γ = {np.degrees(gamma):+.2f}°（标准 16-QAM 网格）")
    print(f"[INFO] 对齐后相位误差：中位 {np.degrees(np.median(err)):+.1f}°，"
          f"std {np.degrees(np.std(err)):.1f}°，"
          f"≤10° {100*np.mean(np.abs(err) <= np.radians(10)):.0f}%")
    print(f"[INFO] 最近理想点（std 表）分类结果：")
    uniq, cnt = np.unique(np.stack([frac_tab[lab], lev_tab[lab]], axis=1),
                          axis=0, return_counts=True)
    order = np.lexsort((uniq[:, 1], uniq[:, 0]))
    for i in order:
        f, lv = uniq[i]
        print(f"   phase={f:.4f}  level={int(lv)}  n={int(cnt[i])}")

    # ---- 只画星座图（IEEE 格式） ---------------------------------------
    base = os.path.basename(args.csv).rsplit(".", 1)[0]
    here = os.path.dirname(os.path.abspath(__file__))
    prefix = args.out_prefix or os.path.join(here, "plots", base + "_coh_const")
    os.makedirs(os.path.dirname(prefix), exist_ok=True)

    plt.close("all")   # 清掉之前的图，只保留这一张

    fig, ax = plt.subplots(figsize=ieee_figsize("single", 3.3))
    ax.scatter(I_al, Q_al, s=9, marker="o", facecolors="#0072B2",
               edgecolors="none", alpha=0.70,
               label=f"Measured ({len(rows)})")
    ax.scatter(centers[lev_tab] / r0 * np.cos(TWO_PI * frac_tab),
               centers[lev_tab] / r0 * np.sin(TWO_PI * frac_tab),
               s=55, marker="x", color="#D55E00", linewidths=1.0,
               label="Ideal 16-QAM")
    ax.axhline(0, color="0.6", linewidth=0.5)
    ax.axvline(0, color="0.6", linewidth=0.5)
    ax.set_aspect("equal")
    lim = 1.06 * max(3.0, float(np.max(np.abs(I_al))),
                     float(np.max(np.abs(Q_al))))
    ax.set_xlim(-lim, lim)
    ax.set_ylim(-lim, lim)
    ax.set_xlabel(r"$I$")
    ax.set_ylabel(r"$Q$")
    ax.legend(loc="lower center", bbox_to_anchor=(0.5, 1.01), ncol=2,
              handletextpad=0.4, columnspacing=1.4, borderaxespad=0.0)
    fig.tight_layout(pad=0.3)
    png = save_ieee(fig, prefix, dpi=args.dpi)

    print(f"[INFO] 图片已保存: {png}")

    if args.save_csv:
        out = pd.DataFrame({
            "symbol": ks,
            "start_index": idx_abs,
            "start_ms": starts / fs * 1000.0,
            "t_ratio": tr,
            "I_norm": I_al,
            "Q_norm": Q_al,
            "amp": amps,
            "amp_norm": r_norm,
            "phi_deg": np.degrees(phi),
            "phi_aligned_deg": np.degrees(np.angle(z_al)),
            "class_frac": frac_tab[lab],
            "class_level": lev_tab[lab],
            "phase_err_deg": np.degrees(err),
        })
        data_dir = os.path.join(here, "data")
        os.makedirs(data_dir, exist_ok=True)
        path = os.path.join(data_dir, base + "_coh_const.csv")
        out.to_csv(path, index=False, float_format="%.6f")
        print(f"[INFO] 已保存: {path}")

    if not args.no_show:
        plt.show()


if __name__ == "__main__":
    main()
