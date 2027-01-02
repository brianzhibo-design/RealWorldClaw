#include "../../../device/firmware-common/kit.h"
#include "field.h"
#include "uplink.h"
#include "esp_http_server.h"
#include "display_ip.h"
#include "driver/gpio.h"
#include <stdatomic.h>

static atomic_int mood;
static bool paired,field_ready,net_ready;
static portMUX_TYPE mood_lock=portMUX_INITIALIZER_UNLOCKED;
static uint32_t last_change;
static bool manual;

static esp_err_t avatar(httpd_req_t *req) {
    // Nova and Prism may poll simultaneously. Both read only this compact status, never field commands or configuration.
    struct sockaddr_storage local={0},peer={0};
    socklen_t nl=sizeof(local),np=sizeof(peer);
    int fd=httpd_req_to_sockfd(req);
    if(getsockname(fd,(struct sockaddr*)&local,&nl) || getpeername(fd,(struct sockaddr*)&peer,&np)
        || !display_peer(kit_ipv4(&local,nl),kit_ipv4(&peer,np)))
        return httpd_resp_send_err(req,HTTPD_403_FORBIDDEN,"local display only");
    char body[96];snprintf(body,sizeof(body),"{\"v\":1,\"state\":\"%s\",\"uptime\":%lu}",faces[atomic_load(&mood)],(unsigned long)now_ms());
    httpd_resp_set_type(req,"application/json");
    httpd_resp_set_hdr(req,"Cache-Control","no-store");
    return httpd_resp_sendstr(req,body);
}
static bool start_beacon(void) {
    wifi_config_t cfg={0};
    if(!paired_wifi(&cfg,true))return false;
    if(!esp_netif_create_default_wifi_ap() || wifi_base()!=ESP_OK)return false;
    cfg.ap.max_connection=2;cfg.ap.channel=6;cfg.ap.authmode=WIFI_AUTH_WPA2_PSK;
    cfg.ap.pairwise_cipher=WIFI_CIPHER_TYPE_CCMP;
    if(esp_wifi_set_mode(WIFI_MODE_AP)!=ESP_OK || esp_wifi_set_config(WIFI_IF_AP,&cfg)!=ESP_OK || esp_wifi_start()!=ESP_OK)return false;
    httpd_config_t h=HTTPD_DEFAULT_CONFIG();h.max_open_sockets=3;h.lru_purge_enable=true;h.recv_wait_timeout=3;h.send_wait_timeout=3;
    httpd_handle_t server=NULL;httpd_uri_t u={.uri="/v1/avatar",.method=HTTP_GET,.handler=avatar};
    return httpd_start(&server,&h)==ESP_OK && httpd_register_uri_handler(server,&u)==ESP_OK;
}
static void select_mood(int i) {
    portENTER_CRITICAL(&mood_lock);
    manual=i>=0;last_change=now_ms();
    if(manual)atomic_store(&mood,i);
    else atomic_store(&mood,field_ready?0:5);
    portEXIT_CRITICAL(&mood_lock);
}
static void line(const char *s) {
    static char reply[2048],fy[2048],net[1100];
    reply[0]=0;
    if(!strcmp(s,"help"))puts("status | face idle/listen/think/speak/ok/fault/sleep/auto | field help | net | lte status | usb off/on");
    else if(!strcmp(s,"status")){
        if(field_ready)field_json(fy,sizeof(fy));else strcpy(fy,"null");
        if(net_ready)uplink_json(net,sizeof(net));else strcpy(net,"null");
        printf("{\"board\":\"node1\",\"fw\":\"" KIT_VER "\",\"display_ap\":%d,\"face\":\"%s\",\"field\":%s,\"net\":%s}\n",paired,faces[atomic_load(&mood)],fy,net);
    } else if(!strncmp(s,"face ",5)){
        int id=face_id(s+5);
        if(id<0 && strcmp(s+5,"auto")) {puts("{\"error\":\"face name\"}");return;}
        select_mood(id);puts("{\"ok\":true}");
    }else if((field_ready && field_cmd(s,reply,sizeof(reply)))||(net_ready && uplink_cmd(s,reply,sizeof(reply))))puts(reply);
    else puts("{\"error\":\"unknown or device unavailable\"}");
}
static void service(void *p) {
    unsigned debounce=0; bool down=false;
    for(;;) {
        if(field_ready)field_poll();
        if(net_ready)uplink_poll();
        if(gpio_get_level(2)==0) {
            if(debounce<4)debounce++;
            else if(!down){select_mood((atomic_load(&mood)+1)%7);down=true;}
        } else {debounce=0;down=false;}
        portENTER_CRITICAL(&mood_lock);
        if(manual && override_expired(now_ms(),last_change)) {
            manual=false;
            atomic_store(&mood,field_ready?0:5);
        }
        portEXIT_CRITICAL(&mood_lock);
        vTaskDelay(pdMS_TO_TICKS(20));
    }
}
void app_main(void) {
    // De-energize both field outputs before any networking or media work.
    for(int p=4;p<=5;p++){gpio_set_level(p,0);gpio_set_direction(p,GPIO_MODE_OUTPUT);}
    gpio_set_direction(2,GPIO_MODE_INPUT);gpio_set_pull_mode(2,GPIO_PULLUP_ONLY);
    bool console=serial_init();
    esp_err_t start=nvs_flash_init();
    ESP_ERROR_CHECK(esp_netif_init());ESP_ERROR_CHECK(esp_event_loop_create_default());
    field_ready=(field_init()==ESP_OK);
    if(field_ready)net_ready=(uplink_init()==ESP_OK);
    paired=start==ESP_OK && start_beacon();
    select_mood(-1);
    if(xTaskCreate(service,"board_poll",6144,NULL,6,NULL)!=pdPASS){puts("poll unavailable");return;}
    line("status");
    for(;;){if(console)serial_tick(line);vTaskDelay(pdMS_TO_TICKS(10));}
}
