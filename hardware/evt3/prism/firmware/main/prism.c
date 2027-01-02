#include "esp_heap_caps.h"
#include "../../../device/firmware-common/display_link.h"
#include "../../../device/firmware-common/display_console.h"
#include "../../../device/firmware-common/art_console.h"
#include "driver/gpio.h"
#include "panel.h"
#include <stdlib.h>
#include <errno.h>

enum { FACE=1,DIM=2,VIEW=21,LED=8 };
typedef struct { uint8_t version,lcd,view,brightness,swap;int8_t x,y; } settings_t;
static settings_t cfg={1,0,4,2,0,0,0};
static portMUX_TYPE lock=portMUX_INITIALIZER_UNLOCKED;
static bool paired,nvs_ok,active_lcd;
static atomic_bool pattern,spi_ok;
static atomic_int face;
static uint32_t change_time;
static int manual=-1;
static uint8_t *canvas;
static const int keys[]={FACE,DIM,VIEW};
static settings_t settings(void) {
    portENTER_CRITICAL(&lock);
    settings_t s=cfg;
    portEXIT_CRITICAL(&lock);
    return s;
}
static bool valid(settings_t s) {
    return s.version==1&&s.view<8&&s.brightness<4&&s.lcd<2&&s.swap<2&&
        s.x>=-4&&s.x<=4&&s.y>=-4&&s.y<=4;
}
static void restore(void){
    size_t n=sizeof(cfg);
    nvs_handle_t h;
    if(nvs_ok&&nvs_open("optics",NVS_READONLY,&h)==ESP_OK) {
        settings_t s;
        if(nvs_get_blob(h,"display",&s,&n)==ESP_OK&&n==sizeof(s)&&valid(s))cfg=s;
        nvs_close(h);
    }
}
static bool save(settings_t s){
    if(!valid(s))return false;
    portENTER_CRITICAL(&lock);
    cfg=s;
    portEXIT_CRITICAL(&lock);
    nvs_handle_t h;
    if(!nvs_ok||nvs_open("optics",NVS_READWRITE,&h)!=ESP_OK)return false;
    bool ok=nvs_set_blob(h,"display",&s,sizeof(s))==ESP_OK&&nvs_commit(h)==ESP_OK;
    nvs_close(h);return ok;
}
static void display(void *unused) {
    for(;;){
        uint32_t t=now_ms();settings_t s=settings();
        int f=face;
        bool test=pattern,connected=live();
        unsigned brightness=f==6&&!test?0:s.brightness;
        studio_draw(canvas,t,f,0,connected,test);
        viewport_t v=viewport(active_lcd,s.view,test,t,s.x,s.y,s.swap);
        spi_ok=panel_draw(&v,test,brightness);
        waitms(!spi_ok?300:f==6?150:10);
    }
}
static void choose(int id){manual=id;change_time=now_ms();}
static bool shift(const char *word,int *out){
    if(!*word)return false;
    char *tail=NULL;errno=0;
    long n=strtol(word,&tail,10);
    if(errno||*tail||tail==word||n< -4||n>4)return false;
    *out=(int)n;return true;
}
static void command(const char *line){
    if(art_command(line))return;
    settings_t s=settings();int n;bool write=false;
    if(!strcmp(line,"status")){
        char msg[380];
        snprintf(msg,sizeof(msg),"{\"board\":\"prism\",\"fw\":\"" KIT_VER "-studio\",\"wifi\":%d,\"link\":%d,\"spi_tx\":%d,\"test\":%d,\"face\":\"%s\",\"panel\":\"%s\",\"pending_restart\":%d,\"view\":%d,\"bright\":%d,\"swap\":%d,\"x\":%d,\"y\":%d}",
            paired,live(),spi_ok,pattern,faces[atomic_load(&face)],active_lcd?"lcd":"oled",s.lcd!=active_lcd,s.view,s.brightness,s.swap,s.x,s.y);
        emit(msg);return;
    }else if(!strcmp(line,"help")){
        emit("status | art info/reset/luma | panel oled/lcd (restart) | view 0..7 | bright 0..3 | swap 0/1 | x -4..4 | y -4..4 | test on/off | face idle/listen/think/speak/ok/fault/sleep/auto");return;
    }else if(!strcmp(line,"test on"))pattern=true;
    else if(!strcmp(line,"test off"))pattern=false;
    else if(!strncmp(line,"face ",5)&&(face_id(line+5)>=0||!strcmp(line+5,"auto")))choose(face_id(line+5));
    else if(!strcmp(line,"panel oled")||!strcmp(line,"panel lcd")){s.lcd=!strcmp(line+6,"lcd");write=true;}
    else if(!strncmp(line,"view ",5)&&line[5]>='0'&&line[5]<='7'&&!line[6]){s.view=line[5]-'0';write=true;}
    else if(!strncmp(line,"bright ",7)&&line[7]>='0'&&line[7]<='3'&&!line[8]){s.brightness=line[7]-'0';write=true;}
    else if(!strcmp(line,"swap 0")||!strcmp(line,"swap 1")){s.swap=line[5]-'0';write=true;}
    else if(!strncmp(line,"x ",2)&&shift(line+2,&n)){s.x=n;write=true;}
    else if(!strncmp(line,"y ",2)&&shift(line+2,&n)){s.y=n;write=true;}
    else {emit("{\"error\":\"bad command or argument\"}");return;}
    if(write&&!save(s)){emit("{\"saved\":false}");return;}
    emit(s.lcd==active_lcd?"{\"ok\":true}":"{\"ok\":true,\"restart\":true}");
}
static void key_release(int key,bool held){
    settings_t s=settings();
    if(key==FACE){choose(held?-1:(face+1)%7);return;}
    if(key==DIM){
        if(held){pattern=!pattern;return;}
        s.brightness=(s.brightness+1)%4;
    }else if(key==VIEW)s.view=held?s.view^4:(s.view&4)|((s.view+1)&3);
    save(s);
}
static void buttons(void){
    static uint8_t debounce[3];
    static bool down[3];
    static uint32_t start[3];
    for(int i=0;i<3;i++){
        bool on=!gpio_get_level(keys[i]);
        if(on==down[i])debounce[i]=0;
        else if(++debounce[i]>=4){
            down[i]=on;debounce[i]=0;
            if(on)start[i]=now_ms();
            else key_release(keys[i],(uint32_t)(now_ms()-start[i])>=750);
        }
    }
}
void app_main(void){
    gpio_set_level(LED,1);gpio_set_direction(LED,GPIO_MODE_OUTPUT);
    for(int i=0;i<3;i++){
        gpio_set_direction(keys[i],GPIO_MODE_INPUT);
        gpio_set_pull_mode(keys[i],GPIO_PULLUP_ONLY);
    }
    bool uart=serial_init();
    usb_serial_jtag_driver_config_t io=USB_SERIAL_JTAG_DRIVER_CONFIG_DEFAULT();
    usb=usb_serial_jtag_driver_install(&io)==ESP_OK;
    nvs_ok=nvs_flash_init()==ESP_OK;restore();start_art(nvs_ok);
    waitms(60);
    bool lcd=!gpio_get_level(FACE),oled=!gpio_get_level(VIEW);
    if(lcd!=oled&&cfg.lcd!=lcd){settings_t s=cfg;s.lcd=lcd;save(s);}
    active_lcd=cfg.lcd;
    canvas=heap_caps_malloc(ORBIT_BYTES,MALLOC_CAP_SPIRAM|MALLOC_CAP_8BIT);
    if(canvas&&panel_init(active_lcd))xTaskCreate(display,"prism",7168,NULL,3,NULL);
    // Avoid enabling the radio during the initial OLED/LCD transfer.
    for(int i=0;i<30 && !spi_ok;i++)waitms(10);
    waitms(150);
    paired=setup_link();
    bool suppress=lcd||oled;
    command("status");
    for(;;){
        if(uart)serial_tick(command);
        if(usb)usb_tick();
        if(!suppress)buttons();
        else if(gpio_get_level(FACE)&&gpio_get_level(VIEW))suppress=false;
        if(manual>=0&&override_expired(now_ms(),change_time))manual=-1;
        face=display_target(manual,live(),atomic_load(&remote));
        // No status LED inside the light path during normal display.
        gpio_set_level(LED,spi_ok||now_ms()%1500>70);
        vTaskDelay(1);
    }
}
