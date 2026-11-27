"""测试阈值起点后 1 s 信号的载波频率（不使用已知序列）。

1 s 段只有 1 个载波周期，单段 FFT / 频率扫描分辨率很差；这里用
**盲网格对齐 + 跨段旋转斜率** 测频：

1. 每个周期阈值找起点，截取 1 s；以段起点为 n = 0 拟合正弦，得到 I/Q；
2. 标准 16-QAM 点 s 与测量值满足  z = e^{−jC}·s  （C 为载波相位）；
   alt 表的“折相位 + 负幅度”在复平面上是同一个 s，所以不需要序列；
3. 对 z 取共轭，用标准 16-QAM 网格搜索全局旋转 γ₀（盲对齐）；
4. 在滑动窗口内继续搜索 γ(t)，跟踪其随时间的旋转；
5. γ(t) 的斜率 = −2π·Δf，f = f_rot + Δf。

用法：
    cd waveform_20261123
    python main_threshold/frequency_check.py
    python main_threshold/frequency_check.py main_threshold/data/rotate_with_bias_dc.csv

输出：
    plots/<名>_freq_check.png   盲旋转 γ(t) 与局部频率（IEEE 双栏，600 dpi）
    data/<名>_freq_check.csv     每符号 I/Q / 幅度（--save-csv）
"""

import argparse
import os

import matplotlib
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from threshold_start import detect_start
from verify_glrt import fit_sine
from extract_templates import constellation_table, kmeans1d
from ieee_style import apply_ieee_style, ieee_figsize, save_ieee

TWO_PI = 2.0 * np.pi


def robust_line(x, y, n_iter=3):
    """稳健直线拟合 y = a + b·x，返回 (b, a)。"""
    good = np.ones(len(x), dtype=bool)
    b, a = np.polyfit(x, y, 1)
    for _ in range(n_iter):
        res = y - (a + b * x)
        med = float(np.median(res[good]))
        sig = 1.4826 * float(np.median(np.abs(res[good] - med)))
        if sig <= 0:
            break
        new = np.abs(res - med) <= 3.0 * sig
        if new.sum() < 0.6 * len(x):
            break
        good = new
        b, a = np.polyfit(x[good], y[good], 1)
    return float(b), float(a)


def main():
    data_path = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                             "data", "rotate_with_180_bias_dc.csv")

    ap = argparse.ArgumentParser(description="1 s 提取信号的盲频率测试")
    ap.add_argument("csv", nargs="?", default=data_path)
    ap.add_argument("--column", default="Ib")
    ap.add_argument("--fs", type=float, default=500.0)
    ap.add_argument("--period-ms", type=float, default=2000.0)
    ap.add_argument("--phi0", type=int, default=0)
    ap.add_argument("--thr", type=float, default=0.05)
    ap.add_argument("--guard-ms", type=float, default=30.0)
    ap.add_argument("--run", type=int, default=1)
    ap.add_argument("--signed", action="store_true")
    ap.add_argument("--win-ms", type=float, default=1000.0,
                    help="截取长度（默认 1000 ms）")
    ap.add_argument("--f-rot", type=float, default=1.0,
                    help="参考载波频率（默认 1 Hz）")
    ap.add_argument("--window", type=int, default=25,
                    help="滑动窗口符号数（默认 25）")
    ap.add_argument("--save-csv", action="store_true")
    ap.add_argument("--out-prefix", default=None)
    ap.add_argument("--dpi", type=int, default=600)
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
    W = int(round(args.win_ms * fs / 1000.0))
    w = TWO_PI * args.f_rot / fs
    phi0 = args.phi0 % P
    n_per = (len(y) - phi0) // P
    if n_per <= 0:
        raise RuntimeError("没有完整周期，检查 --fs / --period-ms / --phi0")

    ks, I, Q, t_s = [], [], [], []
    for k in range(n_per):
        b = phi0 + k * P
        st = detect_start(y[b:b + P], fs, args.guard_ms, args.thr,
                          args.run, args.signed)
        if st < 0:
            continue
        s = b + st
        if s + W > len(y):
            continue
        c, a, bb = fit_sine(y[s:s + W], np.arange(W), w)
        if not np.all(np.isfinite([c, a, bb])):
            continue
        ks.append(k)
        I.append(float(a))
        Q.append(float(bb))
        t_s.append(s / fs)

    if not I:
        raise RuntimeError("没有提取到任何段，检查 --thr / --guard-ms")

    ks = np.array(ks, dtype=int)
    I = np.array(I)
    Q = np.array(Q)
    t_s = np.array(t_s)
    amps = np.hypot(I, Q)

    # 标准 16-QAM 理想点（幅度用实测三档中心）
    centers, _ = kmeans1d(amps, 3)
    r0 = centers[0] if centers[0] > 0 else 1.0
    tab = constellation_table()
    frac_tab = np.array([t[0] for t in tab])
    lev_tab = np.array([t[1] for t in tab])
    ideal = (centers[lev_tab] / r0) * np.exp(1j * TWO_PI * frac_tab)

    # 共轭后只剩一个全局旋转：z = e^{−jC}·s
    z = (I - 1j * Q) / r0

    def cost(zs, gamma):
        zr = zs * np.exp(1j * gamma)
        d = np.abs(zr[:, None] - ideal[None, :]) ** 2
        return float(np.min(d, axis=1).sum())

    coarse = np.deg2rad(np.arange(0.0, 90.0, 0.1))
    gamma0 = float(coarse[np.argmin([cost(z, g) for g in coarse])])

    # 滑动窗口：围绕上一窗口的 γ 搜索，解决 90° 对称模糊
    win = max(5, min(args.window, len(z)))
    step = max(1, win // 5)
    gammas, t_w = [], []
    prev = gamma0
    for i in range(0, len(z) - win + 1, step):
        zs = z[i:i + win]
        gs = prev + np.deg2rad(np.arange(-45.0, 45.0, 0.05))
        g = float(gs[np.argmin([cost(zs, x) for x in gs])])
        gammas.append(g)
        t_w.append(float(np.mean(t_s[i:i + win])))
        prev = g
    gammas = np.unwrap(np.array(gammas))
    t_w = np.array(t_w)

    slope, _ = robust_line(t_w - t_w[0], gammas)
    df_est = -slope / TWO_PI
    f_global = args.f_rot + df_est
    drift = np.degrees(slope * (t_w[-1] - t_w[0]))
    f_local = args.f_rot - np.gradient(gammas, t_w) / TWO_PI

    print(f"[INFO] 提取 {len(I)} 段，每段 {W} 点 ({args.win_ms:g} ms)")
    print(f"[INFO] 全局盲旋转 γ0 = {np.degrees(gamma0):.2f}°")
    print(f"[INFO] 频率：{f_global:.6f} Hz"
          f"（Δf = {df_est:+.6f} Hz，相对 {args.f_rot:g} Hz）")
    print(f"[INFO] γ(t) 全记录漂移：{drift:+.1f}°")
    print(f"[INFO] 滑动窗口（{win} 符号）局部频率：中位 {np.median(f_local):.6f} Hz，"
          f"std {np.std(f_local):.6f} Hz，"
          f"范围 [{f_local.min():.6f}, {f_local.max():.6f}] Hz")

    # ---- 图：γ(t) + 局部频率 -------------------------------------------
    base = os.path.basename(args.csv).rsplit(".", 1)[0]
    here = os.path.dirname(os.path.abspath(__file__))
    prefix = args.out_prefix or os.path.join(here, "plots", base + "_freq_check")
    os.makedirs(os.path.dirname(prefix), exist_ok=True)

    fig, axes = plt.subplots(1, 2, figsize=ieee_figsize("double", 2.9))
    axes[0].plot(t_w - t_w[0], np.degrees(gammas - gammas[0]), "o-",
                 markersize=2.5, linewidth=0.6, color="#0072B2")
    axes[0].plot(t_w - t_w[0],
                 np.degrees((gammas[0] + slope * (t_w - t_w[0])) - gammas[0]),
                 color="#D55E00", linewidth=0.9,
                 label=f"fit: {f_global:.6f} Hz")
    axes[0].set_xlabel("Time (s)")
    axes[0].set_ylabel(r"Blind rotation $\gamma(t)$ (deg)")
    axes[0].legend(loc="upper right", handletextpad=0.4)

    axes[1].plot(t_w - t_w[0], f_local, "o-", markersize=2.5,
                 linewidth=0.6, color="#0072B2")
    axes[1].axhline(f_global, color="#D55E00", linewidth=0.8)
    axes[1].axhline(args.f_rot, color="0.55", linestyle=":", linewidth=0.7)
    axes[1].set_xlabel("Time (s)")
    axes[1].set_ylabel("Frequency (Hz)")

    for ax in axes:
        ax.grid(True, linewidth=0.4, alpha=0.3, linestyle=":")
    fig.tight_layout(pad=0.3)
    png = save_ieee(fig, prefix, dpi=args.dpi)
    print(f"[INFO] 图片已保存: {png}")

    if args.save_csv:
        data_dir = os.path.join(here, "data")
        os.makedirs(data_dir, exist_ok=True)
        out = pd.DataFrame({
            "symbol": ks,
            "start_time_s": t_s,
            "I": I,
            "Q": Q,
            "amp": amps,
        })
        path = os.path.join(data_dir, base + "_freq_check.csv")
        out.to_csv(path, index=False, float_format="%.6f")
        print(f"[INFO] 已保存: {path}")

    if not args.no_show:
        plt.show()


if __name__ == "__main__":
    main()
