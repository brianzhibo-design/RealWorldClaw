// 核心板固件入口：一个任务（钉在 CPU1）跑核心逻辑，1 ms 轮询上位机，10 ms 一拍控制。USB 协议栈在 CPU0。
#include "core.hpp"
#include "esp_task_wdt.h"
#include "esp_timer.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "hal_esp32.hpp"

namespace {
HalEsp32 g_hal;

void core_task(void*) {
  static rwc::Core core(g_hal);
  esp_task_wdt_add(nullptr);                     // 看门狗 2 s（sdkconfig.defaults）；核心每拍喂一次
  int64_t next = esp_timer_get_time();
  for (;;) {
    core.poll();
    int64_t now = esp_timer_get_time();
    if (now >= next) {
      core.tick();
      next += 10000;
      if (now - next > 50000) next = now + 10000;   // 落后太多（读识别芯片时）就不追拍了
    }
    vTaskDelay(1);
  }
}
}  // namespace

extern "C" void app_main(void) {
  g_hal.begin();
  xTaskCreatePinnedToCore(core_task, "rwc_core", 12288, nullptr, 10, nullptr, 1);
}
