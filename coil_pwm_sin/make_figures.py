#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""生成报告配图（fig1~fig4）：纯标准库画 SVG，再用无头 Chrome 转 PNG

数值全部取自 coil_pwm_sin_compare.py 的模型与同一套 PARAMS，保证图文一致。
运行：python3 make_figures.py
"""

import math
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import coil_pwm_sin_compare as M   # noqa: E402

P = M.PARAMS
COIL = M.make_coil()
F0, I_PK, F_SW, RIPPLE = P["f0"], P["I_pk"], P["f_sw"], P["ripple_pp"]
OUT = os.path.join(HERE, "figs")

C_SIN = "#2563eb"
C_PWM = "#f97316"
C_SQR = "#10b981"
C_CU = "#f97316"
C_DRV = "#94a3b8"
INK = "#1f2937"
MUTE = "#6b7280"
FAINT = "#9ca3af"
GRID = "#e5e7eb"

FONT = ('font-family="Noto Sans CJK SC, Noto Sans CJK JP, '
        'Source Han Sans SC, sans-serif"')


class Plot:
    """把数据坐标映射到像素坐标"""

    def __init__(self, x0, y0, w, h, xr, yr, logx=False):
        self.x0, self.y0, self.w, self.h = x0, y0, w, h
        self.xr, self.yr, self.logx = xr, yr, logx

    def X(self, v):
        a, b = self.xr
        if self.logx:
            return self.x0 + (math.log10(v) - math.log10(a)) / \
                (math.log10(b) - math.log10(a)) * self.w
        return self.x0 + (v - a) / (b - a) * self.w

    def Y(self, v):
        a, b = self.yr
        return self.y0 + self.h - (v - a) / (b - a) * self.h


def _fmt(spec, v):
    return spec(v) if callable(spec) else spec.format(v)


def grid(p, yticks, ylabel, xticks=(), xlabel="", yfmt="{:g}", xfmt="{:g}"):
    parts = []
    for v in yticks:
        yy = p.Y(v)
        parts.append(f'<line x1="{p.x0}" y1="{yy:.1f}" x2="{p.x0+p.w}" y2="{yy:.1f}" '
                     f'stroke="{GRID}" stroke-width="1"/>')
        parts.append(f'<text x="{p.x0-8}" y="{yy+4:.1f}" font-size="11" fill="{FAINT}" '
                     f'text-anchor="end">{_fmt(yfmt, v)}</text>')
    for v in xticks:
        xx = p.X(v)
        parts.append(f'<line x1="{xx:.1f}" y1="{p.y0}" x2="{xx:.1f}" y2="{p.y0+p.h}" '
                     f'stroke="#f5f6f8" stroke-width="1"/>')
        parts.append(f'<text x="{xx:.1f}" y="{p.y0+p.h+18}" font-size="11" fill="{FAINT}" '
                     f'text-anchor="middle">{_fmt(xfmt, v)}</text>')
    if ylabel:
        parts.append(f'<text x="{p.x0-52}" y="{p.y0+p.h/2:.0f}" font-size="12" fill="{MUTE}" '
                     f'text-anchor="middle" transform="rotate(-90 {p.x0-52} '
                     f'{p.y0+p.h/2:.0f})">{ylabel}</text>')
    if xlabel:
        parts.append(f'<text x="{p.x0+p.w/2:.0f}" y="{p.y0+p.h+42}" font-size="12" fill="{MUTE}" '
                     f'text-anchor="middle">{xlabel}</text>')
    return parts


def poly(p, xs, ys, color, width=2.2, dash=None, opacity=1.0):
    pts = " ".join(f"{p.X(x):.1f},{p.Y(y):.1f}" for x, y in zip(xs, ys))
    extra = f' stroke-dasharray="{dash}"' if dash else ""
    return (f'<polyline points="{pts}" fill="none" stroke="{color}" stroke-width="{width}"'
            f'{extra} opacity="{opacity}" stroke-linejoin="round"/>')


# ---------------------------------------------------------------- fig1 功率分解
def fig1():
    results = []
    specs = [("正弦电流", M.spec_sine(F0, I_PK), True),
             (f"PWM 电流 {F_SW/1000:.0f} kHz", M.spec_pwm_current(F0, I_PK, F_SW, RIPPLE), False),
             ("方波 PWM 100 Hz", M.spec_square_voltage(COIL, F0, I_PK), False)]
    v_pk = abs(COIL.Z(F0)) * I_PK
    for label, spec, linear in specs:
        p_cu = M.copper_loss(COIL, spec)
        p_drv = (M.driver_linear(p_cu, M.i_peak(spec), v_pk) if linear
                 else M.driver_class_d(p_cu, M.i_rms(spec)))
        results.append((label, p_cu, p_drv))

    W, H = 880, 430
    p = Plot(96, 96, 640, 270, (0, len(results)), (0, 3.0))
    parts = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" '
             f'viewBox="0 0 {W} {H}" {FONT}>',
             f'<rect width="{W}" height="{H}" fill="#ffffff"/>',
             f'<text x="96" y="44" font-size="20" fill="{INK}">同一线圈、等基波电流下的功率分解</text>',
             f'<text x="96" y="66" font-size="12" fill="{MUTE}">'
             f'f0=100 Hz，Î=1.0 A，R_dc=2.16 Ω，L=3 mH，f_sw=20 kHz，纹波 20% pp</text>']
    parts += grid(p, [0, 0.5, 1.0, 1.5, 2.0, 2.5, 3.0], "功率 (W)")
    gw = p.w / len(results)
    bw = 58
    for i, (label, p_cu, p_drv) in enumerate(results):
        cx = p.x0 + gw * (i + 0.5)
        x1 = cx - bw / 2
        parts.append(f'<rect x="{x1:.1f}" y="{p.Y(p_cu):.1f}" width="{bw}" '
                     f'height="{(p_cu/3.0)*p.h:.1f}" fill="{C_CU}" rx="2"/>')
        parts.append(f'<rect x="{x1:.1f}" y="{p.Y(p_cu+p_drv):.1f}" width="{bw}" '
                     f'height="{(p_drv/3.0)*p.h:.1f}" fill="{C_DRV}" rx="2"/>')
        parts.append(f'<text x="{cx:.0f}" y="{p.Y(p_cu+p_drv)-10:.1f}" font-size="13" '
                     f'fill="{INK}" text-anchor="middle"{"" if p_cu+p_drv<2.9 else ""}>'
                     f'{p_cu+p_drv:.2f} W</text>')
        parts.append(f'<text x="{cx:.0f}" y="{p.y0+p.h+22}" font-size="12" fill="{INK}" '
                     f'text-anchor="middle">{label}</text>')
        parts.append(f'<text x="{cx:.0f}" y="{p.y0+p.h+40}" font-size="11" fill="{MUTE}" '
                     f'text-anchor="middle">铜损 {p_cu:.2f} W</text>')
        parts.append(f'<text x="{cx:.0f}" y="{p.y0+p.h+55}" font-size="11" fill="{MUTE}" '
                     f'text-anchor="middle">驱动 {p_drv:.2f} W</text>')
    ly = 60
    parts.append(f'<rect x="700" y="{ly}" width="12" height="12" fill="{C_CU}" rx="2"/>')
    parts.append(f'<text x="718" y="{ly+11}" font-size="12" fill="{INK}">线圈铜损</text>')
    parts.append(f'<rect x="700" y="{ly+24}" width="12" height="12" fill="{C_DRV}" rx="2"/>')
    parts.append(f'<text x="718" y="{ly+35}" font-size="12" fill="{INK}">驱动器损耗</text>')
    parts.append("</svg>")
    return W, H, "\n".join(parts)


# ---------------------------------------------------------------- fig2 R_ac
def fig2():
    W, H = 880, 430
    p = Plot(96, 96, 660, 260, (10, 1e5), (0.9, 10.5), logx=True)
    fs = [10 ** (1 + i / 160 * 4) for i in range(161)]
    ys = [COIL.R_ac(f) / COIL.R_dc() for f in fs]
    parts = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" '
             f'viewBox="0 0 {W} {H}" {FONT}>',
             f'<rect width="{W}" height="{H}" fill="#ffffff"/>',
             f'<text x="96" y="44" font-size="20" fill="{INK}">交流电阻随频率上升：PWM 谐波要乘这个倍数</text>',
             f'<text x="96" y="66" font-size="12" fill="{MUTE}">'
             f'Dowell 模型（4 层、线径 0.35 mm、填充系数 0.85），R_dc 为基准</text>']
    parts += grid(p, [1, 2, 3, 4, 5, 6, 8, 10],
                  "R_ac / R_dc",
                  [10, 100, 1e3, 1e4, 1e5], "频率 (Hz，对数)",
                  yfmt="{:g}", xfmt=lambda v: f"{v:,.0f}")
    parts.append(poly(p, fs, ys, C_PWM, 2.6))
    parts.append(f'<line x1="{p.x0}" y1="{p.Y(1):.1f}" x2="{p.x0+p.w}" y2="{p.Y(1):.1f}" '
                 f'stroke="{C_SIN}" stroke-width="1.2" stroke-dasharray="5 4"/>')
    parts.append(f'<text x="{p.x0+12}" y="{p.Y(4.4):.1f}" font-size="12" fill="{C_SIN}">'
                 f'正弦只用到 1 次谐波，几乎就是 R_dc</text>')

    for f_mark, lab, col, below in ((F0, "100 Hz 基波", C_SIN, True),
                                    (F_SW, "20 kHz 载频", C_CU, False)):
        r = COIL.R_ac(f_mark) / COIL.R_dc()
        xx, yy = p.X(f_mark), p.Y(r)
        parts.append(f'<circle cx="{xx:.1f}" cy="{yy:.1f}" r="5" fill="#fff" '
                     f'stroke="{col}" stroke-width="2"/>')
        if below:
            parts.append(f'<text x="{xx+12:.1f}" y="{yy-14:.1f}" font-size="12" fill="{col}">'
                         f'{lab}：{r:.2f}×</text>')
        else:
            parts.append(f'<text x="{xx-14:.1f}" y="{yy-14:.1f}" font-size="12" fill="{col}" '
                         f'text-anchor="end">{lab}：{r:.2f}×</text>')
    parts.append(f'<text x="96" y="{H-16}" font-size="11" fill="{FAINT}">'
                 f'注：20 kHz 以上为模型外推，实测请用阻抗分析仪扫 R_ac(f)</text>')
    parts.append("</svg>")
    return W, H, "\n".join(parts)


# ---------------------------------------------------------------- fig3 波形
def fig3():
    W, H = 880, 900
    parts = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" '
             f'viewBox="0 0 {W} {H}" {FONT}>',
             f'<rect width="{W}" height="{H}" fill="#ffffff"/>',
             f'<text x="80" y="42" font-size="20" fill="{INK}">三种电流波形：同样是 1 A 基波，形状差在哪</text>']

    def wave_sine(t):
        return I_PK * math.sin(2 * math.pi * F0 * t)

    def wave_pwm(t):
        tri = (2 / math.pi) * math.asin(math.sin(2 * math.pi * F_SW * t))
        return wave_sine(t) + (RIPPLE * I_PK / 2) * tri

    def wave_square(t, L):
        coil = M.Coil(COIL.name, COIL.R_dc20, L, COIL.N, COIL.wire_d,
                      COIL.layers, COIL.fill, COIL.T_op)
        spec = M.spec_square_voltage(coil, F0, I_PK, nmax=199)
        out = 0.0
        for f, a in spec:
            phi = math.atan2(2 * math.pi * f * L, coil.R_ac(f))
            out += a * math.sin(2 * math.pi * f * t - phi)
        return out

    panels = []

    # A：整周期，正弦 vs PWM，看上去重叠
    tA = [i * 10e-3 / 3000 for i in range(3001)]
    yA1 = [wave_sine(t) for t in tA]

    # B：放大 0.5 ms 看纹波
    t0 = 2.5e-3
    tB = [t0 + i * 0.5e-3 / 2400 for i in range(2401)]
    yB1 = [wave_sine(t) for t in tB]
    yB2 = [wave_pwm(t) for t in tB]

    # C：0.1 mH 线圈上方波驱动的电流，谐波明显
    tC = [i * 10e-3 / 3000 for i in range(3001)]
    yC1 = [wave_sine(t) for t in tC]
    yC2 = [wave_square(t, 0.1e-3) for t in tC]

    ylims = (-1.6, 1.6)
    for k, (title, note, xlim, xunit, series, xlabel) in enumerate([
        ("A. 正弦 vs PWM 电流（整周期 10 ms）",
         "两条线几乎重合：纹波幅度只有基波的 20%",
         (0, 10e-3), "ms",
         [(yA1, C_SIN, "正弦"), ([wave_pwm(t) for t in tA], C_PWM, "PWM")],
         "时间 (ms)"),
        ("B. 放大到一个载频窗口（0.5 ms）",
         "纹波在这里才有存在感，但 RMS 只占基波的 8%",
         (t0, t0 + 0.5e-3), "ms", [(yB1, C_SIN, "正弦"), (yB2, C_PWM, "PWM")],
         "时间 (ms)"),
        ("C. 方波电压驱动、低电感线圈（L=0.1 mH）",
         "电感挡不住谐波，电流被拉成方波状，铜损 +21.7%",
         (0, 10e-3), "ms", [(yC1, C_SIN, "正弦"), (yC2, C_SQR, "方波驱动")],
         "时间 (ms)"),
    ]):
        p = Plot(110, 100 + k * 280, 620, 190, xlim, ylims)
        parts.append(f'<text x="110" y="{78 + k*280}" font-size="15" fill="{INK}">{title}</text>')
        parts.append(f'<text x="110" y="{94 + k*280}" font-size="11" fill="{MUTE}">{note}</text>')
        xt = [(xlim[0] + (xlim[1] - xlim[0]) * i / 5) for i in range(6)]
        parts += grid(p, [-1.5, -1, -0.5, 0, 0.5, 1, 1.5], "电流 (A)",
                      xt, xlabel, yfmt="{:.1f}",
                      xfmt=lambda v: f"{v*1e3:.2f}")
        parts.append(f'<line x1="{p.x0}" y1="{p.Y(0):.1f}" x2="{p.x0+p.w}" y2="{p.Y(0):.1f}" '
                     f'stroke="#cbd5e1" stroke-width="1"/>')
        for ys, col, lab in series:
            if ys is None:
                continue
            ts = (tA if k == 0 else (tB if k == 1 else tC))
            parts.append(poly(p, ts, ys, col, 1.8 if k else 1.2))
        lx = 760
        for i, (_, col, lab) in enumerate(series):
            ly = 115 + k * 280 + i * 22
            parts.append(f'<line x1="{lx}" y1="{ly}" x2="{lx+22}" y2="{ly}" stroke="{col}" '
                         f'stroke-width="2.4"/>')
            parts.append(f'<text x="{lx+30}" y="{ly+4}" font-size="11" fill="{INK}">{lab}</text>')
    parts.append("</svg>")
    return W, H, "\n".join(parts)


# ---------------------------------------------------------------- fig4 灵敏度
def fig4():
    W, H = 940, 430
    parts = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" '
             f'viewBox="0 0 {W} {H}" {FONT}>',
             f'<rect width="{W}" height="{H}" fill="#ffffff"/>',
             f'<text x="76" y="42" font-size="19" fill="{INK}">'
             f'两个旋钮决定 PWM 是否真的更费电</text>']

    p_sin = M.copper_loss(COIL, M.spec_sine(F0, I_PK))

    # 左：纹波比
    p1 = Plot(86, 100, 340, 250, (0, 90), (0, 20))
    rps = [5, 10, 20, 30, 50, 80]
    ys = [(M.copper_loss(COIL, M.spec_pwm_current(F0, I_PK, F_SW, r / 100)) / p_sin - 1) * 100
          for r in rps]
    parts.append(f'<text x="86" y="76" font-size="13" fill="{INK}">A. 载频纹波比（f_sw=20 kHz）</text>')
    parts += grid(p1, [0, 5, 10, 15, 20], "铜损增量 (%)", [0, 20, 40, 60, 80],
                  "纹波峰峰值 / 基波峰值 (%)")
    parts.append(poly(p1, rps, ys, C_PWM, 2.4))
    for x, y in zip(rps, ys):
        parts.append(f'<circle cx="{p1.X(x):.1f}" cy="{p1.Y(y):.1f}" r="3.5" fill="#fff" '
                     f'stroke="{C_PWM}" stroke-width="1.8"/>')
    for x, y in zip(rps, ys):
        if x in (20, 80):
            parts.append(f'<text x="{p1.X(x):.1f}" y="{p1.Y(y)-9:.1f}" font-size="11" '
                         f'fill="{C_PWM}" text-anchor="middle">{y:+.1f}%</text>')

    # 右：电感
    p2 = Plot(560, 100, 340, 250, (0.05, 10), (0, 25), logx=True)
    ls = [0.05, 0.1, 0.3, 0.5, 1, 2, 3, 5, 10]
    ys2 = []
    for Lm in ls:
        c = M.Coil(COIL.name, COIL.R_dc20, Lm * 1e-3, COIL.N, COIL.wire_d,
                   COIL.layers, COIL.fill, COIL.T_op)
        ps = M.copper_loss(c, M.spec_sine(F0, I_PK))
        pq = M.copper_loss(c, M.spec_square_voltage(c, F0, I_PK))
        ys2.append((pq / ps - 1) * 100)
    parts.append(f'<text x="560" y="76" font-size="13" fill="{INK}">'
                 f'B. 线圈电感（方波 100 Hz 驱动）</text>')
    parts += grid(p2, [0, 5, 10, 15, 20, 25], "铜损增量 (%)",
                  [0.05, 0.1, 0.3, 1, 3, 10], "电感 L (mH，对数)")
    parts.append(poly(p2, ls, ys2, C_SQR, 2.4))
    for x, y in zip(ls, ys2):
        parts.append(f'<circle cx="{p2.X(x):.1f}" cy="{p2.Y(y):.1f}" r="3.5" fill="#fff" '
                     f'stroke="{C_SQR}" stroke-width="1.8"/>')
    for x, y in zip(ls, ys2):
        if x in (0.05, 3, 10):
            parts.append(f'<text x="{p2.X(x):.1f}" y="{p2.Y(y)-9:.1f}" font-size="11" '
                         f'fill="{C_SQR}" text-anchor="middle">{y:+.1f}%</text>')
    parts.append(f'<text x="86" y="{H-14}" font-size="11" fill="{FAINT}">'
                 f'左图：纹波越大，高频 R_ac 放大越明显；右图：电感越大，谐波电流被压得越狠</text>')
    parts.append("</svg>")
    return W, H, "\n".join(parts)


def render(name, w, h, svg_text):
    svg_path = os.path.join(OUT, name + ".svg")
    png_path = os.path.join(OUT, name + ".png")
    with open(svg_path, "w", encoding="utf-8") as fh:
        fh.write(svg_text)
    subprocess.run(["google-chrome", "--headless=new", "--disable-gpu", "--no-sandbox",
                    "--hide-scrollbars", f"--window-size={w},{h}",
                    f"--screenshot={png_path}", svg_path],
                   check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    print(f"{png_path}  ({os.path.getsize(png_path)/1024:.0f} KB)")


if __name__ == "__main__":
    os.makedirs(OUT, exist_ok=True)
    for name, fn in (("fig1_power", fig1), ("fig2_rac", fig2),
                     ("fig3_wave", fig3), ("fig4_sweep", fig4)):
        w, h, svg = fn()
        render(name, w, h, svg)
