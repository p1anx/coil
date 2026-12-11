//
// Created by xwj on 1/14/26.
//

#include "pwm.h"
#include "foc.h"

#include "tim.h"

#include <stdio.h>
extern TIM_HandleTypeDef htim1;
int PWM_Example(void) {
    PWM_t pwm;
    pwm.htim = &htim1;
    pwm.resolution = 4096;
    pwm.frequency = 500*2;
    pwm.pwm_type = _6PWM;
    // PWM3_Init(&pwm);
    PWM_Init(&pwm);
    int arr = pwm.htim->Instance->ARR;
    __HAL_TIM_SET_COMPARE(pwm.htim, TIM_CHANNEL_1, (1-0.3) * arr -1);
    __HAL_TIM_SET_COMPARE(pwm.htim, TIM_CHANNEL_2, (1-0.4) * arr -1);
    __HAL_TIM_SET_COMPARE(pwm.htim, TIM_CHANNEL_3, (1-0.5) * arr -1);
    return 0;

}

int PWM_Single_StartInit(PWM_t* pwm) {
    printf("[INFO] PWM TYPE is 6PWM\n");
    if (HAL_TIM_PWM_Start(pwm->htim, TIM_CHANNEL_1) != HAL_OK)
    {
        printf("[ERROR] PWM6_Init: TIM_CHANNEL_1 failed\n");
        return -1;
    }
    HAL_TIMEx_PWMN_Start(pwm->htim, TIM_CHANNEL_1);
    return 0;
}
int PWM_Single_Init(PWM_t* pwm) {

    if (!pwm->htim) {
        printf("[ERROR] PWM_Init: htim is NULL\n");
        return -1;
    }
    int pwm_tim_clk_2;
    int autoreload;
    int resolution = pwm->resolution;
    const int frequency = pwm->frequency;
    int default_resolution;
    int psc = 0;
    int arr = 0;

    PWM_Single_StartInit(pwm);


    int pwm_tim_clk;
    if (pwm->htim->Instance == TIM1 || pwm->htim->Instance == TIM8) {
        pwm_tim_clk = HAL_RCC_GetPCLK2Freq()*2;
    }
    else {
        pwm_tim_clk = HAL_RCC_GetPCLK2Freq();
    }

#if defined(STM32F407xx) || defined(STM32F405xx)
    autoreload = (int)(pwm_tim_clk / frequency);
#elif defined(STM32H743xx) || defined(STM32H750xx)
    autoreload = (int)(SystemCoreClock / 2 / frequency);
#endif

    pwm->autoreload = autoreload;
    if (pwm->htim->Init.CounterMode == TIM_COUNTERMODE_CENTERALIGNED1) {
        autoreload = autoreload / 2;
        pwm_tim_clk_2 = pwm_tim_clk / 2;
    }
    else {
        pwm_tim_clk_2 = pwm_tim_clk;
    }
    if (autoreload >= 65536) {
        __HAL_TIM_SET_PRESCALER(pwm->htim,  pwm_tim_clk_2 / (frequency * resolution) - 1);
        __HAL_TIM_SET_AUTORELOAD(pwm->htim,  resolution - 1);
        default_resolution = resolution;
    }
    else {
        __HAL_TIM_SET_AUTORELOAD(pwm->htim, autoreload - 1);
        default_resolution = autoreload;
    }
    __HAL_TIM_SET_COMPARE(pwm->htim, TIM_CHANNEL_1, default_resolution);

    HAL_TIM_PWM_Start(pwm->htim, TIM_CHANNEL_4);
    // 电流采样触发点 = 计数器峰顶(CNT=ARR)：低侧 shunt 只在下管导通时有电流，
    // 峰顶两相低侧同时导通，续流窗中心 = 平均电流；谷底(CCR=1)是上管续流，shunt 读数为 0
    __HAL_TIM_SET_COMPARE(pwm->htim, TIM_CHANNEL_4, pwm->htim->Instance->ARR - 1);

    if (pwm->htim->Instance == TIM1) {
        psc = TIM1->PSC;
        arr = TIM1->ARR;
    }
    else {
        printf("[INFO] check the tim\n");
    }
    printf("[INFO] PWM Freq = %d Hz, PSC = %d, ARR = %d(%d)\n", frequency, psc, arr, autoreload);
    printf("[INFO] PWM CLK = %d MHz\n", pwm_tim_clk / 1000000);
    return 0;
}

int PWM_Single_Example(PWM_t* pwm) {
    //PWM_t pwm;
    pwm->htim = &htim1;
    pwm->resolution = 4096;
    pwm->frequency = 500*20;
    pwm->pwm_type = _6PWM;
    // PWM3_Init(&pwm);
    PWM_Single_Init(pwm);
    int arr = pwm->htim->Instance->ARR;
    //__HAL_TIM_SET_COMPARE(pwm->htim, TIM_CHANNEL_1, arr -1);
    __HAL_TIM_SET_COMPARE(pwm->htim, TIM_CHANNEL_1, 0);
    //__HAL_TIM_SET_COMPARE(pwm.htim, TIM_CHANNEL_2, (1-0.4) * arr -1);
    //__HAL_TIM_SET_COMPARE(pwm.htim, TIM_CHANNEL_3, (1-0.5) * arr -1);
    return 0;

}

int PWM_SetVoltage(PWM_t* pwm, float voltage) {
    float source_voltage = PWM_SOURCE_VOLTAGE;
    // 硬限幅，防止误设幅度导致满压
    voltage = _constrain(voltage, 0.0f, PWM_VOLTAGE_LIMIT);
    // calculate duty cycle
    // limited in [0,1]
    float v_ratio = _constrain(voltage / source_voltage, 0.0, 1.0);
    int arr = pwm->htim->Instance->ARR;
    // 注意：不能写成 v_ratio * arr - 1，v_ratio = 0 时会下溢成 0xFFFFFFFF，
    // CCR > ARR 在 PWM1 模式下输出恒高，等效 100% 占空比（满压）。
    int compare = (int)(v_ratio * (float)(arr + 1));
    if (compare > arr) {
        compare = arr;
    }
    if (compare < 0) {
        compare = 0;
    }
    __HAL_TIM_SET_COMPARE(pwm->htim, TIM_CHANNEL_1, (uint32_t)compare);
    return 0;
}

/**
 * @brief 启动 A/B 两相半桥（CH1/CH1N + CH2/CH2N），用于 A-B 全桥驱动线圈
 *
 * 与 PWM_Single_Example 相同的定时器设置，但额外启动 B 相；
 * 两相都先给 50% 占空比，保证上电瞬间线圈两端压差为 0。
 */
int PWM_Bridge_AB_Init(PWM_t* pwm) {
    pwm->htim = &htim1;
    pwm->resolution = 4096;
    pwm->frequency = 500 * 20;   // 10 kHz
    pwm->pwm_type = _6PWM;
    pwm->pair = PWM_PAIR_AB;
    PWM_Single_Init(pwm);

    // PWM_Single_Init 只启动了 A 相，这里补启动 B 相
    HAL_TIM_PWM_Start(pwm->htim, TIM_CHANNEL_2);
    HAL_TIMEx_PWMN_Start(pwm->htim, TIM_CHANNEL_2);

    // 两相先各给 50%：线圈两端压差为 0
    int arr = pwm->htim->Instance->ARR;
    __HAL_TIM_SET_COMPARE(pwm->htim, TIM_CHANNEL_1, (uint32_t)(arr / 2));
    __HAL_TIM_SET_COMPARE(pwm->htim, TIM_CHANNEL_2, (uint32_t)(arr / 2));
    return 0;
}

/**
 * @brief B/C 两相全桥初始化（换接线用）
 *
 * 线圈接在 B-C 相之间：启动 CH2/CH2N + CH3/CH3N，初始各 50%（V_BC = 0）。
 * A 相沿用 PWM_Single_Init 的已知态（CCR = ARR）。
 * pair = PWM_PAIR_BC，PWM_SetBridgeVoltage 内部据此把电压写到 CH2/CH3。
 */
int PWM_Bridge_BC_Init(PWM_t* pwm) {
    pwm->htim = &htim1;
    pwm->resolution = 4096;
    pwm->frequency = 500 * 20;   // 10 kHz
    pwm->pwm_type = _6PWM;
    pwm->pair = PWM_PAIR_BC;
    PWM_Single_Init(pwm);

    HAL_TIM_PWM_Start(pwm->htim, TIM_CHANNEL_2);
    HAL_TIMEx_PWMN_Start(pwm->htim, TIM_CHANNEL_2);
    HAL_TIM_PWM_Start(pwm->htim, TIM_CHANNEL_3);
    HAL_TIMEx_PWMN_Start(pwm->htim, TIM_CHANNEL_3);

    int arr = pwm->htim->Instance->ARR;
    __HAL_TIM_SET_COMPARE(pwm->htim, TIM_CHANNEL_2, (uint32_t)(arr / 2));
    __HAL_TIM_SET_COMPARE(pwm->htim, TIM_CHANNEL_3, (uint32_t)(arr / 2));
    return 0;
}

/**
 * @brief 输出跨 A-B 的带符号电压（开环）
 *
 * 以 50% 为中心做差动：
 *   dutyA = 0.5 + V / (2·Vbus)
 *   dutyB = 0.5 - V / (2·Vbus)
 * 正电压 → A 相占空比 > B 相 → A 高 B 低 → 正方向电流；
 * 负电压 → B 相占空比 > A 相 → 反向电流。
 *
 * 电压限幅在 [-PWM_VOLTAGE_LIMIT, +PWM_VOLTAGE_LIMIT]，
 * 占空比范围约 [0.4, 0.6]，远离 0/1，避免过零死区和饱和。
 *
 * 注意：这里沿用 PWM_SetVoltage 的方向约定（CCR 越大，上管导通越久，
 * 相电压越高），不要套用 FOCDriver_setPwm 的 (1-dc)*ARR 反向约定。
 */
int PWM_SetBridgeVoltage(PWM_t* pwm, float voltage) {
    float source_voltage = PWM_SOURCE_VOLTAGE;

    voltage = _constrain(voltage, -PWM_VOLTAGE_LIMIT, PWM_VOLTAGE_LIMIT);

    // 半幅占空比偏移，范围 [-0.1, 0.1]
    float k = voltage / (2.0f * source_voltage);
    float duty_pos = _constrain(0.5f + k, 0.0f, 1.0f); // 正压侧：AB=A, BC=B
    float duty_neg = _constrain(0.5f - k, 0.0f, 1.0f); // 负压侧：AB=B, BC=C

    int arr = pwm->htim->Instance->ARR;
    int ccr_pos = (int)(duty_pos * (float)(arr + 1));
    int ccr_neg = (int)(duty_neg * (float)(arr + 1));
    if (ccr_pos > arr) ccr_pos = arr;
    if (ccr_pos < 0)   ccr_pos = 0;
    if (ccr_neg > arr) ccr_neg = arr;
    if (ccr_neg < 0)   ccr_neg = 0;

    if (pwm->pair == PWM_PAIR_BC) {
        __HAL_TIM_SET_COMPARE(pwm->htim, TIM_CHANNEL_2, (uint32_t)ccr_pos);
        __HAL_TIM_SET_COMPARE(pwm->htim, TIM_CHANNEL_3, (uint32_t)ccr_neg);
    }
    else {
        __HAL_TIM_SET_COMPARE(pwm->htim, TIM_CHANNEL_1, (uint32_t)ccr_pos);
        __HAL_TIM_SET_COMPARE(pwm->htim, TIM_CHANNEL_2, (uint32_t)ccr_neg);
    }
    return 0;
}
int PWM6_StartInit(PWM_t* pwm) {
    printf("[INFO] PWM TYPE is 6PWM\n");
    if (HAL_TIM_PWM_Start(pwm->htim, TIM_CHANNEL_1) != HAL_OK)
    {
        printf("[ERROR] PWM6_Init: TIM_CHANNEL_1 failed\n");
        return -1;
    }
    if (HAL_TIM_PWM_Start(pwm->htim, TIM_CHANNEL_2) != HAL_OK)
    {
        printf("[ERROR] PWM6_Init: TIM_CHANNEL_2 failed\n");
        return -1;
    }
    if (HAL_TIM_PWM_Start(pwm->htim, TIM_CHANNEL_3) != HAL_OK)
    {
        printf("[ERROR] PWM6_Init: TIM_CHANNEL_3 failed\n");
        return -1;
    }
    HAL_TIMEx_PWMN_Start(pwm->htim, TIM_CHANNEL_1);
    HAL_TIMEx_PWMN_Start(pwm->htim, TIM_CHANNEL_2);
    HAL_TIMEx_PWMN_Start(pwm->htim, TIM_CHANNEL_3);
    return 0;
}

int PWM3_StartInit(PWM_t* pwm) {
    printf("[INFO] PWM TYPE is 3PWM\n");
    if (HAL_TIM_PWM_Start(pwm->htim, TIM_CHANNEL_1) != HAL_OK)
    {
        printf("[ERROR] PWM3_Init: TIM_CHANNEL_1 failed\n");
        return -1;
    }
    if (HAL_TIM_PWM_Start(pwm->htim, TIM_CHANNEL_2) != HAL_OK)
    {
        printf("[ERROR] PWM3_Init: TIM_CHANNEL_2 failed\n");
        return -1;
    }
    if (HAL_TIM_PWM_Start(pwm->htim, TIM_CHANNEL_3) != HAL_OK)
    {
        printf("[ERROR] PWM3_Init: TIM_CHANNEL_3 failed\n");
        return -1;
    }
    return 0;
}

int PWM_Init(PWM_t* pwm) {

    if (!pwm->htim) {
        printf("[ERROR] PWM_Init: htim is NULL\n");
        return -1;
    }
    int pwm_tim_clk_2;
    int autoreload;
    int resolution = pwm->resolution;
    const int frequency = pwm->frequency;
    int default_resolution;
    int psc = 0;
    int arr = 0;
    if (pwm->pwm_type == _3PWM) {
        PWM3_StartInit(pwm);
    }
    else if (pwm->pwm_type == _6PWM) {
        PWM6_StartInit(pwm);
    }
    else {
        printf("[ERROR] Check the PWM Type\n");
    }

    int pwm_tim_clk;
    if (pwm->htim->Instance == TIM1 || pwm->htim->Instance == TIM8) {
        pwm_tim_clk = HAL_RCC_GetPCLK2Freq()*2;
    }
    else {
        pwm_tim_clk = HAL_RCC_GetPCLK2Freq();
    }

#if defined(STM32F407xx) || defined(STM32F405xx)
    autoreload = (int)(pwm_tim_clk / frequency);
#elif defined(STM32H743xx) || defined(STM32H750xx)
    autoreload = (int)(SystemCoreClock / 2 / frequency);
#endif

    pwm->autoreload = autoreload;
    if (pwm->htim->Init.CounterMode == TIM_COUNTERMODE_CENTERALIGNED1) {
        autoreload = autoreload / 2;
        pwm_tim_clk_2 = pwm_tim_clk / 2;
    }
    else {
        pwm_tim_clk_2 = pwm_tim_clk;
    }
    if (autoreload >= 65536) {
        __HAL_TIM_SET_PRESCALER(pwm->htim,  pwm_tim_clk_2 / (frequency * resolution) - 1);
        __HAL_TIM_SET_AUTORELOAD(pwm->htim,  resolution - 1);
        default_resolution = resolution;
    }
    else {
        __HAL_TIM_SET_AUTORELOAD(pwm->htim, autoreload - 1);
        default_resolution = autoreload;
    }
    __HAL_TIM_SET_COMPARE(pwm->htim, TIM_CHANNEL_1, default_resolution);
    __HAL_TIM_SET_COMPARE(pwm->htim, TIM_CHANNEL_2, default_resolution);
    __HAL_TIM_SET_COMPARE(pwm->htim, TIM_CHANNEL_3, default_resolution);
// #if CONFIG_CURRENT_SAMPLE_MODE
//     __HAL_TIM_SET_COMPARE(&pwm_tim, TIM_CHANNEL_1, default_resolution-1 - 0);
//     __HAL_TIM_SET_COMPARE(&pwm_tim, TIM_CHANNEL_2, default_resolution-1 - 0);
//     __HAL_TIM_SET_COMPARE(&pwm_tim, TIM_CHANNEL_3, default_resolution-1 - 0);
// #else
//     __HAL_TIM_SET_COMPARE(&pwm_tim, TIM_CHANNEL_1, 0);
//     __HAL_TIM_SET_COMPARE(&pwm_tim, TIM_CHANNEL_2, 0);
//     __HAL_TIM_SET_COMPARE(&pwm_tim, TIM_CHANNEL_3, 0);
// #endif

    HAL_TIM_PWM_Start(pwm->htim, TIM_CHANNEL_4);
    // 同上：触发点移到峰顶，低侧 shunt 才有电流
    __HAL_TIM_SET_COMPARE(pwm->htim, TIM_CHANNEL_4, pwm->htim->Instance->ARR - 1);

    if (pwm->htim->Instance == TIM1) {
        psc = TIM1->PSC;
        arr = TIM1->ARR;
    }
    else {
        printf("[INFO] check the tim\n");
    }
    printf("[INFO] PWM Freq = %d Hz, PSC = %d, ARR = %d(%d)\n", frequency, psc, arr, autoreload);
    printf("[INFO] PWM CLK = %d MHz\n", pwm_tim_clk / 1000000);
    return 0;
}

