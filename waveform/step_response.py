#!/usr/bin/env python3
"""测量方波边沿的阶跃响应时间（10-90%）。

做法：
  1. 去掉开头无效直线段；
  2. 用中值滤波后的电平判断每个边沿的方向和位置；
  3. 把每个边沿按平台电平归一化到 0-1 并对齐，逐点平均 —— 纹波与边沿不同步，
     平均后基本被抵消，得到干净的阶跃轮廓；
  4. 在平均轮廓上插值求 10% / 90% 穿越时刻，两者之差即响应时间；
     bootstrap 重采样给出不确定度。

    python step_response.py
    python step_response.py a.csv b.csv --fs 500
"""

from __future__ import annotations

import argparse
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
from scipy import signal

from plot_csv_waveforms import (GRID_COLOR, SERIES_COLORS, TEXT_PRIMARY,
                                TEXT_SECONDARY, _load_csv)
from plot_ib_compare import _trim_leading_flat

HERE = Path(__file__).resolve().parent


def _edges(y: np.ndarray, pre: int = 20, post: int = 45):
    """切出所有上升/下降边沿，归一化到 0-1（下降沿翻转成 0->1）。"""
    st = (signal.medfilt(y, 31) > (np.percentile(y, 95) + np.percentile(y, 5)) / 2).astype(int)
    # 平台电平用中位数，分位数会被纹波带偏
    hi, lo = np.median(y[st == 1]), np.median(y[st == 0])
    amp = hi - lo
    cross = [c for c in np.flatnonzero(np.diff(st) != 0) if pre <= c < len(y) - post]
    rise = np.array([(y[c - pre:c + post] - lo) / amp
                     for c in cross if st[c] == 0 and st[c + 1] == 1])
    fall = np.array([(hi - y[c - pre:c + post]) / amp
                     for c in cross if st[c] == 1 and st[c + 1] == 0])
    return rise, fall, hi, lo


def _cross_time(profile: np.ndarray, level: float, fs: float, pre: int) -> float:
    """轮廓首次穿越 level 的时刻（ms，相对边沿）。"""
    x = (np.arange(len(profile)) - pre) / fs * 1000
    for i in range(len(profile) - 1):
        if (profile[i] - level) * (profile[i + 1] - level) <= 0:
            frac = (level - profile[i]) / (profile[i + 1] - profile[i])
            return float(x[i] + frac * (x[i + 1] - x[i]))
    return float("nan")


def _t1090(profile: np.ndarray, fs: float, pre: int) -> float:
    return _cross_time(profile, 0.9, fs, pre) - _cross_time(profile, 0.1, fs, pre)


def analyze(path: str | Path, column: str = "Ib", fs: float = 500.0,
            pre: int = 20, post: int = 45, n_boot: int = 300) -> dict:
    """返回单个文件的上/下降时间及平均轮廓。"""
    path = Path(path)
    y = _load_csv(path)[column].to_numpy()
    y = y[_trim_leading_flat(y):]
    rise, fall, hi, lo = _edges(y, pre, post)

    rng = np.random.default_rng(0)
    out = {"path": path, "fs": fs, "pre": pre, "high": hi, "low": lo,
           "n_rise": len(rise), "n_fall": len(fall)}
    for name, arr in (("rise", rise), ("fall", fall)):
        prof = arr.mean(axis=0)
        boot = [_t1090(arr[rng.integers(0, len(arr), len(arr))].mean(axis=0), fs, pre)
                for _ in range(n_boot)]
        out[name] = {
            "profile": prof,
            "t": _t1090(prof, fs, pre),
            "sigma": float(np.nanstd(boot)),
            "t10": _cross_time(prof, 0.1, fs, pre),
            "t90": _cross_time(prof, 0.9, fs, pre),
        }
    return out


def plot_response(results: list[dict], labels: list[str], out_path: Path) -> Path:
    """左：上升沿；右：下降沿。都是所有边沿的平均轮廓。"""
    fig, axes = plt.subplots(1, 2, figsize=(12, 4.4), dpi=150, sharey=True)
    for ax, key, name in ((axes[0], "rise", "上升沿"), (axes[1], "fall", "下降沿")):
        for i, r in enumerate(results):
            m = r[key]
            x = (np.arange(len(m["profile"])) - r["pre"]) / r["fs"] * 1000
            c = SERIES_COLORS[i % len(SERIES_COLORS)]
            ax.plot(x, m["profile"], linewidth=1.8, color=c,
                    label=f"{labels[i]}  {m['t']:.1f} ms")
            ax.axvline(m["t10"], color=c, linewidth=0.8, linestyle=":", alpha=0.7)
            ax.axvline(m["t90"], color=c, linewidth=0.8, linestyle=":", alpha=0.7)
        for lvl in (0.1, 0.9):
            ax.axhline(lvl, color=GRID_COLOR, linewidth=1.2)
            ax.text(39, lvl + 0.02, f"{lvl:.0%}", ha="right", va="bottom",
                    fontsize=8, color=TEXT_SECONDARY)
        ax.set_xlim(-15, 40)
        ax.set_ylim(-0.05, 1.15)
        ax.set_xlabel("Time from edge (ms)", color=TEXT_SECONDARY, fontsize=10)
        ax.set_title(name, color=TEXT_PRIMARY, fontsize=12, loc="left")
        ax.legend(loc="lower right", frameon=False, fontsize=9, labelcolor=TEXT_PRIMARY)

    for ax in axes:
        ax.grid(True, color=GRID_COLOR, linewidth=0.7)
        ax.set_axisbelow(True)
        for side in ("top", "right"):
            ax.spines[side].set_visible(False)
        for side in ("left", "bottom"):
            ax.spines[side].set_color(GRID_COLOR)
        ax.tick_params(colors=TEXT_SECONDARY, labelsize=9)
    axes[0].set_ylabel("Normalized level", color=TEXT_SECONDARY, fontsize=10)

    fig.tight_layout()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out_path, facecolor="white", bbox_inches="tight", pad_inches=0.12)
    plt.close(fig)
    return out_path


def main() -> None:
    parser = argparse.ArgumentParser(description="方波边沿阶跃响应时间（10-90%）")
    parser.add_argument("file_a", nargs="?", default=HERE / "vofa+_coil_1v.csv")
    parser.add_argument("file_b", nargs="?", default=HERE / "vofa+_slip_ring.csv")
    parser.add_argument("--column", default="Ib")
    parser.add_argument("--fs", type=float, default=500.0, help="采样率 Hz，默认 500")
    parser.add_argument("--label-a", default="线圈")
    parser.add_argument("--label-b", default="线圈+滑环")
    parser.add_argument("-o", "--out", default=None, help="输出 PNG 路径")
    args = parser.parse_args()

    results = [analyze(args.file_a, args.column, args.fs),
               analyze(args.file_b, args.column, args.fs)]

    print(f"\n{'文件':<24}{'上升 10-90%':>14}{'下降 10-90%':>14}{'边沿数':>10}")
    for r in results:
        print(f"{r['path'].name:<24}{r['rise']['t']:>11.1f} ms{r['fall']['t']:>11.1f} ms"
              f"{r['n_rise']:>6}/{r['n_fall']:<3}")
    print("\nbootstrap 标准差：", end="")
    for r in results:
        print(f"  {r['path'].name}: 上升 {r['rise']['sigma']:.2f} ms / 下降 {r['fall']['sigma']:.2f} ms", end="")
    print()

    out = Path(args.out) if args.out else (
        HERE / "plots" / f"step_response_{Path(args.file_a).stem}_vs_{Path(args.file_b).stem}.png")
    png = plot_response(results, [args.label_a, args.label_b], out)
    print(f"\n[完成] {png}")


if __name__ == "__main__":
    main()
