#pragma once
#include "kit.h"
#include "driver/usb_serial_jtag.h"
static bool usb;
static void command(const char *s);
static void emit(const char *res) {
    puts(res);
    if(usb&&usb_serial_jtag_is_connected()){
        usb_serial_jtag_write_bytes(res,strlen(res),pdMS_TO_TICKS(30));
        usb_serial_jtag_write_bytes("\r\n",2,pdMS_TO_TICKS(30));
    }
}
static void usb_tick(void){
    static char msg[128];static int n;static bool drop;
    uint8_t bytes[96];
    int count=usb_serial_jtag_read_bytes(bytes,sizeof(bytes),0);
    for(int i=0;i<count;i++){
        uint8_t c=bytes[i];
        if(c=='\r'||c=='\n'){
            if(n&&!drop){msg[n]=0;command(msg);}
            n=0;drop=false;
        }else if(c<32||c>126||n>=sizeof(msg)-1)drop=true;
        else if(!drop)msg[n++]=c;
    }
}
