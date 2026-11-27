# 数据处理链路交付包

## 目录结构

```
delivery_20261124/
├── 数据处理链路说明.md          方法/结果说明
├── plot_post_step.py            台阶后波形提取与绘图（主脚本）
├── constellation_from_1s.py     1s 信号幅度/相位提取 + 星座图
├── compare_freq_correction.py   频率修正前后星座对比
├── verify_glrt.py               GLRT 台阶/相位检测（依赖）
├── verify_edges_prior.py        边沿先验检测（依赖）
├── find_edges_block.py          块差分（依赖）
├── extract_valid_symbols.py     有效符号提取（依赖）
├── extract_templates.py         16 类模板（依赖）
├── data/                        原始数据 + 提取结果 CSV
└── plots/                       所有生成的图
```

## 运行

```bash
cd delivery_20261124

# 1) 台阶后波形提取与 12/16 类分组
python plot_post_step.py data/16qam_with_rotate.csv --save-csv

# 2) 1s 相干解调 + 星座图（含实测模板、频率修正、漂移补偿）
python constellation_from_1s.py data/16qam_with_rotate.csv --save-csv

# 3) 频率修正前后对比图
python compare_freq_correction.py data/16qam_with_rotate.csv --no-show
```

- 图输出到 `plots/`
- CSV 输出到 `data/`

## 关键输出

| 文件 | 内容 |
| --- | --- |
| `plots/16qam_with_rotate_post_by_phase.png` | 12 相位分组（台阶后） |
| `plots/16qam_with_rotate_post_classes_1s.png` | 16 类（竖线后 1s） |
| `plots/16qam_with_rotate_1s_const_constellation.png` | 星座图 |
| `plots/16qam_with_rotate_1s_const_drift_compare.png` | 漂移补偿前后 |
| `plots/16qam_with_rotate_1s_const_template.png` | 实测模板 |
| `plots/16qam_with_rotate_1s_const.csv` → `data/` | 每符号幅度/相位 |

## 依赖

Python 3 + numpy / pandas / matplotlib / scipy
