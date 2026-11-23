#!/usr/bin/env python3
"""把两个 CSV 的同一列（默认 Ib）对齐画在同一张图里。

默认行为：
  1. 去掉开头那段直线（激励前的无效采集），自动检测起点；
  2. 两条曲线各自减去平均值（去直流），对齐到同一条 0 基线；
  3. 幅值保持原样，不缩放、不归一化；输出到 plots/。

    python plot_ib_compare.py                          # 去头 + 去直流对齐
    python plot_ib_compare.py --no-demean              # 去头，保留原始直流电平
    python plot_ib_compare.py --scale-b 2              # 再把 5V 那条 ×2（仅显示用）
"""

from __future__ import annotations

import argparse
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
from scipy import signal

from plot_csv_waveforms import (GRID_COLOR, SERIES_COLORS, TEXT_PRIMARY,
                                TEXT_SECONDARY, _load_csv)

HERE = Path(__file__).resolve().parent


def _first_rise(y: np.ndarray, win: int = 31) -> int:
    """第一个上升沿的位置（用中值滤波后的电平判断，避开纹波）。"""
    mid = (np.percentile(y, 95) + np.percentile(y, 5)) / 2
    st = (signal.medfilt(y, win) > mid).astype(int)
    idx = [c for c in np.flatnonzero(np.diff(st) != 0) if st[c] == 0 and st[c + 1] == 1]
    return int(idx[0]) if idx else 0


def _trim_leading_flat(y: np.ndarray, probe: int = 200, band_frac: float = 0.02,
                       k: float = 6.0, hold: int = 20) -> int:
    """返回有效数据起点：跳过开头那段恒定不动（直线）的采集。

    判定方法：取开头 probe 点的中位数作为基准，波动门限取
    max(k × 首段噪声, band_frac × 全程峰峰值)；连续 hold 点都在门限外，
    才算信号真正开始。
    """
    y = np.asarray(y, dtype=float)
    if y.size < probe + hold:
        return 0
    y0 = np.median(y[:probe])
    sigma = 1.4826 * np.median(np.abs(y[:probe] - y0))  # 稳健的噪声估计
    span = np.percentile(y, 99.5) - np.percentile(y, 0.5)
    thr = max(k * sigma, band_frac * span)

    outside = np.abs(y - y0) > thr
    if not outside.any():
        return 0
    run = np.convolve(outside.astype(int), np.ones(hold, dtype=int), mode="valid")
    hits = np.flatnonzero(run == hold)
    return int(hits[0]) if hits.size else int(np.argmax(outside))


def plot_column_compare(file_a: str | Path, file_b: str | Path,
                        column: str = "Ib", scale_b: float = 2.0,
                        out_path: str | Path | None = None,
                        fs: float | None = None, ylabel: str | None = None,
                        title: str | None = None, trim_flat: bool = True,
                        demean: bool = True,
                        label_a: str | None = None,
                        label_b: str | None = None,
                        zoom: float | None = None,
                        zoom_start: float = 2.0,
                        align_edge: bool = False) -> Path:
    """画 file_a 与 file_b 的同一列于同一张图。

    trim_flat: 去掉开头直线段（无效数据），并把两条曲线的起点对齐到 0
    demean:    各自减去平均值，对齐到同一条 0 基线（幅值不缩放）
    scale_b:   file_b 的显示倍数，默认 2（仅显示用，不改原始数据）
    title:     图标题；None 表示不画标题
    label_a/label_b: 图例文字，默认用文件名
    zoom:      给出窗口长度（秒）时，右侧加一栏局部放大（需要 fs）
    zoom_start: 放大窗口的起点（秒，相对去头后的数据）
    align_edge: 把 file_b 平移到与 file_a 的上升沿对齐（两次采集起点相位不同时用）
    """
    file_a, file_b = Path(file_a), Path(file_b)
    ya = _load_csv(file_a)[column].to_numpy()
    yb = _load_csv(file_b)[column].to_numpy()

    if trim_flat:
        start_a = _trim_leading_flat(ya)
        start_b = _trim_leading_flat(yb)
        print(f"[去头] {file_a.name}: 去掉前 {start_a} 点")
        print(f"[去头] {file_b.name}: 去掉前 {start_b} 点")
        ya, yb = ya[start_a:], yb[start_b:]

    if demean:
        ya = ya - ya.mean()
        yb = yb - yb.mean()
    if scale_b != 1:
        yb = yb * scale_b

    # 去头后两个文件都从 0 开始，起点对齐
    xa = np.arange(len(ya)) / fs if fs else np.arange(len(ya))
    xb = np.arange(len(yb)) / fs if fs else np.arange(len(yb))

    if align_edge:
        shift = _first_rise(ya) - _first_rise(yb)  # 以 a 的上升沿为基准
        step = 1.0 / fs if fs else 1.0
        xb = xb + shift * step
        keep = xb >= 0
        xb, yb = xb[keep], yb[keep]
        print(f"[对齐] 把 {file_b.name} 平移 {shift / (fs or 1) * 1000:+.0f} ms 对齐上升沿")

    if zoom:
        if not fs:
            raise ValueError("zoom 需要同时给出 fs（采样率）")
        fig = plt.figure(figsize=(13, 4.6), dpi=150)
        gs = fig.add_gridspec(1, 2, width_ratios=[2.3, 1])
        ax = fig.add_subplot(gs[0, 0])
        axz = fig.add_subplot(gs[0, 1], sharey=ax)
    else:
        fig, ax = plt.subplots(figsize=(11, 4.6), dpi=150)
        axz = None

    label_a = label_a or f"{file_a.stem} {column}"
    label_b = label_b or f"{file_b.stem} {column}"
    for a in ([ax] if axz is None else [ax, axz]):
        a.plot(xa, ya, linewidth=0.9, color=SERIES_COLORS[0], label=label_a)
        a.plot(xb, yb, linewidth=0.9, color=SERIES_COLORS[1], label=label_b)
        a.axhline(0, color=GRID_COLOR, linewidth=0.9, zorder=0)  # 公共 0 基线

    if title:
        ax.set_title(title, color=TEXT_PRIMARY, fontsize=13, loc="left", pad=26)
    ax.legend(loc="lower left", bbox_to_anchor=(0, 1.0), ncol=2, frameon=False,
              fontsize=9, labelcolor=TEXT_PRIMARY, borderaxespad=0,
              handlelength=1.6, columnspacing=1.8)

    ax.set_xlabel("Time (s)" if fs else "Sample index",
                  color=TEXT_SECONDARY, fontsize=10)
    if ylabel:
        ax.set_ylabel(ylabel, color=TEXT_SECONDARY, fontsize=10)

    for a in ([ax] if axz is None else [ax, axz]):
        a.grid(True, color=GRID_COLOR, linewidth=0.7)
        a.set_axisbelow(True)
        for side in ("top", "right"):
            a.spines[side].set_visible(False)
        for side in ("left", "bottom"):
            a.spines[side].set_color(GRID_COLOR)
        a.tick_params(colors=TEXT_SECONDARY, labelsize=9)

    ax.margins(x=0)
    if axz is not None:
        axz.set_xlim(zoom_start, zoom_start + zoom)
        axz.set_xlabel("Time (s)", color=TEXT_SECONDARY, fontsize=10)
        axz.tick_params(labelleft=False)
        axz.set_title("局部放大", color=TEXT_PRIMARY, fontsize=12, loc="left", pad=26)

    fig.tight_layout()
    if out_path is None:
        tag = "aligned" if demean else "raw"
        suffix = "_zoom" if axz is not None else ""
        if align_edge:
            suffix += "_edgealigned"
        out_path = (HERE / "plots" /
                    f"{column.lower()}_compare_{tag}_{file_a.stem}_vs_{file_b.stem}{suffix}.png")
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out_path, facecolor="white", bbox_inches="tight", pad_inches=0.12)
    plt.close(fig)
    return out_path


def main() -> None:
    parser = argparse.ArgumentParser(description="对比两个 CSV 的同一列波形")
    parser.add_argument("file_a", nargs="?",
                        default=HERE / "vofa+_coil_1v.csv", help="基准文件")
    parser.add_argument("file_b", nargs="?",
                        default=HERE / "vofa+_coil_5v.csv", help="对比文件")
    parser.add_argument("--column", default="Ib", help="列名，默认 Ib")
    parser.add_argument("--scale-b", type=float, default=2.0,
                        help="file_b 的显示倍数，默认 2（--scale-b 1 表示不缩放）")
    parser.add_argument("--label-a", default="线圈", help="图例第一项文字，默认 线圈")
    parser.add_argument("--label-b", default="电磁铁", help="图例第二项文字，默认 电磁铁")
    parser.add_argument("--no-trim", action="store_true", help="不去掉开头的直线段")
    parser.add_argument("--no-demean", action="store_true",
                        help="不去直流，保留各自原始电平")
    parser.add_argument("-o", "--out", default=None, help="输出 PNG 路径")
    parser.add_argument("--fs", type=float, default=None, help="采样率 Hz，给出后横轴为秒")
    parser.add_argument("--ylabel", default=None, help="纵轴标题")
    parser.add_argument("--title", default=None, help="图标题")
    parser.add_argument("--zoom", type=float, default=None,
                        help="局部放大窗口长度（秒），右侧加一栏放大图，需配合 --fs")
    parser.add_argument("--zoom-start", type=float, default=2.0,
                        help="放大窗口起点（秒），默认 2")
    parser.add_argument("--align-edge", action="store_true",
                        help="把 file_b 平移到与 file_a 的上升沿对齐")
    args = parser.parse_args()

    png = plot_column_compare(args.file_a, args.file_b, column=args.column,
                              scale_b=args.scale_b, out_path=args.out, fs=args.fs,
                              ylabel=args.ylabel, title=args.title,
                              trim_flat=not args.no_trim, demean=not args.no_demean,
                              label_a=args.label_a, label_b=args.label_b,
                              zoom=args.zoom, zoom_start=args.zoom_start,
                              align_edge=args.align_edge)
    print(f"[完成] {png}")


if __name__ == "__main__":
    main()
