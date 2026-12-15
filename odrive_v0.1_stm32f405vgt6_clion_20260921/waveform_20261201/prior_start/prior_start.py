"""用已知序列定位每个周期的信号起点（起点先验法）。

原理：
1. 已知序列给出每个符号的期望相位 frac（标准 16-QAM 的 12 个相位之一）；
2. 期望起点位置 = 周期边界 + round(frac·send_len)；
3. 在该位置 ±TOL_MS 内取块差分 |step| 最大处，作为该符号的信号起点。

序列起始偏移 SEQ_OFFSET 默认自动搜索（使所有符号的台阶强度之和最大）。

参数全部是本文件顶部的常量，直接在编辑器里改、点运行即可，没有命令行参数。

输出：
    plots/<数据名>_prior.png      全信号 + 期望位置 + 实测起点
    plots/<数据名>_prior_dev.png  每个符号的起点偏差
    data/<数据名>_prior_start.csv 每个符号的结果
"""

import os
import sys

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from matplotlib import font_manager

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)                    # waveform_20261201
sys.path.insert(0, os.path.join(ROOT, "main_threshold"))

from threshold_start import remove_dc                                    # noqa: E402
from verify_edges_prior import build_sequence, standard_16qam_phase_fracs  # noqa: E402
from find_edges_block import block_step                                   # noqa: E402

# ---------------------------------------------------------------------------
# 参数（全部在这里改）
# ---------------------------------------------------------------------------
# data_file = "5hz_rotate_flag.csv"
# data_file =  "qam_i_rotate.csv"

data_file = "tmag5273_20261215_153118.csv"
# columm = "Ib"
# columm = "field_mT"

CSV_FILE = os.path.join(ROOT, "prior_start", "data", data_file)
COLUMN = "field_mT"
FS = 15000.0

# data_file = "5hz_rotate_flag_180.csv"
# CSV_FILE = os.path.join(ROOT, "main_threshold", "data", data_file)
# COLUMN = "Ib"
# FS = 500.0

# 载波频率（唯一要改的旋钮）：发送窗 = 1 个载波周期，符号周期 = 2 个
FREQ_HZ = 5.0
SEND_MS = 1000.0 / FREQ_HZ
PERIOD_MS = 2 * SEND_MS
# 时间参数按发送窗比例推导（5 Hz 时 10 ms / 6 ms，1 Hz 时 50 ms / 30 ms）
WINDOW_MS = SEND_MS * 0.05      # 块差分窗口
TOL_MS = SEND_MS * 0.03         # 搜索半径（< 相邻相位间距一半 0.0738·send）

# 已知序列（切换点：按数据使用的固件表选择）
#   std     : qam16_constellation（原表）
#   alt     : qam16_constellation_alt（t_ratio>0.5 减 0.5、幅度取负，俗称 180° 表）
#   both    : std/alt 交错（debug_coil_16qam_both）
#   uniform : 旧版均匀 12 相位
SEQUENCE = "alt"
SEQ_OFFSET = 2              # 本数据从表序号 2 开始；None = 自动搜索
DC_PREFIX_MS = 4000.0       # 开头直流探测段；0 = 退回整段均值
THR = 0.02                  # 台阶强度门限（V）
SAVE_CSV = True
SHOW = True
DPI = 150

# ---------------------------------------------------------------------------
# 中文字体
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


def complex_fracs(kind):
    """已知序列在复平面上的期望相位 frac。

    alt 表把 t_ratio 减 0.5 再用负幅度发送，物理上是同一个标准点：
    复相位 = t_ratio + 0.5（仅对搬移过的成员）。
    """
    seq = build_sequence(kind)
    if kind in ("std", "uniform"):
        return seq.copy()
    std = build_sequence("std")
    base = std if kind == "alt" else np.repeat(std, 2)   # both = std/alt 交错
    exp = seq.copy()
    exp[seq < base - 0.4] += 0.5
    return exp


def table_index(kind, cls):
    """序列序号 → 标准星座表序号（both 的两条成员共用一个标准点）。"""
    cls = np.asarray(cls)
    return cls // 2 if kind == "both" else cls


def locate_starts(y, fs, period_ms, send_ms, window_ms, tol_ms, sequence,
                  seq_offset=None):
    """按已知序列定位每个符号的信号起点。

    返回 (P, seq, seq_off, ks, exp_idx, start_idx, step_val)，
    exp_idx / start_idx 为绝对采样索引。
    """
    P = int(round(period_ms * fs / 1000.0))
    send_len = send_ms * fs / 1000.0
    w = max(1, int(round(window_ms * fs / 1000.0)))
    tol = max(1, int(round(tol_ms * fs / 1000.0)))

    step = block_step(y, w)
    n = len(step) // P
    assert n > 0, "数据不足一个符号周期"

    fracs = standard_16qam_phase_fracs()
    # 相邻相位最小间距（采样点），TOL 必须小于它的一半，避免搜到邻符号的沿
    min_gap = int(np.min(np.diff(np.round(fracs * send_len))))
    assert 2 * tol <= min_gap, "TOL_MS 超过相邻相位间距的一半"

    seq = build_sequence(sequence)

    def exp_idx(off, k):
        frac = float(seq[(k + off) % len(seq)])
        return k * P + int(round(frac * send_len)) % P

    def peak(pos):
        lo, hi = max(0, pos - tol), min(len(step), pos + tol + 1)
        i = lo + int(np.argmax(np.abs(step[lo:hi])))
        return i, float(step[i])

    if seq_offset is None:
        def score(off):
            return sum(abs(peak(exp_idx(off, k))[1]) for k in range(n))
        seq_off = max(range(len(seq)), key=score)
    else:
        seq_off = seq_offset % len(seq)

    ks = np.arange(n)
    exp_idxv = np.array([exp_idx(seq_off, k) for k in ks], dtype=int)
    starts, vals = [], []
    for p in exp_idxv:
        i, v = peak(int(p))
        starts.append(i)
        vals.append(v)
    return (P, seq, seq_off, ks, exp_idxv, np.array(starts, dtype=int),
            np.array(vals))


def main():
    df = pd.read_csv(CSV_FILE)
    if COLUMN not in df.columns:
        raise KeyError(f"CSV 中没有列 {COLUMN}，可用列: {list(df.columns)}")
    y = remove_dc(df[COLUMN].to_numpy(float), FS, DC_PREFIX_MS)

    P, seq, seq_off, ks, exp_idxv, start_idx, step_val = locate_starts(
        y, FS, PERIOD_MS, SEND_MS, WINDOW_MS, TOL_MS, SEQUENCE, SEQ_OFFSET)
    n = len(ks)
    exp_ms = (exp_idxv - ks * P) / FS * 1000.0
    start_ms = (start_idx - ks * P) / FS * 1000.0
    dev_ms = (start_idx - exp_idxv) / FS * 1000.0
    ok = np.abs(step_val) >= THR

    print(f"[INFO] 符号 {n}，序列 {SEQUENCE} 偏移 {seq_off}，"
          f"台阶达标 {int(ok.sum())}/{n}")
    print(f"[INFO] 起点偏差 dev_ms（实测 − 期望）：中位 {np.median(dev_ms):+.2f}"
          f"（系统延迟），std {np.std(dev_ms):.2f}，"
          f"|dev|≤2 ms {100*np.mean(np.abs(dev_ms) <= 2):.0f}%")
    print(f"[INFO] 台阶强度 |step|：中位 {np.median(np.abs(step_val)):.3f} V")
    print("前 10 个符号（k / 期望位置 ms / 实测起点 ms / 偏差 ms）:")
    for k, em, sm, dm in zip(ks[:10], exp_ms, start_ms, dev_ms):
        print(f"  {k:4d}  {em:9.1f}  {sm:9.1f}  {dm:+6.1f}")

    base = os.path.basename(CSV_FILE).rsplit(".", 1)[0]
    plots_dir = os.path.join(HERE, "plots")
    os.makedirs(plots_dir, exist_ok=True)
    t = np.arange(len(y)) / FS

    # ---- 图 1：全信号 + 期望位置 / 实测起点 ------------------------------
    fig, ax = plt.subplots(figsize=(16, 4.4), facecolor=SURFACE)
    ax.plot(t, y, color=BLUE, linewidth=0.25)
    # 期望位置全部标出（不依赖是否检出），检出的起点叠加在上面
    ax.plot(exp_idxv / FS, y[exp_idxv], "x", color=RED, markersize=3,
            alpha=0.6, label=f"期望位置 ({len(exp_idxv)})")
    ax.plot(start_idx[ok] / FS, y[start_idx[ok]], "^", color=ORANGE,
            markersize=4, label=f"实测起点 ({int(ok.sum())})")
    ax.set_xlabel("时间 (s)", color=INK_SECONDARY)
    ax.set_ylabel(COLUMN, color=INK_SECONDARY)
    ax.grid(True, color=GRID, linewidth=0.4, alpha=0.4)
    ax.legend(loc="upper right", frameon=False, fontsize=9)
    ax.set_facecolor(SURFACE)
    fig.tight_layout()
    p1 = os.path.join(plots_dir, base + "_prior.png")
    fig.savefig(p1, dpi=DPI, facecolor=SURFACE, bbox_inches="tight")

    # ---- 图 2：每符号偏差 ------------------------------------------------
    fig, ax = plt.subplots(figsize=(13, 3.4), facecolor=SURFACE)
    ax.plot(ks, dev_ms, "o", color=BLUE, markersize=3)
    ax.axhline(0, color=GRID, linewidth=0.8)
    ax.axhline(TOL_MS, color=RED, linestyle=":", linewidth=0.8)
    ax.axhline(-TOL_MS, color=RED, linestyle=":", linewidth=0.8)
    ax.set_xlabel("符号序号", color=INK_SECONDARY)
    ax.set_ylabel("起点偏差 (ms)", color=INK_SECONDARY)
    ax.grid(True, color=GRID, linewidth=0.4, alpha=0.4)
    ax.set_facecolor(SURFACE)
    fig.tight_layout()
    p2 = os.path.join(plots_dir, base + "_prior_dev.png")
    fig.savefig(p2, dpi=DPI, facecolor=SURFACE, bbox_inches="tight")
    print(f"[INFO] 图片已保存: {p1}, {p2}")

    if SAVE_CSV:
        data_dir = os.path.join(HERE, "data")
        os.makedirs(data_dir, exist_ok=True)
        out = pd.DataFrame({
            "symbol": ks,
            "seq_frac": seq[(ks + seq_off) % len(seq)],
            "expected_idx": exp_idxv,
            "expected_ms": exp_ms,
            "start_idx": start_idx,
            "start_ms": start_ms,
            "dev_ms": dev_ms,
            "step": step_val,
            "ok": ok,
        })
        path = os.path.join(data_dir, base + "_prior_start.csv")
        out.to_csv(path, index=False, float_format="%.6f")
        print(f"[INFO] 已保存: {path}")

    if SHOW:
        plt.show()


if __name__ == "__main__":
    main()
