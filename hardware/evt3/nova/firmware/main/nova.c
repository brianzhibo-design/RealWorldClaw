#include "esp_heap_caps.h"
#include "../../../device/firmware-common/kit.h"
#include "periph.h"
#include "orbit.h"
#include "driver/spi_master.h"
#include "driver/usb_serial_jtag.h"
#include "driver/gpio.h"
#include "../../../device/firmware-common/display_link.h"
#include "../../../device/firmware-common/display_console.h"
#include "../../../device/firmware-common/art_console.h"
#include <stdatomic.h>

enum { LED=8, DC=9, CS=10, MOSI=11, SCK=12, RST=13, BL=14, ROWS=8 };
static const int keys[]={1,21,47,48,35,36,37,38,39,40,41,42,2};
static spi_device_handle_t lcd;
static DMA_ATTR uint16_t lines[SIDE*ROWS];
static uint8_t *frame;
static bool paired,storage;
static atomic_bool pattern,lcd_tx;
static atomic_uint key_state;
static atomic_int face,orientation;
static int local=-1;
static bool echoing;
static uint32_t echo_start;
static uint32_t chosen;
static void out(int pin,int level) {
    gpio_set_level(pin,level);gpio_set_direction(pin,GPIO_MODE_OUTPUT);
}

static bool send_lcd(bool dc,const void *p,int n) {
    spi_transaction_t txn={.length=n*8};
    if(n<=4){txn.flags=SPI_TRANS_USE_TXDATA;memcpy(txn.tx_data,p,n);}
    else txn.tx_buffer=p;
    gpio_set_level(DC,dc);
    return spi_device_polling_transmit(lcd,&txn)==ESP_OK;
}
static bool instr(uint8_t cmd,const void *data,int n) {
    return send_lcd(false,&cmd,1)&&(!n||send_lcd(true,data,n));
}
static bool lcd_begin(void){
    out(BL,0);out(RST,0);out(DC,0);
    spi_bus_config_t bus={.mosi_io_num=MOSI,.sclk_io_num=SCK,.miso_io_num=-1,.quadwp_io_num=-1,.quadhd_io_num=-1,.max_transfer_sz=sizeof(lines)};
    spi_device_interface_config_t dev={.mode=0,.clock_speed_hz=10000000,.spics_io_num=CS,.queue_size=1};
    if(spi_bus_initialize(SPI2_HOST,&bus,SPI_DMA_CH_AUTO)!=ESP_OK ||
       spi_bus_add_device(SPI2_HOST,&dev,&lcd)!=ESP_OK)return false;
    waitms(25);gpio_set_level(RST,1);waitms(120);
    if(!instr(0x11,NULL,0))return false;
    waitms(120);
    uint8_t rgb=5,mad=0;
    return instr(0x36,&mad,1)&&instr(0x3a,&rgb,1)&&instr(0x21,NULL,0)&&instr(0x13,NULL,0);
}
static bool draw(void) {
    uint8_t span[]={0,0,0,239};
    if(!instr(0x2a,span,4)||!instr(0x2b,span,4)||!instr(0x2c,NULL,0))return false;
    int orient=orientation;
    for(int y=0;y<SIDE;y+=ROWS){
        orbit_scan(lines,y,ROWS,orient);
        if(!send_lcd(true,lines,sizeof(lines)))return false;
    }
    return true;
}
static void display(void *arg) {
    bool first=true;
    for(;;){
        studio_draw(frame,now_ms(),face,periph_level(),live(),pattern);
        bool ok=draw();
        if(first&&ok&&instr(0x29,NULL,0)){
            waitms(30);gpio_set_level(BL,1);first=false;
        }
        lcd_tx=ok&&!first;  // SPI accepted the bytes. LCD has no readback.
        vTaskDelay(ok?1:pdMS_TO_TICKS(200));
    }
}

static bool set_orientation(int o){
    orientation=o&7;
    nvs_handle_t h;
    if(!storage||nvs_open("optics",NVS_READWRITE,&h)!=ESP_OK)return false;
    bool ok=nvs_set_u8(h,"view",o&7)==ESP_OK && nvs_commit(h)==ESP_OK;
    nvs_close(h);return ok;
}
static void choose(int id){local=id;chosen=now_ms();}
static void command(const char *s) {
    if(art_command(s))return;
    if(!strcmp(s,"knock on")||!strcmp(s,"knock off")){
        periph_enable_tap(!strcmp(s,"knock on"));echoing=false;
        emit("{\"ok\":true}");return;
    }
    char out[1100];
    if(!strcmp(s,"status")){
        char extra[768];periph_json(extra,sizeof(extra));
        snprintf(out,sizeof(out),"{\"board\":\"nova\",\"fw\":\"" KIT_VER "-studio\",\"wifi\":%d,\"link\":%d,\"spi_tx\":%d,\"view\":%d,\"test\":%d,\"keys\":%u,\"face\":\"%s\",\"sensors\":%s}",paired,live(),lcd_tx,orientation,pattern,(unsigned)key_state,faces[atomic_load(&face)],extra);
        emit(out);return;
    }
    if(!strcmp(s,"help")){emit("status | art info/reset/luma | knock on/off | face idle/listen/think/speak/ok/fault/sleep/auto | view 0..7 | test on/off | audio status/record/mute/unmute/stop/test | imu [test]");return;}
    if(!strcmp(s,"test on"))pattern=true;
    else if(!strcmp(s,"test off"))pattern=false;
    else if(!strncmp(s,"view ",5)&&s[5]>='0'&&s[5]<='7'&&!s[6]){
        if(!set_orientation(s[5]-'0')){emit("{\"saved\":false}");return;}
    }else if(!strncmp(s,"face ",5)&&(face_id(s+5)>=0||!strcmp(s+5,"auto")))choose(face_id(s+5));
    else if(periph_cmd(s,out,sizeof(out))){emit(out);return;}
    else {emit("{\"error\":\"unknown\"}");return;}
    emit("{\"ok\":true}");
}
static void press(int k){
    int o=orientation;
    switch(k){
    case 1: case 41:choose((face+1)%7);break;
    case 39:choose((face+6)%7);break;
    case 38:choose(1);break;
    case 40:choose(6);break;
    case 2:pattern=false;choose(-1);break;
    case 42:pattern=!pattern;break;
    case 48:set_orientation((o&4)|((o+1)&3));break;
    case 35:set_orientation(o^4);break;
    case 36:command("audio record");break;
    case 37:command("audio stop");break;
    case 47:command("audio mute");break;
    case 21:command("audio unmute");break;
    }
}
static void scan(void){
    static uint8_t debounce[sizeof(keys)/sizeof(*keys)];
    unsigned mask=key_state;
    for(int i=0;i<sizeof(keys)/sizeof(*keys);i++){
        bool on=!gpio_get_level(keys[i]);unsigned bit=1u<<i;
        if(on==!!(mask&bit))debounce[i]=0;
        else if(++debounce[i]>=4){
            debounce[i]=0;mask^=bit;
            if(on)press(keys[i]);
        }
    }
    key_state=mask;
}
void app_main(void){
    out(4,0);out(LED,1);
    for(int i=0;i<sizeof(keys)/sizeof(*keys);i++){
        gpio_set_direction(keys[i],GPIO_MODE_INPUT);gpio_set_pull_mode(keys[i],GPIO_PULLUP_ONLY);
    }
    bool uart=serial_init();
    usb_serial_jtag_driver_config_t io=USB_SERIAL_JTAG_DRIVER_CONFIG_DEFAULT();
    usb=usb_serial_jtag_driver_install(&io)==ESP_OK;
    storage=nvs_flash_init()==ESP_OK;
    nvs_handle_t h;uint8_t o=4;
    if(storage&&nvs_open("optics",NVS_READONLY,&h)==ESP_OK){nvs_get_u8(h,"view",&o);nvs_close(h);}
    orientation=o&7;
    start_art(storage);
    frame=heap_caps_malloc(ORBIT_BYTES,MALLOC_CAP_SPIRAM|MALLOC_CAP_8BIT);
    if(frame&&lcd_begin())xTaskCreate(display,"orbit",7168,NULL,3,NULL);
    // Separate panel/backlight, I2S and radio startup. A missing panel must
    // not prevent the local console or the network from coming up.
    for(int i=0;i<30 && !lcd_tx;i++)waitms(10);
    waitms(80);
    periph_init();
    waitms(180);
    paired=setup_link();
    command("status");
    for(;;){
        if(uart)serial_tick(command);
        if(usb)usb_tick();
        scan();
        if(local>=0&&override_expired(now_ms(),chosen))local=-1;
        int target=display_target(local,live(),atomic_load(&remote));
        if(periph_tap()&&target==0&&!pattern&&!echoing){echoing=true;echo_start=now_ms();}
        if(target||pattern||now_ms()-echo_start>5000)echoing=false;
        face=echoing?4:target;
        gpio_set_level(LED,lcd_tx?(live()?0:now_ms()%2000>100):now_ms()%300>140);
        vTaskDelay(1);
    }
}
