# Graph Report - BSP_V1  (2026-11-28)

## Corpus Check
- Corpus is ~26,858 words - fits in a single context window. You may not need a graph.

## Summary
- 145 nodes · 300 edges · 9 communities
- Extraction: 85% EXTRACTED · 15% INFERRED · 0% AMBIGUOUS · INFERRED: 45 edges (avg confidence: 0.85)
- Token cost: 43,505 input · 0 output

## Community Hubs (Navigation)
- Motor & Debug Entries
- QAM16 Modulation Concepts
- CurrentSense Calibration
- Coil Debug Demos
- ADC Sampling & QAM Main
- PWM Initialization
- QAM Sequence Engine
- PWM Voltage Conventions
- Current PID Control

## God Nodes (most connected - your core abstractions)
1. `CurrentSense_Init()` - 16 edges
2. `PWM_Single_AB_Example()` - 16 edges
3. `setCurrentSense()` - 14 edges
4. `PWM_SetVoltageAB()` - 13 edges
5. `QAM_AmplitudeSequenceHold()` - 8 edges
6. `CurrentSense_Get2RawVoltage()` - 7 edges
7. `QAM_AmplitudeSequence()` - 7 edges
8. `QAM_AmplitudeSequenceContinue()` - 7 edges
9. `debug_coil_16qam demo` - 7 edges
10. `PWM_t handle` - 7 edges

## Surprising Connections (you probably didn't know these)
- `PWM_VOLTAGE_LIMIT (±2V clamp)` --implements--> `PWM_SetVoltageAB()`  [INFERRED]
  Debug/README.md → STM32/pwm/pwm.c
- `PWM_Single_AB_Example` --implements--> `PWM_Single_AB_Example()`  [INFERRED]
  Debug/README.md → STM32/pwm/pwm.c
- `PWM_SetVoltage` --implements--> `PWM_SetVoltage()`  [INFERRED]
  Debug/README.md → STM32/pwm/pwm.c
- `PWM_SetVoltageAB (signed voltage)` --implements--> `PWM_SetVoltageAB()`  [EXTRACTED]
  Debug/README.md → STM32/pwm/pwm.c
- `CurrentSense_Init()` --calls--> `ADC_Injected_Init()`  [INFERRED]
  CurrentSense/currentSense.c → STM32/adc/adc_sampling.c

## Import Cycles
- None detected.

## Hyperedges (group relationships)
- **QAM amplitude waveform generator family (cycle/profile/gated/sequence/hold)** — bsp_v1_debug_readme_qam_amplitudecycle, bsp_v1_debug_readme_qam_amplitudeprofile, bsp_v1_debug_readme_qam_amplitudegatedprofile, bsp_v1_debug_readme_qam_amplitudesequence, bsp_v1_debug_readme_qam_amplitudesequencehold, bsp_v1_debug_readme_qam_step_t, bsp_v1_debug_readme_qam_periodpattern_t [EXTRACTED 1.00]
- **16QAM constellation-driven demo flow** — bsp_v1_debug_readme_debug_coil_16qam, bsp_v1_debug_readme_debug_coil_16qam_hold, bsp_v1_debug_readme_qam16_constellation, bsp_v1_debug_readme_qam16_symbol_t, bsp_v1_debug_readme_16qam, bsp_v1_debug_readme_qam_amplitudesequencehold [EXTRACTED 1.00]
- **A/B two-phase bidirectional voltage drive on DRV8301** — bsp_v1_debug_readme_debug_coil_ab, bsp_v1_debug_readme_pwm_setvoltageab, bsp_v1_debug_readme_pwm_single_ab_example, bsp_v1_debug_readme_drv8301, bsp_v1_debug_readme_duty_conversion, bsp_v1_debug_readme_ccr_direction_convention, bsp_v1_debug_readme_pwm_voltage_limit [EXTRACTED 1.00]

## Communities (9 total, 0 thin omitted)

### Community 0 - "Motor & Debug Entries"
Cohesion: 0.08
Nodes (4): debug_main(), debug_motorSetTime(), Motor_runMode_stepDegreesTime(), Motor_UpdatePID()

### Community 1 - "QAM16 Modulation Concepts"
Cohesion: 0.13
Nodes (20): 16QAM (phase + amplitude symbol modulation), debug_coil_16qam demo, debug_coil_16qam_hold demo (per-symbol hold), PWM_t handle, qam16_constellation (16-symbol star table), QAM16_PERIOD_MS (1000 ms per symbol), QAM16_PHASE(k) macro, QAM16_PHASE_COUNT (12 phase points) (+12 more)

### Community 2 - "CurrentSense Calibration"
Cohesion: 0.28
Nodes (15): CurrentSense_ADC_Callback(), CurrentSense_ADC_Callback_Test(), CurrentSense_Calibrate(), CurrentSense_Calibrate2Voltage(), CurrentSense_Calibrate3Voltage(), CurrentSense_Example(), CurrentSense_Get2Current(), CurrentSense_Get2RawCurrent() (+7 more)

### Community 3 - "Coil Debug Demos"
Cohesion: 0.27
Nodes (16): CurrentSense_Init(), debug_coil(), debug_coil_16qam(), debug_coil_16qam_both(), debug_coil_16qam_continue(), debug_coil_16qam_hold(), debug_coil_ab(), debug_coil_bias_sweep() (+8 more)

### Community 4 - "ADC Sampling & QAM Main"
Cohesion: 0.22
Nodes (7): QAM_main(), QAM_run(), ADC_Example(), ADC_Injected_Get2Voltage(), ADC_Injected_Get3Voltage(), ADC_Injected_GetValue(), ADC_Injected_Init()

### Community 5 - "PWM Initialization"
Cohesion: 0.29
Nodes (10): PWM_SetVoltage, debug_pwm(), PWM3_StartInit(), PWM6_StartInit(), PWM_Example(), PWM_Init(), PWM_SetVoltage(), PWM_Single_Example() (+2 more)

### Community 6 - "QAM Sequence Engine"
Cohesion: 0.26
Nodes (7): QAM_AmplitudeCycle(), QAM_AmplitudeGatedProfile(), QAM_AmplitudeProfile(), QAM_AmplitudeSequence(), QAM_AmplitudeSequenceContinue(), QAM_PatternLastAmplitude(), PWM_SetVoltageAB()

### Community 7 - "PWM Voltage Conventions"
Cohesion: 0.22
Nodes (8): coil_setPWM (opposing duty convention), debug_coil_ab demo (+1V/0V/-1V/0V), DRV8301 gate driver, FOCDriver_setPwm (opposing duty convention), PWM_SetVoltageAB (signed voltage), PWM_Single_AB_Example, PWM_VOLTAGE_LIMIT (±2V clamp), TIM1_CH1/CH1N (A) and TIM1_CH2/CH2N (B)

### Community 8 - "Current PID Control"
Cohesion: 0.33
Nodes (5): current_pid(), PID_init(), PIDController_init(), PIDController_t, PIDController_update()

## Knowledge Gaps
- **9 isolated node(s):** `QAM_SequenceState_t`, `QAM_HoldSequenceState_t`, `QAM16_Symbol_t (phase_rad + amplitude)`, `QAM16_PHASE(k) macro`, `QAM16_SYMBOL_COUNT (16 symbols)` (+4 more)
  These have ≤1 connection - possible missing edges. (Counts symbols only; 32 node(s) total have ≤1 connection when file, concept and rationale nodes are included.)

## Suggested Questions
_Questions this graph is uniquely positioned to answer:_

- **Why does `PWM_t handle` connect `QAM16 Modulation Concepts` to `PWM Voltage Conventions`?**
  _High betweenness centrality (0.250) - this node is a cross-community bridge._
- **Are the 13 inferred relationships involving `CurrentSense_Init()` (e.g. with `ADC_Injected_Init()` and `debug_coil()`) actually correct?**
  _`CurrentSense_Init()` has 13 INFERRED edges - model-reasoned connections that need verification._
- **What connects `QAM_SequenceState_t`, `QAM_HoldSequenceState_t`, `QAM16_Symbol_t (phase_rad + amplitude)` to the rest of the system?**
  _9 weakly-connected nodes found - possible missing edges._
- **Should `Motor & Debug Entries` be split into smaller, more focused modules?**
  _Cohesion score 0.0812807881773399 - nodes in this community are weakly interconnected._
- **Why does `PWM_SetVoltageAB()` connect `QAM Sequence Engine` to `Current PID Control`, `Coil Debug Demos`, `PWM Initialization`, `PWM Voltage Conventions`?**
  _High betweenness centrality (0.200) - this node is a cross-community bridge._
- **Are the 13 inferred relationships involving `PWM_Single_AB_Example()` (e.g. with `PWM_Single_AB_Example` and `debug_coil()`) actually correct?**
  _`PWM_Single_AB_Example()` has 13 INFERRED edges - model-reasoned connections that need verification._
- **Should `QAM16 Modulation Concepts` be split into smaller, more focused modules?**
  _Cohesion score 0.1341991341991342 - nodes in this community are weakly interconnected._