#include "panel.h"
#include "driver/gpio.h"
#include "driver/spi_master.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "esp_attr.h"

enum { DC=9,CS=10,MOSI=11,SCK=12,RST=13,BL=14,ROWS=8 };
static spi_device_handle_t handle;
static DMA_ATTR uint16_t pixels[240*ROWS];
static bool lcd,first=true;
static int previous=-1;
static void pin(int gpio,int value){
    gpio_set_level(gpio,value);gpio_set_direction(gpio,GPIO_MODE_OUTPUT);
}
static void delay(int ms){vTaskDelay(pdMS_TO_TICKS(ms)+1);}
static bool transfer(bool data,const void *ptr,size_t n){
    spi_transaction_t t={.length=8*n};
    if(n<=4){t.flags=SPI_TRANS_USE_TXDATA;memcpy(t.tx_data,ptr,n);}
    else t.tx_buffer=ptr;
    gpio_set_level(DC,data);
    return spi_device_polling_transmit(handle,&t)==ESP_OK;
}
static bool cmd(uint8_t code,const uint8_t *args,size_t n){
    return transfer(false,&code,1)&&(!n||transfer(true,args,n));
}
static bool one(uint8_t code,uint8_t val){return cmd(code,&val,1);}
static bool start_oled(void){
    // SSD1351 128x128, horizontal increment and high-byte-first RGB565.
    static const uint8_t params[][5]={
        {0xfd,1,0x12},{0xfd,1,0xb1},{0xae,0},{0xb3,1,0xf1},{0xca,1,0x7f},
        {0xa0,1,0x74},{0xa1,1,0},{0xa2,1,0},{0xab,1,1},
        {0xb4,3,0xa0,0xb5,0x55},{0xc1,3,0xc8,0x80,0xc0},
        {0xb1,1,0x32},{0xb2,3,0xa4,0,0},{0xbb,1,0x17},{0xb6,1,1},
        {0xbe,1,5},{0xb9,0},{0xa6,0}
    };
    for(size_t i=0;i<sizeof(params)/sizeof(params[0]);i++){
        const uint8_t *p=params[i];
        if(!cmd(p[0],p+2,p[1]))return false;
    }
    return true;
}
bool panel_init(bool is_lcd){
    lcd=is_lcd;
    pin(BL,0);pin(DC,0);pin(CS,1);pin(RST,1);
    spi_bus_config_t bus={.mosi_io_num=MOSI,.miso_io_num=-1,.sclk_io_num=SCK,
        .quadwp_io_num=-1,.quadhd_io_num=-1,.max_transfer_sz=sizeof(pixels)};
    spi_device_interface_config_t dev={.mode=0,.clock_speed_hz=lcd?10000000:4000000,
        .spics_io_num=CS,.queue_size=1};
    if(spi_bus_initialize(SPI2_HOST,&bus,SPI_DMA_CH_AUTO)!=ESP_OK ||
       spi_bus_add_device(SPI2_HOST,&dev,&handle)!=ESP_OK)return false;
    delay(40);gpio_set_level(RST,0);delay(25);gpio_set_level(RST,1);delay(320);
    if(!lcd)return start_oled();
    if(!cmd(0x11,NULL,0))return false;
    delay(130);
    return one(0x36,0x00)&&one(0x3a,0x05)&&cmd(0x21,NULL,0)&&cmd(0x13,NULL,0);
}
bool panel_draw(const viewport_t *v,bool pattern,unsigned brightness){
    if(v->panel_px!=(lcd?240:128)||brightness>3)return false;
    static const uint8_t contrasts[]={1,4,8,12};
    if(previous!=(int)brightness){
        if(!lcd&&!one(0xc7,contrasts[brightness]))return false;
        previous=brightness;
    }
    if(lcd){
        uint8_t a[]={0,0,0,239};
        if(!cmd(0x2a,a,4)||!cmd(0x2b,a,4)||!cmd(0x2c,NULL,0))return false;
    }else{
        uint8_t a[]={0,127};
        if(!cmd(0x15,a,2)||!cmd(0x75,a,2)||!cmd(0x5c,NULL,0))return false;
    }
    for(int y=0;y<v->panel_px;y+=ROWS){
        for(int i=0;i<ROWS;i++)sample_row(pixels+i*v->panel_px,y+i,v,pattern);
        if(lcd&&brightness<3&&!pattern){
            for(int i=0;i<ROWS*v->panel_px;i++){
                unsigned c=__builtin_bswap16(pixels[i]),f=brightness+1;
                unsigned r=(c>>11)*f/4,g=((c>>5)&63)*f/4,b=(c&31)*f/4;
                pixels[i]=__builtin_bswap16((r<<11)|(g<<5)|b);
            }
        }
        if(!transfer(true,pixels,2*ROWS*v->panel_px))return false;
    }
    if(first){
        if(!cmd(lcd?0x29:0xaf,NULL,0))return false;
        delay(lcd?40:210);
        if(lcd)gpio_set_level(BL,1);
        first=false;
    }
    return true;
}
