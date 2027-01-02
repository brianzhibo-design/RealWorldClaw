#pragma once
#include <stdio.h>
#include "session.h"
#include <string.h>
#include <stdbool.h>
#include "driver/uart.h"
#include "esp_netif.h"
#include "esp_event.h"
#include "esp_wifi.h"
#include "nvs.h"
#include "nvs_flash.h"
#include "esp_timer.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"

#define KIT_VER "1.2-evt3"
static const char *const faces[]={"idle","listen","think","speak","ok","fault","sleep"};
static inline int face_id(const char *s) {
    for (size_t i=0;i<sizeof(faces)/sizeof(faces[0]);++i) if(!strcmp(faces[i],s))return (int)i;
    return -1;
}
static inline uint32_t now_ms(void) { return (uint32_t)(esp_timer_get_time()/1000); }
static inline bool paired_wifi(wifi_config_t *cfg,bool ap) {
    if (nvs_flash_init_partition("pair")!=ESP_OK) return false;
    nvs_handle_t h;
    if(nvs_open_from_partition("pair","rwc",NVS_READONLY,&h)!=ESP_OK)return false;
    size_t a=32,b=64;
    char *sid=(char*)(ap?cfg->ap.ssid:cfg->sta.ssid);
    char *pw=(char*)(ap?cfg->ap.password:cfg->sta.password);
    bool ok=nvs_get_str(h,"ssid",sid,&a)==ESP_OK && nvs_get_str(h,"key",pw,&b)==ESP_OK
              && b>=21 && a>=9 && !strncmp(sid,"RWC-",4);
    nvs_close(h);return ok;
}
static inline esp_err_t wifi_base(void) {
    wifi_init_config_t w=WIFI_INIT_CONFIG_DEFAULT();
    esp_err_t e=esp_wifi_init(&w);
    return e==ESP_OK?esp_wifi_set_storage(WIFI_STORAGE_RAM):e;
}
static inline bool serial_init(void) {
    const uart_config_t conf={.baud_rate=115200,.data_bits=UART_DATA_8_BITS,.stop_bits=UART_STOP_BITS_1,.parity=UART_PARITY_DISABLE,.flow_ctrl=UART_HW_FLOWCTRL_DISABLE,.source_clk=UART_SCLK_DEFAULT};
    return uart_param_config(UART_NUM_0,&conf)==ESP_OK && uart_driver_install(UART_NUM_0,2048,0,0,NULL,0)==ESP_OK;
}
static inline void serial_tick(void(*process)(const char*)) {
    static char line[192];static size_t n;static bool drop;
    uint8_t bytes[96];int count=uart_read_bytes(UART_NUM_0,bytes,sizeof(bytes),0);
    for(int i=0;i<count;++i) {
        uint8_t b=bytes[i];
        if(b=='\r'||b=='\n'){
            if(drop)puts("{\"error\":\"invalid line\"}");
            else if(n){line[n]=0;process(line);}
            n=0;drop=false;
        }else if(b==127||b==8){if(n>0)--n;}
        else if(b<32||b>126||n>=sizeof(line)-1)drop=true;
        else if(!drop)line[n++]=(char)b;
    }
}
