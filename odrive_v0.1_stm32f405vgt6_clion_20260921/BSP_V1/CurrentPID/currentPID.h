//
// Created by xwj on 26/11/28.
// 线圈电流 PID 控制模块（新）：
// 用 CurrentSense 采样的线圈电流跟踪参考电流，输出带符号电压给差动全桥。
// 与 Debug/debug_main.c 里旧的 current_pid() 的区别：
//   1. 输出不取绝对值，可双向调节（由 sign 字段适配接线极性）；
//   2. 不依赖全局单例，CurrentSense / PWM 由调用方传入；
//   3. 反馈通道在 init 时指定（i_a / i_b / i_c 任一路）；
//   4. 返回本次施加的电压，便于上位机打印调试。
//

#ifndef CURRENT_PID_H_
#define CURRENT_PID_H_

#ifdef __cplusplus
extern "C"
{
#endif

#include "pid.h"
#include "currentSense.h"
#include "pwm.h"
#include "LowpassFilter.h"

    typedef struct
    {
        PIDController_t pid;    //!< PID 控制器（复用 PID/pid.c）
        PWM_t *pwm;             //!< 差动全桥 PWM 句柄
        CurrentSense_t *cs;     //!< 电流采样句柄
        const float *i_fb;      //!< 反馈电流通道（指向 cs->i_a / i_b / i_c 之一）
        int sign;               //!< +1/-1：输出电压极性与电流采样方向的对应关系（接线决定）
        LowPassFilter_t lpf;    //!< 反馈电流一阶低通（滤开关纹波/采样噪声）
    } CurrentPID_t;

    /**
     * 初始化线圈电流 PID
     * @param c     控制器实例
     * @param pwm   PWM 句柄（PWM_Bridge_AB_Init / PWM_Bridge_BC_Init 初始化后的）
     * @param cs    电流采样句柄（CurrentSense_Init 后的）
     * @param i_fb  反馈通道：&cs->i_a / &cs->i_b / &cs->i_c（接线决定取哪一路）
     * @param P,I,D 增益
     * @param limit 输出电压限幅（V），PWM_SetBridgeVoltage 内部还有 ±PWM_VOLTAGE_LIMIT 硬限幅
     */
    void CurrentPID_init(CurrentPID_t *c, PWM_t *pwm, CurrentSense_t *cs,
                         const float *i_fb, float P, float I, float D, float limit);

    /**
     * 电流极性适配：接线导致电压增大电流反而减小时，设为 -1（默认 +1）
     */
    void CurrentPID_setSign(CurrentPID_t *c, int sign);

    /**
     * 设置线圈电流（闭环一步）：等新的电流采样（cs->isReady），
     * 低通滤波后 PID 更新，输出带符号电压写 PWM。
     * 在 while(1) 中反复调用；没有新采样时保持上次输出不变。
     * @param ref_I 参考线圈电流（A）
     * @return 本次命令的电压（V）；无新采样时返回上次的值
     */
    float CurrentPID_setCurrent(CurrentPID_t *c, float ref_I);

#ifdef __cplusplus
}
#endif

#endif // CURRENT_PID_H_
