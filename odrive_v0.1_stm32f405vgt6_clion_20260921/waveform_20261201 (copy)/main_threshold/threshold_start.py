"""阈值法相位起点检测（新想法验证）。

对去直流后的信号，在每个周期内从 --guard-ms 之后开始找：
    第一个 |y| > thr 的点（--signed 时用 y > thr）
把它作为该周期的相位起始点，换算成
    t_ratio = 起点索引 / (send_ms × fs / 1000)

为什么需要 guard：
周期边界处有从上一符号幅度回落到 gap 的瞬态（本数据：幅度可达 0.3 V，
约 10 ms 后才降到阈值以下）；不跳过会把这段瞬态误判为起点。
默认 10 ms，约等于标准星座最早相位 0.0512×200 ms ≈ 10.2 ms。

注意（本数据 5hz_rotate.csv：载波 5 Hz，fs 500 Hz，符号 400 ms，发送 200 ms）：
- 阈值是绝对电压，应大于 gap 的残余/瞬态，又小于最小幅度档
  （本数据 ≈0.16 V）；默认 0.08 V；
- 第一个过阈点不一定等于幅度台阶时刻：若台阶处载波恰好接近 0，
  过阈会延迟（最多约 1/4 载波周期 = 50 ms）。5 Hz 下延迟可比相位
  间隔（10~20 ms）更大，会把部分符号推到相邻相位（std 匹配约 70%）。

用法：
    cd waveform_20261123
    python main_threshold/threshold_start.py
    python main_threshold/threshold_start.py --thr 0.05 --guard-ms 30
    python main_threshold/threshold_start.py --sequence alt --save-csv

输出：
    plots/<名>_thr_starts.png  全信号 + 起点
    plots/<名>_thr_zoom.png    前几个周期局部（阈值线 / guard / 起点）
    data/<名>_thr_start.csv    每个周期的起点（--save-csv）
"""

import argparse
import os

import matplotlib
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from matplotlib import font_manager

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
GRAY = "#8a8985"


def detect_start(seg, fs, guard_ms, thr, run, signed):
    """返回周期内第一个满足条件的点；找不到返回 -1。

    run > 1 时要求连续 run 个点都过阈，可抑制孤立噪声。
    """
    g = int(round(guard_ms * fs / 1000.0))
    cnt = 0
    for i in range(g, len(seg)):
        v = seg[i] if signed else abs(seg[i])
        if v > thr:
            cnt += 1
            if cnt >= run:
                return i - (run - 1)
        else:
            cnt = 0
    return -1


def add_common_args(ap):
    """阈值起点相关参数；其它脚本复用同一份定义，保证默认值一致。"""
    ap.add_argument("--column", default="Ib")
    ap.add_argument("--fs", type=float, default=500.0)
    ap.add_argument("--period-ms", type=float, default=2000.0/5)
    ap.add_argument("--send-ms", type=float, default=1000.0/5,
                    help="相位 t_ratio 的基准，也是载波周期（默认 200 ms）")
    ap.add_argument("--phi0", type=int, default=0,
                    help="第一个周期起点（采样点，默认 0）")
    ap.add_argument("--thr", type=float, default=0.08,
                    help="过阈阈值（默认 0.08 V；需大于 gap 残余、"
                         "小于最小幅度档 ≈0.16 V）")
    ap.add_argument("--guard-ms", type=float, default=10.0,
                    help="周期起点后跳过的瞬态长度（默认 2 ms）")
    ap.add_argument("--dc-prefix-ms", type=float, default=4000.0,
                    help="开头直流探测段长度（默认 4000 ms；0 = 退回整段均值）")
    ap.add_argument("--run", type=int, default=1,
                    help="连续过阈点数（默认 1；加大可抑制孤立噪声）")
    ap.add_argument("--signed", action="store_true",
                    help="用 y > thr 而不是 |y| > thr")


def remove_dc(y, fs, prefix_ms):
    """用开头直流探测段去直流（prefix_ms = 0 时退回整段均值，会被调制拉偏）。"""
    dc_n = int(round(prefix_ms * fs / 1000.0))
    return y - (y[:dc_n].mean() if dc_n > 0 else y.mean())


def main():

    # data_file = "rotate_with_bias_dc.csv"
    data_file = "5hz_rotate.csv"
    data_file = "5hz_rotate_flag.csv"
    data_path = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                             "data", data_file)

    ap = argparse.ArgumentParser(description="阈值法相位起点检测")
    ap.add_argument("csv", nargs="?",
                    default=data_path,
                    help="输入 CSV（默认 data/rotate_with_bias_dc.csv，已去直流）")
    add_common_args(ap)
    ap.add_argument("--sequence", choices=["none", "std", "alt", "both"],
                    default="none",
                    help="可选：与已知相位序列对比，统计匹配率")
    ap.add_argument("--first", type=int, default=6,
                    help="局部图显示前几个周期（默认 6）")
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
    fs = args.fs
    y = remove_dc(df[args.column].to_numpy(float), fs, args.dc_prefix_ms)
    P = int(round(args.period_ms * fs / 1000.0))
    S = int(round(args.send_ms * fs / 1000.0))
    phi0 = args.phi0 % P
    n = (len(y) - phi0) // P
    if n <= 0:
        raise RuntimeError("没有完整周期，检查 --fs / --period-ms / --phi0")

    starts = np.array([
        detect_start(y[phi0 + k * P:phi0 + (k + 1) * P],
                     fs, args.guard_ms, args.thr, args.run, args.signed)
        for k in range(n)
    ])
    ok = starts >= 0
    ks = np.arange(n)
    idx_abs = phi0 + ks * P + starts
    start_ms = starts / fs * 1000.0
    tr = starts / S

    fracs = standard_16qam_phase_fracs()
    nearest = np.full(n, np.nan)
    dist_ms = np.full(n, np.nan)
    if ok.any():
        d = np.abs(tr[ok, None] - fracs[None, :])
        j = np.argmin(d, axis=1)
        nearest[ok] = fracs[j]
        dist_ms[ok] = d[np.arange(len(j)), j] * args.send_ms

    print(f"[INFO] 周期数 {n}，检出 {int(ok.sum())}，"
          f"阈值 {args.thr:g} V，guard {args.guard_ms:g} ms，run {args.run}")
    if not ok.any():
        print("[WARN] 没有检出任何起点，检查 --thr / --guard-ms")
        return
    print(f"[INFO] 起点相对发送周期：中位数 {np.median(tr[ok]):.4f}，"
          f"范围 [{tr[ok].min():.4f}, {tr[ok].max():.4f}]")
    print(f"[INFO] 距最近标准相位：中位数 {np.median(dist_ms[ok]):.1f} ms，"
          f"≤20 ms {100*np.mean(dist_ms[ok] <= 20):.0f}%，"
          f"≤30 ms {100*np.mean(dist_ms[ok] <= 30):.0f}%")
    print("前 10 个起点（周期 / ms / t_ratio / 最近相位 / 距离 ms）:")
    for i in range(min(10, n)):
        if ok[i]:
            print(f"  {ks[i]:4d}  {start_ms[i]:7.1f}  {tr[i]:.4f}  "
                  f"{nearest[i]:.4f}  {dist_ms[i]:5.1f}")
        else:
            print(f"  {ks[i]:4d}  ----")

    if args.sequence != "none":
        seq = build_sequence(args.sequence)

        def score(off):
            exp = seq[(ks + off) % len(seq)]
            return int(np.isclose(nearest[ok], exp[ok], atol=1e-3).sum())

        off = max(range(len(seq)), key=score)
        exp = seq[(ks + off) % len(seq)]
        match = np.isclose(nearest, exp, atol=1e-3)
        print(f"[INFO] 已知序列 ({args.sequence}) 偏移 {off}，"
              f"匹配 {int(match[ok].sum())}/{int(ok.sum())} "
              f"({100*match[ok].sum()/max(int(ok.sum()), 1):.1f}%)")

    # ---- 图 1：全信号 + 起点 --------------------------------------------
    base = os.path.basename(args.csv).rsplit(".", 1)[0]
    here = os.path.dirname(os.path.abspath(__file__))
    prefix = args.out_prefix or os.path.join(here, "plots", base + "_thr")
    os.makedirs(os.path.dirname(prefix), exist_ok=True)
    t = np.arange(len(y)) / fs

    fig, ax = plt.subplots(figsize=(16, 4.4), facecolor=SURFACE)
    ax.plot(t, y, color=BLUE, linewidth=0.25)
    ax.plot(idx_abs[ok] / fs, y[idx_abs[ok]], "^", color=RED, markersize=3,
            label=f"阈值起点 ({int(ok.sum())})")
    ax.set_xlabel("时间 (s)", color=INK_SECONDARY)
    ax.set_ylabel(args.column, color=INK_SECONDARY)
    ax.grid(True, color=GRID, linewidth=0.4, alpha=0.4)
    ax.legend(loc="upper right", frameon=False, fontsize=9)
    ax.set_facecolor(SURFACE)
    ax.set_title(f"{base}：第一个 |{args.column}| > {args.thr:g} V 的点"
                 f"（guard {args.guard_ms:g} ms）", color="k")
    fig.tight_layout()
    fig.savefig(prefix + "_starts.png", dpi=args.dpi, facecolor=SURFACE,
                bbox_inches="tight")

    # ---- 图 2：前几个周期局部 -------------------------------------------
    m = min(args.first, n)
    fig, axes = plt.subplots(m, 1, figsize=(13, 2.3 * m), facecolor=SURFACE,
                             sharex=True)
    axes = np.atleast_1d(axes)
    for k, ax in enumerate(axes):
        b = phi0 + k * P
        tt = np.arange(P) / fs * 1000.0
        ax.plot(tt, y[b:b + P], color=BLUE, linewidth=0.9)
        ax.axhline(args.thr, color=RED, linestyle=":", linewidth=0.8)
        ax.axhline(-args.thr, color=RED, linestyle=":", linewidth=0.8)
        ax.axvspan(0, args.guard_ms, color=GRAY, alpha=0.15, linewidth=0)
        if ok[k]:
            ax.axvline(start_ms[k], color=ORANGE, linewidth=1.6,
                       label="起点" if k == 0 else None)
        ax.set_ylabel(args.column, fontsize=8, color=INK_SECONDARY)
        ax.set_title(f"周期 {k}：起点 {start_ms[k]:.0f} ms，"
                     f"t_ratio={tr[k]:.4f}" if ok[k] else f"周期 {k}：未检出",
                     fontsize=9)
        ax.grid(True, color=GRID, linewidth=0.4, alpha=0.4)
        ax.set_facecolor(SURFACE)
        if k == 0 and ok[k]:
            ax.legend(loc="upper right", frameon=False, fontsize=8)
    axes[-1].set_xlabel("周期内时间 (ms)", color=INK_SECONDARY)
    fig.tight_layout()
    fig.savefig(prefix + "_zoom.png", dpi=args.dpi, facecolor=SURFACE,
                bbox_inches="tight")

    print(f"[INFO] 图片已保存: {prefix}_starts.png, {prefix}_zoom.png")

    if args.save_csv:
        data_dir = os.path.join(here, "data")
        os.makedirs(data_dir, exist_ok=True)
        out = pd.DataFrame({
            "period": ks,
            "start_index": idx_abs,
            "start_ms": start_ms,
            "t_ratio": tr,
            "nearest_frac": nearest,
            "dist_ms": dist_ms,
            "detected": ok,
        })
        path = os.path.join(data_dir, base + "_thr_start.csv")
        out.to_csv(path, index=False, float_format="%.6f")
        print(f"[INFO] 已保存: {path}")

    if not args.no_show:
        plt.show()


if __name__ == "__main__":
    main()
