"""消除相位线性漂移，并对比修正前后的星座。

思路（不使用已知序列）：
1. 阈值起点后截 1 s，相干拟合得到 I/Q；
2. 盲对齐得到全局旋转 γ0（标准 16-QAM 网格）；
3. 对齐后每个符号相对最近标准点的剩余旋转
       δ_k = angle( z_k·e^{jγ0}·conj(s_k) ) = γ0 − C(t_k)
   对 δ(t) 做稳健线性拟合 δ = a + s·t；
   s = 2π·Δf，即线性相位漂移的斜率；
4. 逐符号补偿：z_corr = z·exp(j·(γ0 − a − s·t))；
5. 对比修正前后的星座和相位误差，判断漂移是否只是频率/时基问题。

用法：
    cd waveform_20261123
    python main_threshold/drift_correct.py
    python main_threshold/drift_correct.py data/rotate_with_180_bias_dc.csv

输出：
    plots/<名>_drift_const.png     修正前 / 后星座（按时间着色）
    plots/<名>_drift_residual.png  δ(t) 拟合 + 各幅度档相位 std 对比
    data/<名>_drift.csv            每符号 δ / 修正前后相位误差（--save-csv）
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


def nearest_err(z, ideal):
    d = np.abs(z[:, None] - ideal[None, :])
    lab = np.argmin(d, axis=1)
    err = np.angle(z * np.conj(ideal[lab]))
    return lab, err


def main():
    # data_file = "rotate_with_180_bias_dc.csv"
    data_file = "rotate_with_bias_dc.csv"
    data_path = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                             "data", data_file)

    ap = argparse.ArgumentParser(description="消除相位线性漂移")
    ap.add_argument("csv", nargs="?", default=data_path)
    ap.add_argument("--column", default="Ib")
    ap.add_argument("--fs", type=float, default=500.0)
    ap.add_argument("--period-ms", type=float, default=2000.0)
    ap.add_argument("--phi0", type=int, default=0)
    ap.add_argument("--thr", type=float, default=0.05)
    ap.add_argument("--guard-ms", type=float, default=30.0)
    ap.add_argument("--run", type=int, default=1)
    ap.add_argument("--signed", action="store_true")
    ap.add_argument("--win-ms", type=float, default=1000.0)
    ap.add_argument("--f-rot", type=float, default=1.0)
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

    centers, lev_meas = kmeans1d(amps, 3)
    r0 = centers[0] if centers[0] > 0 else 1.0

    tab = constellation_table()
    frac_tab = np.array([t[0] for t in tab])
    lev_tab = np.array([t[1] for t in tab])
    ideal = (centers[lev_tab] / r0) * np.exp(1j * TWO_PI * frac_tab)

    z = (I - 1j * Q) / r0

    def cost(zs, gamma):
        zr = zs * np.exp(1j * gamma)
        d = np.abs(zr[:, None] - ideal[None, :]) ** 2
        return float(np.min(d, axis=1).sum())

    coarse = np.deg2rad(np.arange(0.0, 90.0, 0.1))
    g0 = float(coarse[np.argmin([cost(z, g) for g in coarse])])
    z0 = z * np.exp(1j * g0)
    lab0, err0 = nearest_err(z0, ideal)

    # 剩余旋转 δ(t) = γ0 − C(t)
    delta = err0.copy()
    slope, intercept = robust_line(t_s, delta)
    df_est = slope / TWO_PI
    f_est = args.f_rot + df_est
    z_corr = z * np.exp(1j * (g0 - intercept - slope * t_s))
    lab1, err1 = nearest_err(z_corr, ideal)

    period_err_ms = df_est * (args.period_ms / 1000.0) * 1000.0

    print(f"[INFO] 提取 {len(z)} 段，每段 {W} 点 ({args.win_ms:g} ms)")
    print(f"[INFO] 盲对齐 γ0 = {np.degrees(g0):.2f}°")
    print(f"[INFO] 线性漂移斜率 = {slope:+.6f} rad/s，"
          f"全记录 {np.degrees(slope*(t_s[-1]-t_s[0])):+.1f}°")
    print(f"[INFO] 等价频率偏差：Δf = {df_est:+.6f} Hz，f = {f_est:.6f} Hz")
    if args.period_ms > 0:
        print(f"[INFO] 等价周期误差：{period_err_ms:+.3f} ms "
              f"(相对 {args.period_ms:g} ms)")
    print(f"[INFO] 相位误差（全部）：修正前 std {np.degrees(np.std(err0)):.2f}°，"
          f"修正后 std {np.degrees(np.std(err1)):.2f}°")
    print(f"[INFO] ≤10°：修正前 {100*np.mean(np.abs(err0) <= np.radians(10)):.0f}%，"
          f"修正后 {100*np.mean(np.abs(err1) <= np.radians(10)):.0f}%")
    print("[INFO] 各幅度档相位 std（修正前 → 修正后）：")
    for L, name in [(0, "inner"), (1, "mid"), (2, "outer")]:
        m = lev_tab[lab1] == L
        if m.any():
            print(f"   {name:5s}: {np.degrees(np.std(err0[m])):5.2f}° → "
                  f"{np.degrees(np.std(err1[m])):5.2f}°  (n={int(m.sum())})")

    # ---- 图 1：修正前 / 后星座（按时间着色） ---------------------------
    base = os.path.basename(args.csv).rsplit(".", 1)[0]
    here = os.path.dirname(os.path.abspath(__file__))
    prefix = args.out_prefix or os.path.join(here, "plots", base + "_drift")
    os.makedirs(os.path.dirname(prefix), exist_ok=True)

    fig, axes = plt.subplots(1, 2, figsize=ieee_figsize("double", 3.0))
    for ax, zz, title in [(axes[0], z0, "(a) before: global alignment only"),
                          (axes[1], z_corr, "(b) after: linear drift removed")]:
        sc = ax.scatter(np.real(zz), np.imag(zz), c=ks, cmap="viridis",
                        s=6, marker="o", edgecolors="none", alpha=0.85)
        ax.scatter(np.real(ideal), np.imag(ideal), s=45, marker="x",
                   color="#D55E00", linewidths=0.9)
        ax.axhline(0, color="0.6", linewidth=0.4)
        ax.axvline(0, color="0.6", linewidth=0.4)
        ax.set_aspect("equal")
        ax.set_xlabel(r"$I$")
        ax.set_ylabel(r"$Q$")
        ax.set_title(title, fontsize=9)
        lim = 1.06 * max(3.0, float(np.max(np.abs(np.real(zz)))),
                         float(np.max(np.abs(np.imag(zz)))))
        ax.set_xlim(-lim, lim)
        ax.set_ylim(-lim, lim)
    cb = fig.colorbar(sc, ax=axes, fraction=0.025, pad=0.02)
    cb.set_label("Symbol index (time)", fontsize=8)
    cb.ax.tick_params(labelsize=7)
    fig.savefig(prefix + "_const.png", dpi=args.dpi)

    # ---- 图 2：δ(t) 拟合 + 各档 std 对比 -------------------------------
    fig, axes = plt.subplots(1, 2, figsize=ieee_figsize("double", 2.8))
    axes[0].plot(t_s - t_s[0], np.degrees(delta), "o", markersize=2.2,
                 color="#0072B2", alpha=0.65, markeredgewidth=0)
    axes[0].plot(t_s - t_s[0], np.degrees(intercept + slope * t_s),
                 color="#D55E00", linewidth=0.9,
                 label=f"{f_est:.6f} Hz")
    axes[0].set_xlabel("Time (s)")
    axes[0].set_ylabel(r"Residual rotation $\delta$ (deg)")
    axes[0].legend(loc="upper right", handletextpad=0.4)
    axes[0].set_title("(a) residual rotation vs time", fontsize=9)

    names, before, after = [], [], []
    for L, name in [(0, "inner"), (1, "mid"), (2, "outer")]:
        m = lev_tab[lab1] == L
        if m.any():
            names.append(name)
            before.append(np.degrees(np.std(err0[m])))
            after.append(np.degrees(np.std(err1[m])))
    names.append("all")
    before.append(np.degrees(np.std(err0)))
    after.append(np.degrees(np.std(err1)))

    xpos = np.arange(len(names))
    axes[1].bar(xpos - 0.18, before, width=0.36, color="0.65",
                label="before")
    axes[1].bar(xpos + 0.18, after, width=0.36, color="#0072B2",
                label="after")
    axes[1].set_xticks(xpos)
    axes[1].set_xticklabels(names)
    axes[1].set_ylabel("Phase error std (deg)")
    axes[1].legend(loc="upper right", fontsize=8)
    axes[1].set_title("(b) std before / after", fontsize=9)

    for ax in axes:
        ax.grid(True, linewidth=0.4, alpha=0.3, linestyle=":")
    fig.tight_layout(pad=0.3)
    png = save_ieee(fig, prefix + "_residual", dpi=args.dpi)
    print(f"[INFO] 图片已保存: {prefix}_const.png, {png}")

    if args.save_csv:
        data_dir = os.path.join(here, "data")
        os.makedirs(data_dir, exist_ok=True)
        out = pd.DataFrame({
            "symbol": ks,
            "start_time_s": t_s,
            "I_before": np.real(z0),
            "Q_before": np.imag(z0),
            "I_after": np.real(z_corr),
            "Q_after": np.imag(z_corr),
            "delta_deg": np.degrees(delta),
            "err_before_deg": np.degrees(err0),
            "err_after_deg": np.degrees(err1),
            "class_level": lev_tab[lab1],
        })
        path = os.path.join(data_dir, base + "_drift.csv")
        out.to_csv(path, index=False, float_format="%.6f")
        print(f"[INFO] 已保存: {path}")

    if not args.no_show:
        plt.show()


if __name__ == "__main__":
    main()
