# QAM_AmplitudeCycle

在固定周期内循环切换 QAM 幅度（非阻塞）。

```c
static void QAM_AmplitudeCycle(PWM_t *pwm, const float *levels,
                               int count, uint32_t period_ms);
```

| 参数 | 说明 |
| --- | --- |
| `pwm` | PWM 句柄 |
| `levels` | 幅度序列，按顺序循环输出 |
| `count` | 序列长度 |
| `period_ms` | 每个幅度保持的时间（ms） |

## 用法

在 `while (1)` 中反复调用即可，不阻塞 CPU：

```c
const float qam_levels[] = {0.0f, 1.0f};

while (1) {
  QAM_AmplitudeCycle(&pwm, qam_levels,
                     sizeof(qam_levels) / sizeof(qam_levels[0]), 4000);
}
```

序列 `{0.0f, 1.0f}` + 周期 4000ms 等效于原来的：

```c
PWM_SetVoltage(&pwm, 0.0f);  HAL_Delay(4000);
PWM_SetVoltage(&pwm, 1.0f);  HAL_Delay(4000);
```

## 说明

- 起始先输出 `levels[0]`（上例中为 `0.0f`）。
- 状态（当前索引、上次时间戳）保存在 `static` 变量里，**一个函数只对应一路输出**；多路独立切换需改为传结构体。
- 支持任意档数，例如 `{0.2f, 0.5f, 1.0f}` 会依次循环。

# QAM_AmplitudeProfile

在固定周期内的**不同时间点**切换 QAM 幅度，周期结束后自动重复。

```c
static void QAM_AmplitudeProfile(PWM_t *pwm, const QAM_Step_t *steps,
                                 int count, uint32_t period_ms,
                                 QAM_ProfileState_t *state);
```

`QAM_Step_t` 用 `t_ratio`（周期内相对位置，0.0 ~ 1.0）指定切换时刻：

```c
static const QAM_Step_t qam_steps[] = {
    {0.0f, 0.0f},   // 周期起点：0.0
    {0.2f, 1.0f},   // 20% 处：1.0
    {0.6f, 0.5f},   // 60% 处：0.5，直到周期结束
};
QAM_ProfileState_t state = {0};

while (1) {
  QAM_AmplitudeProfile(&pwm, qam_steps, 3, 10000, &state);  // 周期 10s
}
```

以上配置的输出：`0~2s → 0.0`，`2~6s → 1.0`，`6~10s → 0.5`，然后循环。

## 说明

- 时间点不要求排序，查找的是"已到达的时间点中最大的那个"。
- 建议表中包含 `t_ratio = 0` 的项，作为周期起点的默认幅度。
- 状态由调用者持有，`{0}` 初始化即从周期起点开始；如需中途复位，重新清零 `state` 即可。
- 只在跨过时间点时写一次 PWM，不会每个循环都重复设置。

# QAM_AmplitudeGatedProfile

每个周期起点**强制输出 0**，到达目标时间点后再切换到目标幅度。

```c
static void QAM_AmplitudeGatedProfile(PWM_t *pwm, const QAM_Step_t *steps,
                                      int count, uint32_t period_ms,
                                      QAM_ProfileState_t *state);
```

```c
static const QAM_Step_t qam_steps[] = {
    {0.2f, 1.0f},   // 周期 20% 处：0 -> 1.0
};
QAM_ProfileState_t state = {0};

while (1) {
  QAM_AmplitudeGatedProfile(&pwm, qam_steps, 1, 10000, &state);
}
```

输出：`0~2s → 0`，`2~10s → 1.0`，下个周期开始时重新回到 0。

## 说明

- 与 `QAM_AmplitudeProfile` 的区别：起点无条件为 0，不依赖表里是否有 `t_ratio = 0` 的项。
- 表中 `t_ratio` 必须 > 0，`t_ratio = 0` 的项会被忽略。
- 同样支持多个目标点：每个时间点之后切到对应幅度，直到周期结束。

# QAM_AmplitudeSequence

多个周期依次循环，**每个周期起点都强制输出 0**，周期内可各带多个时间点。

```c
static void QAM_AmplitudeSequence(PWM_t *pwm,
                                  const QAM_PeriodPattern_t *patterns,
                                  int pattern_count,
                                  QAM_SequenceState_t *state);
```

```c
static const QAM_Step_t pattern_a[] = {
    {0.2f, 1.0f},   // 20% 处：0 -> 1.0
    {0.6f, 0.5f},   // 60% 处：1.0 -> 0.5
};
static const QAM_Step_t pattern_b[] = {
    {0.1f, 0.5f},   // 10% 处：0 -> 0.5
};
static const QAM_PeriodPattern_t patterns[] = {
    {pattern_a, 2, 1000},   // 周期 1000ms
    {pattern_b, 1, 500},    // 周期 500ms
};
QAM_SequenceState_t state = {0};

while (1) {
  QAM_AmplitudeSequence(&pwm, patterns, 2, &state);
}
```

完整循环 1500ms：

```
pattern_a: 0~200ms 0V │ 200~600ms 1.0V │ 600~1000ms 0.5V
pattern_b: 0~50ms  0V │ 50~500ms  0.5V
→ 回到 pattern_a
```

## 说明

- 每个 pattern 的周期长度可以不同。
- 周期回绕时会立即写一次 0，保证每周期起点幅度为 0。
- 表中 `t_ratio` 需 > 0；`period_ms = 0` 的项会被跳过并保持 0 输出。

# QAM_AmplitudeSequenceHold

在 `QAM_AmplitudeSequence` 基础上，每个 pattern 的周期结束后**再多保持 `hold_periods` 个完整周期**，
保持期间不写 0，保持结束后才回到 0 并进入下一个 pattern。

```c
static void QAM_AmplitudeSequenceHold(PWM_t *pwm,
                                      const QAM_PeriodPattern_t *patterns,
                                      int pattern_count,
                                      int hold_periods,
                                      QAM_HoldSequenceState_t *state);
```

`hold_periods = 1`、pattern 周期 1000ms、`{0.2 -> 1.0}` 时：

```
0~200ms     0V      第一个周期起点 0
200~1000ms  1.0V    到达目标时间点切换
1000~2000ms 1.0V    保持一个完整周期（不写 0）
2000ms      0V      保持结束，进入下一个 pattern
```

`hold_periods = 0` 时行为退化为 `QAM_AmplitudeSequence`。

# 16QAM 演示（debug_coil_16qam）

每个符号占一个周期（默认 1000ms），符号 = 相位（弧度）+ 幅度。

- 相位：**一个完整相位周期 2π 对应一个时间周期**，映射为 `t_ratio = phase_rad / 2π`
- 相位点：12 个，`QAM16_PHASE(k) = k * 2π / 12`
- 幅度：3 档 `{0.5, 1.0, 1.5}` V
- 符号：16 个，由星座表 `qam16_constellation` 定义

```c
#define QAM16_PHASE_COUNT   12
#define QAM16_SYMBOL_COUNT  16
#define QAM16_PERIOD_MS     1000
#define QAM16_TWO_PI        6.28318530718f
#define QAM16_PHASE(k)      ((float)(k) * QAM16_TWO_PI / (float)QAM16_PHASE_COUNT)

typedef struct {
  float phase_rad;   // 0 ~ 2π
  float amplitude;   // V
} QAM16_Symbol_t;

static const QAM16_Symbol_t qam16_constellation[16] = {
    {QAM16_PHASE(0),  0.5f}, {QAM16_PHASE(1),  1.0f}, ...
};
```

映射示例（周期 1000ms）：

| 相位 | 周期内时间 |
| --- | --- |
| 0 | 0 ms（周期起点立即切换） |
| 30° = 2π/12 | 83.3 ms |
| 90° = 6π/12 | 250 ms |
| 330° = 22π/12 | 916.7 ms |

每个符号的波形：`周期起点 0V → 相位时刻切到该符号幅度 → 周期结束 → 下一符号`。
16 个符号依次循环，一帧 16 秒（周期长度可改）。

修改 `qam16_constellation` 即可换成你需要的星座映射（相位用弧度、幅度用 V 直接写）。

> 注：相位 0 对应 `t_ratio = 0`，表示周期一开始就切到目标幅度，该符号没有 0V 段。
> 若希望所有符号都保留 0V 起始段，请把相位取在 (0, 2π) 内。

# 16QAM + 保持（debug_coil_16qam_hold）

与 `debug_coil_16qam` 使用同一张星座表，但调用 `QAM_AmplitudeSequenceHold`，
每个符号的周期结束后**再保持一个完整周期**（`hold_periods = 1`）才回到 0。

周期 2000ms、相位 30°（166.7ms）时单个符号：

```
0~166.7ms     0V       周期起点
166.7~2000ms  目标幅度 到达相位时间点切换
2000~4000ms   目标幅度 保持一个完整周期
4000ms        0V       进入下一个符号
```

16 个符号一帧 = 16 × 2 × 2000ms = 64s。改 `QAM16_PERIOD_MS` 或
`QAM_AmplitudeSequenceHold` 的 `hold_periods` 参数即可调整。

# A/B 两相双向电压（debug_coil_ab）

线圈跨接 DRV8301 的 A、B 两相（A = TIM1_CH1/CH1N，B = TIM1_CH2/CH2N）。

```c
int PWM_Single_AB_Example(PWM_t* pwm);             // 启动 A/B 两相，初始 50%/50%
int PWM_SetVoltageAB(PWM_t* pwm, float voltage);   // 带符号电压，正 = A 高 B 低
```

换算：

```
dutyA = 0.5 + V / (2·Vbus)
dutyB = 0.5 - V / (2·Vbus)
```

- `V > 0`：A 相占空比更大 → A 高 B 低 → **正电流**
- `V < 0`：B 相占空比更大 → 反向电流
- `V` 限幅在 `±PWM_VOLTAGE_LIMIT`（当前 ±2V），占空比只在 0.4~0.6 之间

注意：这里沿用 `PWM_SetVoltage` 的方向约定（CCR 越大相电压越高），
**不要**套用 `FOCDriver_setPwm` / `coil_setPWM` 的 `(1-dc)*ARR` 反向约定。
若实测方向相反，把 `dutyA/dutyB` 的 `+k/-k` 对调即可。

`debug_coil_ab()` 依次输出 +1V / 0V / -1V / 0V 验证两个方向。
后续 QAM 幅度表传带符号值、把调用点换成 `PWM_SetVoltageAB` 即可输出双向 QAM。
