/* Nova sensor and audio workers. No filesystem, Wi-Fi, or speech service calls.
 * The speaker is hardware-disabled except for a bounded, local playback. */
#include "periph.h"
#include "knock.h"
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <math.h>
#include <stdatomic.h>
#include "driver/gpio.h"
#include "driver/i2c_master.h"
#include "driver/i2s_std.h"
#include "esp_timer.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"

enum {
    AMP=4, BCLK=5, WS=6, DOUT=7, DIN=15, DRDY=16, SDA=17, SCL=18,
    RATE=16000, BLOCK=160, SAMPLES=RATE*5/2, TONE=RATE/5, MAX_PEAK=1536
};
enum { IDLE, RECORD, TEST };
typedef struct {
    bool ready, mic, speaker;
    int level, peak;
    const char *state;
} audio_view_t;
typedef struct {
    bool live;
    uint8_t id, interrupt;
    int32_t accel[3], gyro[3];
    uint32_t samples;
    const char *test;
} imu_view_t;
static portMUX_TYPE lock=portMUX_INITIALIZER_UNLOCKED;
static audio_view_t audio={.state="starting"};
static imu_view_t imu={.test="not_run"};
static atomic_bool muted, cancel_audio, test_requested;
static atomic_int requested;
static atomic_bool tap_enabled,tap_seen;
bool periph_tap(void){return atomic_exchange(&tap_seen,false);}
void periph_enable_tap(bool on){tap_enabled=on;tap_seen=false;}
static i2s_chan_handle_t tx,rx;
static i2c_master_dev_handle_t sensor;
static int32_t input[2*BLOCK],output[2*BLOCK];
static int32_t dc;
static int64_t now_ms(void) { return esp_timer_get_time()/1000; }
static void wait_ms(unsigned ms) { vTaskDelay(pdMS_TO_TICKS(ms)+1); }

static void update_audio(audio_view_t a)
{
    portENTER_CRITICAL(&lock);
    audio=a;
    portEXIT_CRITICAL(&lock);
}
static void update_imu(imu_view_t v)
{
    portENTER_CRITICAL(&lock);
    imu=v;
    portEXIT_CRITICAL(&lock);
}

int periph_level(void)
{
    portENTER_CRITICAL(&lock);
    int n=audio.mic && !audio.speaker ? audio.level:0;
    portEXIT_CRITICAL(&lock);
    return atomic_load(&muted) ? 0:n;
}

void periph_json(char *out, size_t cap)
{
    if (!out || !cap) return;
    portENTER_CRITICAL(&lock);
    audio_view_t a=audio;
    imu_view_t v=imu;
    portEXIT_CRITICAL(&lock);
    bool silence=atomic_load(&muted);
    int n=snprintf(out,cap,
        "{\"audio\":{\"i2s\":%u,\"signal\":%u,\"muted\":%u,\"speaker\":%u,"
        "\"state\":\"%s\",\"level\":%d,\"peak\":%d},"
        "\"imu\":{\"online\":%u,\"id\":%u,\"int1\":%u,\"samples\":%lu,"
        "\"accel_mg\":[%ld,%ld,%ld],\"gyro_mdps\":[%ld,%ld,%ld],\"self_test\":\"%s\"}}",
        a.ready,a.mic&&!silence,silence,a.speaker&&!silence,silence?"muted":a.state,
        silence?0:a.level,silence?0:a.peak,v.live,v.id,v.interrupt,(unsigned long)v.samples,
        (long)v.accel[0],(long)v.accel[1],(long)v.accel[2],
        (long)v.gyro[0],(long)v.gyro[1],(long)v.gyro[2],v.test);
    if (n<0 || (size_t)n>=cap) snprintf(out,cap,"{}");
}

bool periph_cmd(const char *line,char *out,size_t cap)
{
    if (!line || !out || !cap) return false;
    if (!strcmp(line,"audio status") || !strcmp(line,"imu")) {
        periph_json(out,cap); return true;
    }
    const char *reply="ok";
    if (!strcmp(line,"audio mute") || !strcmp(line,"audio stop")) {
        if (!strcmp(line,"audio mute")) atomic_store(&muted,true);
        atomic_store(&cancel_audio,true);
        gpio_set_level(AMP,0);
    } else if (!strcmp(line,"audio unmute")) {
        atomic_store(&muted,false);
    } else if (!strcmp(line,"imu test")) {
        portENTER_CRITICAL(&lock);
        bool ready=imu.live;
        portEXIT_CRITICAL(&lock);
        if (!ready) reply="imu_unavailable";
        else if (atomic_exchange(&test_requested,true)) reply="busy";
        else reply="queued";
    } else if (!strcmp(line,"audio record") || !strcmp(line,"audio test")) {
        int cmd=!strcmp(line,"audio record") ? RECORD:TEST;
        int expected=IDLE;
        portENTER_CRITICAL(&lock);
        bool ready=audio.ready, active=audio.mic;
        portEXIT_CRITICAL(&lock);
        if (atomic_load(&muted)) reply="muted";
        else if (!ready) reply="i2s_unavailable";
        else if (cmd==RECORD && !active) reply="no_mic_signal";
        else if (atomic_load(&cancel_audio) ||
                 !atomic_compare_exchange_strong(&requested,&expected,cmd)) reply="busy";
        else reply="queued";
    } else return false;
    snprintf(out,cap,"{\"result\":\"%s\"}",reply);
    return true;
}

static bool clocks_on(void)
{
    if (i2s_channel_enable(tx)!=ESP_OK) return false;
    if (i2s_channel_enable(rx)==ESP_OK) return true;
    i2s_channel_disable(tx);
    return false;
}

static bool setup_audio(void)
{
    i2s_chan_config_t chan=I2S_CHANNEL_DEFAULT_CONFIG(I2S_NUM_0,I2S_ROLE_MASTER);
    chan.dma_desc_num=4;
    chan.dma_frame_num=BLOCK;
    chan.auto_clear_after_cb=true;
    if (i2s_new_channel(&chan,&tx,&rx)!=ESP_OK) return false;
    const i2s_std_config_t cfg={
        .clk_cfg=I2S_STD_CLK_DEFAULT_CONFIG(RATE),
        .slot_cfg=I2S_STD_PHILIPS_SLOT_DEFAULT_CONFIG(I2S_DATA_BIT_WIDTH_32BIT,I2S_SLOT_MODE_STEREO),
        .gpio_cfg={
            .mclk=I2S_GPIO_UNUSED,.bclk=BCLK,.ws=WS,.dout=DOUT,.din=DIN,
        },
    };
    if (i2s_channel_init_std_mode(tx,&cfg)!=ESP_OK ||
        i2s_channel_init_std_mode(rx,&cfg)!=ESP_OK) return false;
    /* Pull down the un-driven half-frame when the mic is absent or tri-stated. */
    gpio_set_pull_mode(DIN,GPIO_PULLDOWN_ONLY);
    return true;
}

static void clear_audio(void *ptr,size_t len)
{
    volatile uint8_t *p=ptr;
    while (len--) *p++=0;
}

/* Left, signed, MSB aligned. Use a DC blocker before measuring speech energy.
 * Validity is signal activity only. A digital input cannot prove mic identity. */
static int read_block(int16_t *samples,audio_view_t *a,unsigned *quiet)
{
    size_t bytes=0;
    if (i2s_channel_read(rx,input,sizeof(input),&bytes,50)!=ESP_OK || bytes!=sizeof(input)) return -1;
    int peak=0,low=32767,high=-32768;
    int64_t energy=0;
    for (int i=0;i<BLOCK;i++) {
        int x=input[i*2]>>16;
        if (x<low) low=x;
        if (x>high) high=x;
        dc+=x-(dc>>5);
        int y=x-(dc>>5);
        if (y>32767) y=32767;
        if (y< -32767) y=-32767;
        if (samples) samples[i]=(int16_t)y;
        int magnitude=abs(y);
        if (magnitude>peak) peak=magnitude;
        energy+=(int64_t)y*y;
    }
    memset(input,0,sizeof(input));
    if (high-low>=2) { *quiet=0; a->mic=true; }
    else if (++*quiet>=40) a->mic=false;
    int level=(int)(15.f*log10f(1.f+(float)energy/BLOCK));
    if (level>100) level=100;
    a->level=a->mic ? (a->level*3+level+2)/4 : 0;
    a->peak=a->mic?peak:0;
    return peak;
}

static bool aborted(void)
{
    return atomic_load(&muted) || atomic_load(&cancel_audio);
}

static bool write_block(void)
{
    size_t sent=0;
    return i2s_channel_write(tx,output,sizeof(output),&sent,45)==ESP_OK && sent==sizeof(output);
}

/* Only start the amp after silent clocks. Never route live capture to DIN.
 * DMA auto-clears played data. The output is strictly peak limited. */
static bool play(const int16_t *clip,int peak,audio_view_t *a)
{
    int length=clip?SAMPLES:TONE;
    int gain=clip && peak>0 ? (MAX_PEAK*256)/peak : 0;
    if (gain>16*256) gain=16*256;
    memset(output,0,sizeof(output));
    if (!write_block() || aborted()) return false;
    gpio_set_level(AMP,1);
    if (aborted()) { gpio_set_level(AMP,0); return false; }
    a->speaker=true; a->level=0; a->peak=0;
    a->state=clip?"playing":"speaker_test";
    update_audio(*a);
    bool ok=true;
    for (int start=0;start<length && !aborted();start+=BLOCK) {
        for (int i=0;i<BLOCK;i++) {
            int t=start+i;
            int amp=clip ? clip[t]*gain/256 : (int)(480.f*sinf(6.28318531f*700*t/RATE));
            if (amp>MAX_PEAK) amp=MAX_PEAK;
            if (amp< -MAX_PEAK) amp=-MAX_PEAK;
            int fade=t<length-1-t?t:length-1-t;
            if (fade<BLOCK) amp=amp*fade/BLOCK;
            output[2*i]=amp*65536;
            output[2*i+1]=0;
        }
        if (!write_block()) { ok=false; break; }
    }
    memset(output,0,sizeof(output));
    for (int i=0;ok && i<5 && !aborted();i++) ok=write_block();
    gpio_set_level(AMP,0);
    a->speaker=false;
    return ok && !aborted();
}

static void sound_worker(void *unused)
{
    audio_view_t a={.state="i2s_error"};
    if (!setup_audio()) { update_audio(a); vTaskDelete(NULL); return; }
    bool running=false;
    unsigned quiet=0,skip=0;
    for (;;) {
        if (atomic_load(&muted)) {
            gpio_set_level(AMP,0);
            if (running) {
                i2s_channel_disable(rx);
                i2s_channel_disable(tx);
                running=false;
            }
            memset(input,0,sizeof(input));
            memset(output,0,sizeof(output));
            a=(audio_view_t){.state="muted"};
            update_audio(a);
            atomic_store(&requested,IDLE);
            atomic_store(&cancel_audio,false);
            wait_ms(15);
            continue;
        }
        if (!running) {
            if (!clocks_on()) {
                a=(audio_view_t){.state="clock_error"};
                update_audio(a); wait_ms(800); continue;
            }
            running=true; a.ready=true; dc=0; skip=6;
        }
        if (atomic_exchange(&cancel_audio,false)) atomic_store(&requested,IDLE);
        int cmd=atomic_load(&requested);
        if (cmd!=IDLE && !skip) {
            int16_t *clip=NULL;
            int peak=0;
            bool ok=cmd==TEST;
            if (cmd==RECORD) {
                clip=malloc(SAMPLES*sizeof(int16_t));
                if (clip) {
                    a.state="recording"; update_audio(a);
                    ok=true;
                    for (int j=0;j<SAMPLES;j+=BLOCK) {
                        if (aborted()) { ok=false; break; }
                        int p=read_block(clip+j,&a,&quiet);
                        if (p<0) { ok=false; break; }
                        if (p>peak) peak=p;
                        update_audio(a);
                    }
                    if (!a.mic || peak<2) ok=false;
                }
            }
            if (ok && !aborted()) ok=play(clip,peak,&a);
            gpio_set_level(AMP,0);
            a.speaker=false; a.level=0; a.peak=0;
            a.state=aborted()?"stopped":ok?"complete":cmd==RECORD&&!clip?"no_ram":"audio_error";
            if (clip) { clear_audio(clip,SAMPLES*sizeof(int16_t)); free(clip); }
            update_audio(a);
            atomic_store(&requested,IDLE);
            dc=0;
            skip=8; /* drain RX backlog and reject the speaker's decay */
            continue;
        }
        if (read_block(NULL,&a,&quiet)<0) {
            a.ready=false; a.mic=false; a.level=0; a.state="read_error";
            update_audio(a); wait_ms(40); continue;
        }
        if (skip) { skip--; continue; }
        a.ready=true;
        a.state=a.mic ? "meter":"no_signal";
        update_audio(a);
    }
}

/* LSM6DS3TR-C. All transactions run on this worker with finite timeouts. */
static bool imu_write(uint8_t addr,uint8_t value)
{
    uint8_t pair[2]={addr,value};
    return i2c_master_transmit(sensor,pair,sizeof(pair),25)==ESP_OK;
}
static bool imu_read(uint8_t addr,uint8_t *data,size_t count)
{
    return i2c_master_transmit_receive(sensor,&addr,1,data,count,25)==ESP_OK;
}
static int16_t sample(const uint8_t *p)
{
    return (int16_t)(p[0] | ((uint16_t)p[1]<<8));
}

static bool setup_imu(imu_view_t *v)
{
    v->id=0;
    if (!imu_read(0x0f,&v->id,1) || v->id!=0x6a || !imu_write(0x12,0x01)) return false;
    uint8_t ctrl=1;
    for (int i=0; i<10 && (ctrl&1); i++) {
        wait_ms(5);
        if (!imu_read(0x12,&ctrl,1)) return false;
    }
    /* BDU + IF_INC, disable stimulus, 104 Hz, +/-2 g and +/-245 dps. */
    return !(ctrl&1) && imu_write(0x12,0x44) && imu_write(0x14,0) &&
           imu_write(0x10,0x40) && imu_write(0x11,0x40) && imu_write(0x0d,1);
}

static bool average_axis(bool gyro,int32_t out[3])
{
    uint8_t data[6],status;
    const int64_t limit=now_ms()+450;
    int n=0;
    while (n<6 && now_ms()<limit) {
        if (!imu_read(0x1e,&status,1)) return false;
        if (!(status&(gyro?2:1))) { wait_ms(2); continue; }
        if (!imu_read(gyro?0x22:0x28,data,sizeof(data))) return false;
        /* Discard the first fresh sample, average the next five. */
        if (n++) for (int i=0;i<3;i++) out[i]+=sample(data+i*2);
    }
    return n==6;
}

/* Positive electrostatic stimulus. Values are evaluated on each axis. */
static bool axis_test(bool gyro)
{
    int32_t base[3]={0},stim[3]={0};
    /* Accelerometer: 52 Hz +/-4 g. Gyroscope: 208 Hz +/-2000 dps. */
    if (!imu_write(0x10,gyro?0:0x38) || !imu_write(0x11,gyro?0x5c:0) ||
        !imu_write(0x14,0)) return false;
    wait_ms(gyro?150:100);
    if (!average_axis(gyro,base) || !imu_write(0x14,gyro?0x04:0x01)) return false;
    wait_ms(gyro?50:100);
    if (!average_axis(gyro,stim) || !imu_write(0x14,0)) return false;
    for (int i=0;i<3;i++) {
        int32_t delta=abs(stim[i]-base[i]);
        /* five readings, 0.122 mg/LSB or 70 mdps/LSB */
        int32_t response=gyro ? delta*70/5 : delta*122/5000;
        if (gyro ? (response<150000 || response>700000) :
                   (response<90 || response>1700)) return false;
    }
    return true;
}

static void motion_worker(void *unused)
{
    imu_view_t v={.test="not_run"};
    knock_t knock={0};
    i2c_master_bus_handle_t bus;
    const i2c_master_bus_config_t conf={
        .i2c_port=I2C_NUM_0,.sda_io_num=SDA,.scl_io_num=SCL,
        .clk_source=I2C_CLK_SRC_DEFAULT,.glitch_ignore_cnt=7,
        .flags.enable_internal_pullup=true,
    };
    const i2c_device_config_t part={
        .dev_addr_length=I2C_ADDR_BIT_LEN_7,.device_address=0x6a,.scl_speed_hz=400000,
    };
    gpio_set_direction(DRDY,GPIO_MODE_INPUT);
    if (i2c_new_master_bus(&conf,&bus)!=ESP_OK ||
        i2c_master_bus_add_device(bus,&part,&sensor)!=ESP_OK) {
        v.test="i2c_error"; update_imu(v); vTaskDelete(NULL); return;
    }
    int64_t last=0;
    bool configured=false;
    for (;;) {
        if (!configured) {
            v.live=false;
            memset(v.accel,0,sizeof(v.accel));
            memset(v.gyro,0,sizeof(v.gyro));
            memset(&knock,0,sizeof(knock));
            configured=setup_imu(&v);
            update_imu(v);
            if (!configured) { wait_ms(2500); continue; }
            last=now_ms();
            wait_ms(100);
        }
        if (atomic_exchange(&test_requested,false)) {
            v.live=false; v.test="running"; update_imu(v);
            bool xl=axis_test(false);
            bool gy=axis_test(true);
            bool disabled=imu_write(0x14,0);
            v.test=!disabled?"io_error":xl && gy ? "pass":!xl && !gy?"both_fail":xl?"gyro_fail":"accel_fail";
            configured=false; /* reset and restore measurement mode, even on failure */
            continue;
        }
        uint8_t status,data[12];
        v.interrupt=gpio_get_level(DRDY);
        if (!imu_read(0x1e,&status,1) || now_ms()-last>500) configured=false;
        else if ((status&3)==3) {
            if (!imu_read(0x22,data,sizeof(data))) configured=false;
            else {
                last=now_ms();
                v.live=true; v.samples++;
                for (int i=0;i<3;i++) {
                    v.gyro[i]=(int32_t)sample(data+i*2)*875/100;
                    v.accel[i]=(int32_t)sample(data+6+i*2)*61/1000;
                }
                if(knock_update(&knock,v.accel,(uint32_t)last)&&tap_enabled)tap_seen=true;
                update_imu(v);
            }
        }
        wait_ms(15);
    }
}

esp_err_t periph_init(void)
{
    gpio_set_level(AMP,0);
    esp_err_t rc=gpio_set_direction(AMP,GPIO_MODE_OUTPUT);
    if (rc==ESP_OK) rc=gpio_set_level(AMP,0);
    if (rc==ESP_OK && xTaskCreate(sound_worker,"nova_audio",4608,NULL,4,NULL)!=pdPASS)
        rc=ESP_ERR_NO_MEM;
    if (xTaskCreate(motion_worker,"nova_imu",4096,NULL,3,NULL)!=pdPASS)
        rc=ESP_ERR_NO_MEM;
    return rc;
}
