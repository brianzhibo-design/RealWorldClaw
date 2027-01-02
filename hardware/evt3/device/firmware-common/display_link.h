#pragma once
// A display only fetches the avatar, never field I/O. One reader task per terminal.
#include "kit.h"
#include "esp_http_client.h"
#include "cJSON.h"
#include <stdatomic.h>
static atomic_bool has_ip,seen;
static atomic_uint last_seen,link_epoch;
static atomic_int remote;
static void waitms(int n){vTaskDelay(pdMS_TO_TICKS(n)+1);}
static bool live(void) {
    uint32_t stamp=last_seen;
    return link_fresh(has_ip,seen,now_ms(),stamp);
}
static void network_event(void *arg,esp_event_base_t base,int32_t code,void *info) {
    if(base==IP_EVENT && code==IP_EVENT_STA_GOT_IP)has_ip=true;
    if((base==WIFI_EVENT && code==WIFI_EVENT_STA_DISCONNECTED) ||
       (base==IP_EVENT && code==IP_EVENT_STA_LOST_IP)){
        has_ip=false;seen=false;link_epoch++;
    }
}
static int fetch(void) {
    char body[128];
    esp_http_client_config_t config={.url="http://192.168.4.1/v1/avatar",.timeout_ms=850,.disable_auto_redirect=true};
    esp_http_client_handle_t client=esp_http_client_init(&config);
    if(!client)return -1;
    int id=-1;
    if(esp_http_client_open(client,0)==ESP_OK){
        int64_t n=esp_http_client_fetch_headers(client);
        if(esp_http_client_get_status_code(client)==200&&n>0&&n<sizeof(body)&&esp_http_client_read_response(client,body,(int)n)==n){
            body[n]=0;
            cJSON *j=cJSON_ParseWithOpts(body,NULL,true);
            const cJSON *v=cJSON_GetObjectItemCaseSensitive(j,"v");
            const char *s=cJSON_GetStringValue(cJSON_GetObjectItemCaseSensitive(j,"state"));
            if(cJSON_IsObject(j)&&cJSON_IsNumber(v)&&v->valuedouble==1&&s)id=face_id(s);
            cJSON_Delete(j);
        }
        esp_http_client_close(client);
    }
    esp_http_client_cleanup(client);
    return id;
}
static void network(void *arg) {
    for(;;){
        if(!has_ip){
            esp_wifi_connect();
            for(int i=0;i<35&&!has_ip;i++)waitms(100);
            continue;
        }
        unsigned epoch=link_epoch;
        int id=fetch();
        if(id>=0 && has_ip && epoch==link_epoch) {
            remote=id;last_seen=now_ms();seen=true;
            if(epoch!=link_epoch)seen=false;
        } else if(!live())seen=false;
        waitms(700);
    }
}
static bool setup_link(void){
    wifi_config_t cfg={0};
    if(!paired_wifi(&cfg,false)||esp_netif_init()!=ESP_OK||esp_event_loop_create_default()!=ESP_OK)return false;
    if(!esp_netif_create_default_wifi_sta()||wifi_base()!=ESP_OK)return false;
    cfg.sta.threshold.authmode=WIFI_AUTH_WPA2_PSK;
    if(esp_event_handler_register(WIFI_EVENT,WIFI_EVENT_STA_DISCONNECTED,network_event,NULL)!=ESP_OK||
       esp_event_handler_register(IP_EVENT,IP_EVENT_STA_GOT_IP,network_event,NULL)!=ESP_OK||
       esp_event_handler_register(IP_EVENT,IP_EVENT_STA_LOST_IP,network_event,NULL)!=ESP_OK||
       esp_wifi_set_mode(WIFI_MODE_STA)!=ESP_OK||esp_wifi_set_config(WIFI_IF_STA,&cfg)!=ESP_OK||esp_wifi_start()!=ESP_OK)return false;
    return xTaskCreate(network,"status_fetch",6144,NULL,4,NULL)==pdPASS;
}
