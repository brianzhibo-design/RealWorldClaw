// In-memory I/O only. No serial port, radio or external supply is accessed.
#include <assert.h>
#include <math.h>
#include <errno.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <setjmp.h>
#include "../device/firmware-common/session.h"
#include "../nova/firmware/main/knock.h"
#include "power.inc"
typedef int esp_err_t;
enum { ESP_OK,ESP_FAIL,ESP_ERR_INVALID_STATE,ESP_ERR_INVALID_ARG,ESP_ERR_TIMEOUT,
       ESP_ERR_INVALID_RESPONSE,ESP_ERR_INVALID_SIZE,ESP_ERR_INVALID_CRC };
enum { SW_USER=2,DO1=4,DI1=6,WDT_DONE=15,RX_SIZE=256,UART_NUM_0=0,
       LOOP=2,NORMAL=0,LISTEN=3,TX1=0x5c,BLOCK=160 };
#define UPDATE(...) do { __VA_ARGS__; } while(0)
#define TRY(x) do { int rc_=(x); if(rc_)return rc_; } while(0)
#define TICKS(x) (x)
typedef struct {
    unsigned dout,di,worker_ms,beats,can_tx,mode;
    bool can_up;
    struct { unsigned baud,rx,lost; } port[4];
} snapshot_t;
typedef struct {uint8_t buf[RX_SIZE]; unsigned head,len;} ring_t;
static ring_t rings[4];
static snapshot_t live;
static snapshot_t snapshot(void){return live;}
static uint32_t clock_ms;
static uint32_t now_ms(void){return clock_ms;}
static bool gpio_up=true,started=true,pins[20],timers[3];
static int pulse[2]={1,2};
static int gpio_get_level(int i){return pins[i];}
static int gpio_set_level(int i,bool v){pins[i]=v;return 0;}
static int esp_timer_stop(int i){timers[i]=false;return 0;}
static int esp_timer_start_once(int i,uint64_t us){timers[i]=true;return 0;}
static bool esp_timer_is_active(int i){return timers[i];}
static void esp_rom_delay_us(int x){}
static void vTaskDelay(int x){}
static int drain_serial(int p){return 0;}
static size_t pending_bytes;
static int uart_get_buffered_data_len(int p,size_t *n){*n=pending_bytes;return 0;}
static uint8_t wire[512],req_sent[8];
static size_t remaining_bytes,offset;
static int send_bytes(int p,const uint8_t *buf,size_t n){
    assert(n==8);memcpy(req_sent,buf,n);return 0;
}
static int uart_read_bytes(int p,uint8_t *dst,size_t n,unsigned t){
    if(n>remaining_bytes)n=remaining_bytes;
    memcpy(dst,wire+offset,n);offset+=n;remaining_bytes-=n;return (int)n;
}
static uint32_t object[18],flags=5;
static int can_read(unsigned a,uint32_t *v){*v=a==TX1?0:flags;return 0;}
static int can_byte(unsigned a,uint8_t v){return 0;}
static int can_address(unsigned fifo,unsigned *a){*a=0x400;return 0;}
static int can_spi(unsigned op,unsigned a,void *obj,size_t n){
    assert(n==sizeof(object));memcpy(object,obj,n);return 0;
}
typedef struct {bool mic; int level,peak;} audio_view_t;
static int32_t dc,input[BLOCK*2];
static int rx;
static int i2s_channel_read(int r,void *b,size_t n,size_t *got,int t){*got=n;return 0;}
#include "logic.inc"

// Run the real modem/USB task, one deterministic 20 ms poll per scheduler yield.
static power_state_t power;
static int power_q,step;
static jmp_buf stop;
static uint16_t bits=OC_N|STATE_N;
static int64_t ms_now(void){return 1000+step*20;}
static int field_io_read(uint16_t *v){*v=bits;return step==11?ESP_FAIL:ESP_OK;}
static int field_io_write(uint16_t mask,uint16_t v){bits=(bits&~mask)|(v&mask);return 0;}
#define pdTRUE 1
#define pdMS_TO_TICKS(v) (v)
#define portENTER_CRITICAL(v) ((void)0)
#define portEXIT_CRITICAL(v) ((void)0)
static int xQueueReceive(int q,command_t *c,int t){
    switch(step){
        case 0:case 3:case 6:case 10:c->op=USB_ON;break;
        case 5:c->op=USB_CLEAR;break;
        case 9:c->op=USB_OFF;break;
        case 55:case 152:c->op=SIM_ESIM;break;
        case 180:c->op=LTE_ON;break;
        case 182:c->op=LTE_RESET;break;
        default:return 0;
    }return 1;
}
static void ulTaskNotifyTake(int clear,int ticks){
    if(step==0||step==6)assert(bits&VBUS);
    if(step==1)bits&=~OC_N;
    if(step==2||step==3){assert(!(bits&VBUS)&&power.fault);bits|=OC_N;}
    if(step==5)assert(!power.fault);
    if(step==11)assert(!(bits&VBUS)&&!power.io);
    if(step==55)assert(!(bits&SELECT));
    if(step==152)assert(!(bits&SELECT)); // I/O interruption restarts minimum off time
    if(step==180)assert(bits&KEY);
    if(step==182)assert((bits&KEY)&&!(bits&RESET));
    if(step==305)assert(!(bits&KEY));
    if(++step==320)longjmp(stop,1);
}
#include "controller.inc"
static void test_field(void){
    pins[SW_USER]=pins[DI1]=pins[DI1+1]=true;
    assert(output_pulse(0,9)&&output_pulse(1,2001)&&output_pulse(2,10));
    assert(!output_pulse(0,10)&&pins[4]&&output_pulse(0,20));
    pins[SW_USER]=false;field_poll();assert(!pins[4]&&!live.dout);
    pins[SW_USER]=true;clock_ms=499;assert(!output_pulse(1,2000));
    clock_ms=500;field_poll();assert(!pins[5]&&output_pulse(1,10));
    pins[DI1]=false;field_poll();field_poll();assert(!live.di);
    field_poll();assert(live.di==1);
    for(int y=2000;y<=2099;y++)for(int m=1;m<=12;m++) {
        assert(date_ok(y,m,28,23,59,59)&&!date_ok(y,m,32,0,0,0));
        if(m==2)assert(date_ok(y,m,29,0,0,0)==(y%4==0));
    }
    assert(!date_ok(2100,1,1,0,0,0)&&bcd(0xfa)<0);
    for(int j=0;j<100;j++)assert(bcd(to_bcd(j))==j);
    uint8_t bytes[512];for(unsigned i=0;i<sizeof(bytes);i++)bytes[i]=(i*71u)&255;
    remember(1,bytes,500);assert(live.port[1].lost==244&&rings[1].len==256);
    for(unsigned i=0;i<256;i++)assert(rings[1].buf[(rings[1].head+i)%256]==bytes[i+244]);
    unsigned v;assert(number("42",10,42,&v)&&v==42&&!number("-1",10,100,&v));
    assert(unhex("00fa",bytes)==2&&bytes[1]==250&&unhex("0",bytes)<0&&unhex("GG",bytes)<0);
    assert(valid_apn("iot.prod-2")&&!valid_apn("a..b")&&!valid_apn("x.-b")&&!valid_apn(""));
    if(!setjmp(stop))control_task(NULL);
    puts("PASS output cut-off, debounce, clock/calendar, ring saturation, APN, USB OC latch, I/O loss, SIM wait, LTE pulse");
}
static void test_buses(void){
    char buf[200];
    live.port[0].baud=9600;
    for(int i=0;i<7;i++){
        uint8_t frame[]={1,3,2,0,42,0,0};
        if(i==2)frame[0]=2;
        if(i==3)frame[2]=4;
        if(i==4){frame[1]=0x83;frame[2]=2;}
        size_t n=i==4?5:7;unsigned crc=rtu_crc(frame,n-2);
        frame[n-2]=crc;frame[n-1]=(crc>>8)^(i==1);
        memcpy(wire,frame,n);offset=0;remaining_bytes=n-(i==5);pending_bytes=(i==6);
        int e=modbus_read(0,1,3,0,1,buf,sizeof(buf));
        const int results[]={0,ESP_ERR_INVALID_CRC,ESP_ERR_INVALID_RESPONSE,ESP_ERR_INVALID_SIZE,0,ESP_ERR_TIMEOUT,ESP_ERR_INVALID_STATE};
        assert(e==results[i]);
        if(!i)assert(!strcmp(buf,"OK 42")&&!memcmp(req_sent,"\1\3\0\0\0\1\204\12",8));
        if(i==4)assert(!strcmp(buf,"ERR Modbus exception 2"));
    }
    assert(modbus_read(0,1,4,65535,2,buf,sizeof(buf))==ESP_ERR_INVALID_ARG);
    uint8_t payload[64]={1};
    live.can_up=true;live.mode=LISTEN;assert(can_send(0,0,payload,2)==ESP_ERR_INVALID_STATE);
    live.mode=LOOP;
    for(int i=0;i<16;i++) {
        assert(!can_send(0x1fffffff,1,payload,dlc_size[i]));
        assert(object[0]==0x1fffffff && object[1]==(unsigned)(0xd0+i));
    }
    assert(can_send(1,0,payload,9)&&can_send(1,1,payload,10)&&can_send(0x20000000,1,payload,4));
    flags=0;assert(can_send(1,0,payload,2)==ESP_ERR_INVALID_STATE);
    puts("PASS Modbus RTU response, exception, CRC, wrong unit/length, timeout, busy, CAN listen/loop/DLC/FIFO");
}
static unsigned received;
static void parse(const char *s){assert(!strcmp(s,"face idle"));received++;}
static void test_displays(void){
    memcpy(wire,"face idle\r\nface idle\n",21);offset=0;remaining_bytes=21;serial_tick(parse);
    assert(received==2&&face_id("unknown")==-1);
    for(int i=0;i<7;i++)assert(face_id(faces[i])==i);
    uint32_t start=UINT32_MAX-2000;
    assert(link_fresh(1,1,start+3999,start)&&!link_fresh(1,1,start+4000,start));
    assert(!override_expired(start+119999,start)&&override_expired(start+120000,start));
    for(unsigned i=0;i<60u*86400;i++){
        uint32_t now=start+1000u*i,age=(i%61)*1000u;
        int remote=i%7,local=i%19==0?3:-1;
        bool connected=i%97!=0;
        bool fresh=link_fresh(connected,true,now,now-age);
        assert(display_target(local,fresh,remote)==(local==3?3:connected&&i%61<4?remote:0));
    }
    audio_view_t a={0};unsigned quiet=0;
    for(int pass=0;pass<43;pass++){
        for(int j=0;j<BLOCK;j++){
            input[2*j]=pass==1?(j%2?INT32_MAX:INT32_MIN):0;
            input[2*j+1]=INT32_MAX;
        }
        assert(read_block(NULL,&a,&quiet)>=0);
        if(pass==0||pass==42)assert(!a.mic);
        if(pass==1)assert(a.mic&&a.peak==32736 /* after DC blocker */&&a.level>0);
    }
    knock_t k={0};int32_t xyz[3]={0,0,1000};
    for(int t=0;t<=900;t+=10)assert(!knock_update(&k,xyz,t));
    xyz[0]=480;assert(knock_update(&k,xyz,910));
    xyz[0]=0;assert(!knock_update(&k,xyz,920)&&!knock_update(&k,xyz,1800));
    puts("PASS 60 virtual days at 1 Hz, wrap, timeouts, serial, seven states, I2S input rails, quiet recovery, knock");
}
int main(void){test_field();test_buses();test_displays();return 0;}
