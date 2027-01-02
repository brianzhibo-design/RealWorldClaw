/* Node-1 EVT3. All actuator and bus transmit commands are local and explicit.
 * No automatic writes to Modbus nodes, no card formatting, no active CAN on boot. */
#include "field.h"
#include <ctype.h>
#include <errno.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "driver/gpio.h"
#include "driver/i2c_master.h"
#include "driver/spi_master.h"
#include "driver/uart.h"
#include "driver/sdspi_host.h"
#include "esp_rom_sys.h"
#include "esp_timer.h"
#include "esp_vfs_fat.h"
#include "freertos/FreeRTOS.h"
#include "freertos/semphr.h"
#include "freertos/task.h"
#include "sdmmc_cmd.h"

#define TRY(expr) do { esp_err_t rc_ = (expr); if (rc_ != ESP_OK) return rc_; } while (0)
#define TICKS(ms) ((TickType_t)(((ms) + portTICK_PERIOD_MS - 1) / portTICK_PERIOD_MS))
#include "esp_bit_defs.h"
enum { SW_USER=2, DO1=4, DO2=5, DI1=6, DI2=7, WDT_DONE=15, CAN_CS=21, ETH_CS=13 };
enum { PORT_A=2, PORT_B=3, PORT_COUNT=4, RX_SIZE=256, XFER_MS=30 };
typedef struct {
    bool up;
    unsigned baud, rx, tx, lost, errors;
} serial_info_t;
typedef struct {
    uint32_t sampled[2], rtc_ms, worker_ms;
    int adc[2];
    unsigned di, dout, beats, can_rx, can_tx, can_loss, can_errors;
    bool tca, rtc_ok, sd, can_up, bus_off;
    uint16_t io;
    int mode;
    char utc[24], can_last[168];
    serial_info_t port[PORT_COUNT];
} snapshot_t;
static snapshot_t live = { .mode = 4 };
static portMUX_TYPE mux = portMUX_INITIALIZER_UNLOCKED;
#define UPDATE(...) do { portENTER_CRITICAL(&mux); __VA_ARGS__; portEXIT_CRITICAL(&mux); } while (0)
static uint32_t now_ms(void) { return (uint32_t)(esp_timer_get_time()/1000); }
static snapshot_t snapshot(void) {
    snapshot_t s;
    UPDATE(s=live);
    return s;
}
static esp_timer_handle_t pulse[2];
static bool gpio_up, started;
static SemaphoreHandle_t io_lock, rtc_lock, can_lock, port_lock[PORT_COUNT];
static i2c_master_bus_handle_t bus;
static i2c_master_dev_handle_t tca, ads, rtc, sc;
static uint16_t io_shadow;
static spi_device_handle_t can_dev;
static sdmmc_card_t *card;
static bool sd_bus;
static const uint8_t dlc_size[16]={0,1,2,3,4,5,6,7,8,12,16,20,24,32,48,64};

static void low(void *arg) {
    unsigned ch=(unsigned)(uintptr_t)arg;
    gpio_set_level(DO1+ch, 0);
    UPDATE(live.dout &= ~(1U<<ch));
}
static void safe_off(void) {
    if (!gpio_up) return;
    for (unsigned ch=0; ch<2; ++ch) {
        if (pulse[ch]) (void)esp_timer_stop(pulse[ch]);
        low((void *)(uintptr_t)ch);
    }
}
static esp_err_t output_pulse(unsigned ch, unsigned ms) {
    if (ch>1 || ms<10 || ms>2000) return ESP_ERR_INVALID_ARG;
    if (!started || !pulse[ch] || !gpio_get_level(SW_USER) ||
        now_ms()-snapshot().worker_ms>=500 || esp_timer_is_active(pulse[ch])) return ESP_ERR_INVALID_STATE;
    /* Arm shutdown before driving the pin. The timer runs even if console I/O stalls. */
    TRY(esp_timer_start_once(pulse[ch], ms*1000ULL));
    TRY(gpio_set_level(DO1+ch,1));
    UPDATE(live.dout |= 1U<<ch);
    if (!esp_timer_is_active(pulse[ch]) || !gpio_get_level(SW_USER)) {
        low((void *)(uintptr_t)ch);
        return ESP_ERR_INVALID_STATE;
    }
    return ESP_OK;
}
void field_poll(void) {
    if (!gpio_up) return;
    static uint8_t history[2];
    static uint32_t last;
    unsigned active=snapshot().di;
    for (int i=0;i<2;i++) {
        history[i]=((history[i]<<1)|!gpio_get_level(DI1+i))&7;
        if (history[i]==7) active|=1U<<i;
        if (!history[i]) active&=~(1U<<i);
    }
    UPDATE(live.di=active);
    uint32_t now=now_ms();
    bool healthy=started && now-snapshot().worker_ms<500;
    if (!gpio_get_level(SW_USER) || !healthy) {
        if (snapshot().dout) safe_off();
    }
    /* TI TPL5010 recognises the first rising edge in each window. R12 is DNP. */
    if (healthy && now-last>=1000) {
        gpio_set_level(WDT_DONE,1);
        esp_rom_delay_us(10);
        gpio_set_level(WDT_DONE,0);
        UPDATE(live.beats++);
        last=now;
    }
}

static esp_err_t get_reg(i2c_master_dev_handle_t dev, uint8_t reg, uint8_t *p, size_t n) {
    if (!dev) return ESP_ERR_INVALID_STATE;
    return i2c_master_transmit_receive(dev,&reg,1,p,n,XFER_MS);
}
static esp_err_t put_reg(i2c_master_dev_handle_t dev, uint8_t reg, const uint8_t *p, size_t n) {
    uint8_t b[65];
    if (!dev || n>64) return ESP_ERR_INVALID_STATE;
    b[0]=reg;
    memcpy(b+1,p,n);
    return i2c_master_transmit(dev,b,n+1,XFER_MS);
}
static esp_err_t set8(i2c_master_dev_handle_t d, uint8_t reg, uint8_t v) {
    return put_reg(d,reg,&v,1);
}
static esp_err_t add_device(uint8_t address, i2c_master_dev_handle_t *out) {
    i2c_device_config_t cfg={.dev_addr_length=I2C_ADDR_BIT_LEN_7, .device_address=address,
                             .scl_speed_hz=400000};
    return i2c_master_bus_add_device(bus,&cfg,out);
}

/* TCA9539. Preload latches before enabling outputs. Leave the expansion card
 * reset/disable pins on their external pull-ups, LEDs off, spare pins driven low. */
static esp_err_t tca_start(void) {
    const uint8_t out[2]={0,0x38}, polarity[2]={0,0}, dir[2]={0xe4,0x07};
    uint8_t check[2];
    TRY(put_reg(tca,2,out,2));
    TRY(put_reg(tca,4,polarity,2));
    TRY(put_reg(tca,6,dir,2));
    TRY(get_reg(tca,6,check,2));
    if (memcmp(check,dir,2)) return ESP_ERR_INVALID_RESPONSE;
    io_shadow=0x3800;
    return ESP_OK;
}
static bool io_configured;
esp_err_t field_io_read(uint16_t *value) {
    if (!value) return ESP_ERR_INVALID_ARG;
    if (!io_lock) return ESP_ERR_INVALID_STATE;
    if (!xSemaphoreTake(io_lock,TICKS(50))) return ESP_ERR_TIMEOUT;
    uint8_t b[2];
    esp_err_t rc=io_configured ? get_reg(tca,0,b,2) : ESP_ERR_INVALID_STATE;
    if (rc==ESP_OK) {
        *value=b[0]|((uint16_t)b[1]<<8);
        UPDATE(live.io=*value; live.tca=true);
    } else {
        UPDATE(live.tca=false);
    }
    xSemaphoreGive(io_lock);
    return rc;
}
static esp_err_t write_outputs(uint16_t mask,uint16_t val) {
    if (!io_lock) return ESP_ERR_INVALID_STATE;
    if (!xSemaphoreTake(io_lock,TICKS(50))) return ESP_ERR_TIMEOUT;
    uint16_t next=(io_shadow&~mask)|(val&mask);
    uint8_t b[2]={(uint8_t)next,(uint8_t)(next>>8)};
    esp_err_t rc=io_configured ? put_reg(tca,2,b,2) : ESP_ERR_INVALID_STATE;
    if (rc==ESP_OK) io_shadow=next;
    else { UPDATE(live.tca=false); }
    xSemaphoreGive(io_lock);
    return rc;
}
esp_err_t field_io_write(uint16_t mask,uint16_t bits) {
    if (mask & ~0x001bU) return ESP_ERR_INVALID_ARG;
    return write_outputs(mask,bits);
}

/* ADC conversions run asynchronously. No stale or failed conversion is a valid zero. */
static void adc_step(uint32_t now) {
    static bool pending;
    static unsigned ch;
    static uint32_t due,start;
    if ((int32_t)(now-due)<0) return;
    uint8_t b[2];
    if (pending) {
        if (get_reg(ads,1,b,2)!=ESP_OK || now-start>150) goto fail;
        if (!(b[0]&0x80)) return;
        if (((b[0]>>4)&7)!=(4+ch) || get_reg(ads,0,b,2)!=ESP_OK) goto fail;
        int sample=(int16_t)(((uint16_t)b[0]<<8)|b[1]);
        UPDATE(live.adc[ch]=sample; live.sampled[ch]=now);
        ch^=1;
    }
    b[0]=(uint8_t)(0xc3U|(ch<<4)); /* OS, single-ended, ±4.096 V, one-shot */
    b[1]=0x83;                     /* 128 SPS, comparator disabled */
    if (put_reg(ads,1,b,2)!=ESP_OK) goto fail;
    start=now; due=now+9; pending=true;
    return;
fail:
    pending=false; due=now+1000;
    UPDATE(live.sampled[0]=live.sampled[1]=0);
}

/* DS3231. Dates are UTC, limited to 2000..2099. OSF invalidates an apparent date. */
static int bcd(uint8_t x) { return (x&15)>9 || (x>>4)>9 ? -1 : (x>>4)*10+(x&15); }
static uint8_t to_bcd(int i) { return (uint8_t)((i/10)*16+i%10); }
static bool date_ok(int y,int m,int d,int h,int min,int sec) {
    static const int month_days[]={31,28,31,30,31,30,31,31,30,31,30,31};
    return y>=2000 && y<=2099 && m>=1 && m<=12 && d>=1 &&
        d<=month_days[m-1]+(m==2 && y%4==0) && h>=0 && h<24 &&
        min>=0 && min<60 && sec>=0 && sec<60;
}
static esp_err_t rtc_read(void) {
    uint8_t r[7],status;
    TRY(get_reg(rtc,0x0f,&status,1));
    TRY(get_reg(rtc,0,r,sizeof(r)));
    if ((status&0x80) || (r[5]&0x80)) return ESP_ERR_INVALID_STATE;
    int yy=2000+bcd(r[6]),mm=bcd(r[5]),dd=bcd(r[4]),h=bcd(r[2]&0x3f),mi=bcd(r[1]),s=bcd(r[0]);
    if (r[2]&0x40) {
        int hr=bcd(r[2]&0x1f);
        if (hr<1 || hr>12) return ESP_ERR_INVALID_RESPONSE;
        h=hr%12+((r[2]&0x20)?12:0);
    }
    if (!date_ok(yy,mm,dd,h,mi,s)) return ESP_ERR_INVALID_RESPONSE;
    char stamp[24]={0};
    snprintf(stamp,sizeof(stamp),"%04u-%02u-%02uT%02u:%02u:%02uZ",
        (unsigned)yy%10000,(unsigned)mm%100,(unsigned)dd%100,(unsigned)h%100,(unsigned)mi%100,(unsigned)s%100);
    uint32_t now=now_ms();
    UPDATE(live.rtc_ok=true; live.rtc_ms=now; memcpy(live.utc,stamp,sizeof(stamp)));
    return ESP_OK;
}
static esp_err_t rtc_write(const char *stamp) {
    if (strlen(stamp)!=20 || stamp[19]!='Z') return ESP_ERR_INVALID_ARG;
    int y,m,d,h,min,sec,n=0;
    if (sscanf(stamp,"%4d-%2d-%2dT%2d:%2d:%2dZ%n",&y,&m,&d,&h,&min,&sec,&n)!=6 ||
        n!=20 || !date_ok(y,m,d,h,min,sec)) return ESP_ERR_INVALID_ARG;
    static const int offsets[]={0,3,2,5,0,3,5,1,4,6,2,4};
    int yr=y-(m<3);
    int weekday=1+(yr+yr/4-yr/100+yr/400+offsets[m-1]+d)%7;
    uint8_t data[]={to_bcd(sec),to_bcd(min),to_bcd(h),(uint8_t)weekday,to_bcd(d),to_bcd(m),to_bcd(y-2000)};
    uint8_t status;
    TRY(put_reg(rtc,0,data,sizeof(data)));
    TRY(get_reg(rtc,0x0f,&status,1));
    TRY(set8(rtc,0x0f,status&0x7f));
    return rtc_read();
}

/* Serial ports 1,2 are local UARTs. A and B are the two SC16IS752 channels. */
typedef struct { uint8_t buf[RX_SIZE]; unsigned head, len; } ring_t;
static ring_t rings[PORT_COUNT];
static QueueHandle_t uart_events[2];
static void remember(int p,const uint8_t *data,size_t n) {
    ring_t *q=&rings[p];
    unsigned lost=0;
    for (size_t i=0;i<n;i++) {
        if (q->len==RX_SIZE) {
            q->head=(q->head+1)%RX_SIZE;
            --q->len;
            ++lost;
        }
        q->buf[(q->head+q->len++)%RX_SIZE]=data[i];
    }
    UPDATE(live.port[p].rx+=n; live.port[p].lost+=lost);
}
static int port_num(const char *s) {
    if (strlen(s)!=1) return -1;
    switch (tolower((unsigned char)*s)) {
        case '1': return 0;
        case '2': return 1;
        case 'a': return PORT_A;
        case 'b': return PORT_B;
        default: return -1;
    }
}
static esp_err_t uart_start(int p) {
    uart_port_t u=p+1;
    int tx=37+3*p;
    uart_config_t cfg={.baud_rate=9600,.data_bits=UART_DATA_8_BITS,.parity=UART_PARITY_DISABLE,
                       .stop_bits=UART_STOP_BITS_1,.flow_ctrl=UART_HW_FLOWCTRL_DISABLE,
                       .source_clk=UART_SCLK_DEFAULT};
    TRY(uart_driver_install(u,2048,0,24,&uart_events[p],0));
    TRY(uart_param_config(u,&cfg));
    TRY(uart_set_mode(u,UART_MODE_RS485_HALF_DUPLEX));
    /* UART RTS output is active low. Set sw_rts=1 (receive) before binding DE. */
    TRY(uart_set_rts(u,1));
    TRY(uart_set_pin(u,tx,tx+1,tx+2,UART_PIN_NO_CHANGE));
    TRY(gpio_pullup_en(tx+1));
    TRY(uart_set_rx_timeout(u,3));
    return ESP_OK;
}
static uint8_t sc_reg(int p,int reg) { return (uint8_t)((reg<<3)|((p-PORT_A)<<1)); }
static esp_err_t sc_config(int p,unsigned baud) {
    if (!baud || 921600%baud || baud>115200 || baud<1200) return ESP_ERR_INVALID_ARG;
    unsigned div=921600/baud;
    TRY(set8(sc,sc_reg(p,3),0x03)); /* 8N1 */
    TRY(set8(sc,sc_reg(p,1),0));    /* polling, no IRQ */
    TRY(set8(sc,sc_reg(p,4),0));    /* clock prescaler = 1 */
    TRY(set8(sc,sc_reg(p,3),0x83));
    TRY(set8(sc,sc_reg(p,0),div&255));
    TRY(set8(sc,sc_reg(p,1),div>>8));
    TRY(set8(sc,sc_reg(p,3),0x03));
    TRY(set8(sc,sc_reg(p,2),0x07)); /* enable and clear both FIFOs */
    uint8_t lcr=0;
    TRY(get_reg(sc,sc_reg(p,3),&lcr,1));
    return lcr==3 ? ESP_OK : ESP_ERR_INVALID_RESPONSE;
}
static esp_err_t sc_start(void) {
    TRY(set8(sc,sc_reg(PORT_A,0x0e),0x08)); /* software reset, registers of both channels */
    vTaskDelay(TICKS(2));
    TRY(set8(sc,sc_reg(PORT_A,0x0b),0));
    TRY(set8(sc,sc_reg(PORT_A,0x0a),0xff)); /* all unused GPIO are outputs */
    TRY(sc_config(PORT_A,9600));
    return sc_config(PORT_B,9600);
}
static esp_err_t serial_baud(int p,unsigned baud) {
    if (baud<1200 || baud>115200) return ESP_ERR_INVALID_ARG;
    esp_err_t rc=p<2 ? uart_set_baudrate(p+1,baud) : sc_config(p,baud);
    if (rc==ESP_OK) {
        rings[p].head=rings[p].len=0;
        UPDATE(live.port[p].baud=baud);
    }
    return rc;
}
static esp_err_t drain_serial(int p) {
    uint8_t buf[128];
    int n;
    if (p<2) {
        uart_event_t evt;
        for (int i=0;i<24 && xQueueReceive(uart_events[p],&evt,0);i++) {
            if (evt.type==UART_FIFO_OVF || evt.type==UART_BUFFER_FULL ||
                evt.type==UART_FRAME_ERR || evt.type==UART_PARITY_ERR) {
                UPDATE(live.port[p].errors++);
            }
        }
        n=uart_read_bytes(p+1,buf,sizeof(buf),0);
        if (n<0) return ESP_FAIL;
    } else {
        uint8_t lvl,lsr;
        TRY(get_reg(sc,sc_reg(p,9),&lvl,1));
        if (lvl>64) return ESP_ERR_INVALID_RESPONSE;
        if (!lvl) return ESP_OK;
        TRY(get_reg(sc,sc_reg(p,5),&lsr,1));
        if (lsr&0x1e) { UPDATE(live.port[p].errors++); }
        TRY(get_reg(sc,sc_reg(p,0),buf,lvl));
        n=lvl;
    }
    if (n) remember(p,buf,(size_t)n);
    return ESP_OK;
}
static esp_err_t send_bytes(int p,const uint8_t *buf,size_t n) {
    if (!n || n>64) return ESP_ERR_INVALID_ARG;
    if (p<2) {
        int written=uart_write_bytes(p+1,buf,n);
        esp_err_t rc=uart_wait_tx_done(p+1,TICKS(750));
        if (rc!=ESP_OK || written!=(int)n) {
            /* Disconnect a stalled driver instead of holding the bus active. */
            int de=39+p*3;
            gpio_reset_pin(de);
            gpio_set_level(de,0);
            gpio_set_direction(de,GPIO_MODE_OUTPUT);
            UPDATE(live.port[p].up=false);
            return ESP_FAIL;
        }
    } else {
        uint8_t free_slots;
        TRY(get_reg(sc,sc_reg(p,8),&free_slots,1));
        if (free_slots<n || free_slots>64) return ESP_ERR_INVALID_STATE;
        TRY(put_reg(sc,sc_reg(p,0),buf,n));
    }
    UPDATE(live.port[p].tx+=n);
    return ESP_OK;
}
static uint16_t rtu_crc(const uint8_t *p,size_t n) {
    uint16_t crc=0xffff;
    while (n--) {
        crc^=*p++;
        for (int i=0;i<8;i++) crc=(crc>>1)^((crc&1)?0xa001:0);
    }
    return crc;
}
static esp_err_t modbus_read(int p,unsigned node,unsigned fc,unsigned addr,unsigned count,
                             char *out,size_t cap) {
    if (p<0 || p>=2 || !node || node>247 || (fc!=3 && fc!=4) || !count || count>32 ||
        addr>65535 || addr+count>65536) return ESP_ERR_INVALID_ARG;
    uint8_t req[8]={(uint8_t)node,(uint8_t)fc,addr>>8,addr&255,0,(uint8_t)count};
    uint16_t crc=rtu_crc(req,6);
    req[6]=crc; req[7]=crc>>8;
    /* A single master only. Reject traffic in the silent interval before sending. */
    TRY(drain_serial(p));
    unsigned baud=snapshot().port[p].baud;
    if (!baud) return ESP_ERR_INVALID_STATE;
    vTaskDelay(TICKS(39000/baud+3)+1);
    size_t pending=0;
    TRY(uart_get_buffered_data_len(p+1,&pending));
    if (pending) return ESP_ERR_INVALID_STATE;
    TRY(send_bytes(p,req,sizeof(req)));
    uint8_t resp[69];
    int n=uart_read_bytes(p+1,resp,3,TICKS(400));
    if (n!=3) return ESP_ERR_TIMEOUT;
    if (resp[0]!=node || (resp[1]!=fc && resp[1]!=(fc|0x80))) return ESP_ERR_INVALID_RESPONSE;
    bool exception=resp[1]&0x80;
    if (!exception && resp[2]!=count*2) return ESP_ERR_INVALID_SIZE;
    int remaining=exception ? 2 : resp[2]+2;
    n=uart_read_bytes(p+1,resp+3,remaining,TICKS(150+12000*remaining/baud));
    if (n!=remaining) return ESP_ERR_TIMEOUT;
    UPDATE(live.port[p].rx+=n+3);
    if (rtu_crc(resp,n+3)!=0) return ESP_ERR_INVALID_CRC;
    if (exception) {
        snprintf(out,cap,"ERR Modbus exception %u",resp[2]);
        return ESP_OK;
    }
    size_t used=snprintf(out,cap,"OK");
    for (unsigned i=0;i<count && used<cap;i++)
        used+=snprintf(out+used,cap-used," %u",((unsigned)resp[3+2*i]<<8)|resp[4+2*i]);
    return ESP_OK;
}

/* MCP2518FD, DS20006027B. 40 MHz crystal, 500 kbit/s arbitration,
 * 2 Mbit/s FD data. Memory objects are little-endian. */
enum { CON=0x000, TREC=0x034, TX1=0x05c, RX2=0x068, FLT=0x1d0,
       CAN_RAM=0x400, OSC=0xe00, NORMAL=0, LOOP=2, LISTEN=3, CONFIG=4 };
static esp_err_t can_spi(unsigned op,unsigned addr,void *buf,size_t n) {
    if (!can_dev || n>72) return ESP_ERR_INVALID_STATE;
    uint8_t tx[76] __attribute__((aligned(4)))={0};
    uint8_t rx[76] __attribute__((aligned(4)))={0};
    tx[0]=(op<<4)|(addr>>8); tx[1]=addr;
    if (op==2) memcpy(tx+2,buf,n);
    spi_transaction_t t={.length=(n+2)*8,.tx_buffer=tx,.rx_buffer=rx};
    TRY(spi_device_acquire_bus(can_dev,portMAX_DELAY));
    esp_err_t rc=spi_device_polling_transmit(can_dev,&t);
    esp_rom_delay_us(3); /* nCS high to SDO high impedance <= 2 SCK periods at 1 MHz */
    spi_device_release_bus(can_dev);
    if (rc==ESP_OK && op==3) memcpy(buf,rx+2,n);
    return rc;
}
static esp_err_t can_read(unsigned addr,uint32_t *x) { return can_spi(3,addr,x,4); }
static esp_err_t can_write(unsigned addr,uint32_t x) { return can_spi(2,addr,&x,4); }
static esp_err_t can_byte(unsigned addr,uint8_t x) { return can_spi(2,addr,&x,1); }
static esp_err_t can_mode(unsigned mode) {
    TRY(can_byte(CON+3,mode));
    for (unsigned tries=0;tries<12;tries++) {
        uint32_t c;
        TRY(can_read(CON,&c));
        if (((c>>21)&7)==mode && ((c>>24)&7)==mode && (c&0x20)) return ESP_OK;
        vTaskDelay(TICKS(1));
    }
    return ESP_ERR_TIMEOUT;
}
static esp_err_t can_setup(int mode) {
    /* Request a safe mode even on an ESP-only reset. Reject a floating bus. */
    UPDATE(live.can_up=false; live.mode=CONFIG);
    if (!can_dev) return ESP_ERR_INVALID_STATE;
    uint32_t osc,c;
    TRY(can_read(OSC,&osc));
    if (!(osc&0x400) || osc==UINT32_MAX) return ESP_ERR_NOT_FOUND;
    TRY(can_byte(CON+3,0x08|CONFIG));
    vTaskDelay(TICKS(2));
    TRY(can_spi(0,0,NULL,0));
    vTaskDelay(TICKS(5));
    TRY(can_read(CON,&c));
    if (((c>>21)&7)!=CONFIG) return ESP_ERR_INVALID_RESPONSE;
    TRY(can_write(CON,0x04050020U)); /* ISO CRC, restrict retries, severe error -> listen */
    if (mode==CONFIG) return ESP_OK;
    uint32_t zero[16]={0};
    for (unsigned offset=0;offset<2048;offset+=sizeof(zero))
        TRY(can_spi(2,CAN_RAM+offset,zero,sizeof(zero)));
    /* BRP=1; nominal 1+63+16 TQ, data 1+15+4 TQ. Both sample at 80%. */
    TRY(can_write(0x04,0x003e0f0f));
    TRY(can_write(0x08,0x000e0303));
    TRY(can_write(0x0c,0x00021000)); /* automatic compensation, TDCO = 16 */
    TRY(can_write(TX1,0xe0000080));  /* 1 x 64B TX, no retries */
    TRY(can_write(RX2,0xf3000000));  /* 20 x 64B RX */
    TRY(can_write(0x1f0,0));
    TRY(can_write(0x1f4,0));
    TRY(can_write(FLT,0x82));        /* accept all IDs into RX FIFO 2 */
    TRY(can_mode(mode));
    UPDATE(live.mode=mode; live.can_up=true; live.bus_off=false);
    return ESP_OK;
}
static esp_err_t can_address(unsigned fifo,unsigned *addr) {
    uint32_t ua;
    TRY(can_read(fifo+8,&ua));
    if (ua>2048-72 || (ua&3)) return ESP_ERR_INVALID_RESPONSE;
    *addr=CAN_RAM+ua;
    return ESP_OK;
}
static void hex_encode(const uint8_t *buf,size_t len,char *out,size_t cap) {
    static const char table[]="0123456789ABCDEF";
    if (!cap) return;
    if (len>(cap-1)/2) len=(cap-1)/2;
    for (size_t i=0;i<len;i++) {
        out[2*i]=table[buf[i]>>4];
        out[2*i+1]=table[buf[i]&15];
    }
    out[2*len]=0;
}
static esp_err_t can_receive(void) {
    uint32_t trec,con;
    TRY(can_read(TREC,&trec));
    TRY(can_read(CON,&con));
    if (trec&(1U<<21)) {
        UPDATE(live.bus_off=true);
        return ESP_ERR_INVALID_STATE;
    }
    if ((int)((con>>21)&7)!=snapshot().mode) return ESP_ERR_INVALID_RESPONSE;
    for (unsigned i=0;i<4;i++) {
        uint32_t stat,obj[18];
        TRY(can_read(RX2+4,&stat));
        if (stat&8) {
            UPDATE(live.can_loss++);
            TRY(can_byte(RX2+4,0));
        }
        if (!(stat&1)) break;
        unsigned addr;
        TRY(can_address(RX2,&addr));
        TRY(can_spi(3,addr,obj,sizeof(obj)));
        TRY(can_byte(RX2+1,1)); /* advance read pointer */
        unsigned id=obj[0]&0x7ff;
        if (obj[1]&0x10) id=(id<<18)|((obj[0]>>11)&0x3ffff);
        unsigned n=dlc_size[obj[1]&15];
        if (!(obj[1]&0x80) && n>8) n=8;
        if (obj[1]&0x20) n=0;
        char text[168]={0};
        int prefix=snprintf(text,sizeof(text),"%s %s %X ",
            (obj[1]&0x20)?"RTR":((obj[1]&0x80)?((obj[1]&0x40)?"FD+BRS":"FD"):"CAN"),
            (obj[1]&0x10)?"EXT":"STD",id);
        hex_encode((const uint8_t *)&obj[2],n,text+prefix,sizeof(text)-prefix);
        UPDATE(live.can_rx++; memcpy(live.can_last,text,sizeof(text)));
    }
    return ESP_OK;
}
static esp_err_t can_send(unsigned id,bool fd,const uint8_t *data,unsigned len) {
    snapshot_t s=snapshot();
    if (!s.can_up || (s.mode!=LOOP && s.mode!=NORMAL)) return ESP_ERR_INVALID_STATE;
    if (id>0x1fffffff || (!fd && len>8)) return ESP_ERR_INVALID_ARG;
    unsigned dlc=0;
    while (dlc<16 && dlc_size[dlc]!=len) ++dlc;
    if (dlc==16) return ESP_ERR_INVALID_SIZE;
    uint32_t stat,obj[18]={0};
    TRY(can_read(TX1+4,&stat));
    if (!(stat&1)) return ESP_ERR_INVALID_STATE;
    unsigned addr;
    TRY(can_address(TX1,&addr));
    bool ext=id>0x7ff;
    obj[0]=ext ? ((id>>18)|((id&0x3ffff)<<11)) : id;
    obj[1]=dlc|(ext?0x10:0)|(fd?0xc0:0);
    memcpy(&obj[2],data,len);
    TRY(can_spi(2,addr,obj,sizeof(obj)));
    TRY(can_byte(TX1+4,0)); /* clear prior TXATIF */
    TRY(can_byte(TX1+1,3)); /* UINC + TXREQ */
    for (int i=0;i<12;i++) {
        vTaskDelay(TICKS(1));
        uint32_t cfg;
        TRY(can_read(TX1,&cfg));
        TRY(can_read(TX1+4,&stat));
        if (stat&0xf0) return ESP_FAIL;
        if (!(cfg&0x200) && (stat&4)) {
            UPDATE(live.can_tx++);
            return ESP_OK;
        }
    }
    return ESP_ERR_TIMEOUT;
}
static void can_fault(void) {
    if (can_dev) (void)can_byte(CON+3,CONFIG|0x08);
    UPDATE(live.can_errors++; live.can_up=false; live.mode=CONFIG);
}

/* microSD on the separate SPI3 host. Mount and log only on explicit request. */
static esp_err_t sd_command(const char *op,char *out,size_t cap) {
    if (!strcmp(op,"mount")) {
        if (card) return ESP_ERR_INVALID_STATE;
        if (!sd_bus) {
            spi_bus_config_t b={.mosi_io_num=11,.miso_io_num=12,.sclk_io_num=10,
                                .quadwp_io_num=-1,.quadhd_io_num=-1,.max_transfer_sz=4096};
            TRY(spi_bus_initialize(SPI3_HOST,&b,SPI_DMA_CH_AUTO));
            sd_bus=true;
        }
        sdmmc_host_t host=SDSPI_HOST_DEFAULT();
        host.slot=SPI3_HOST;
        host.max_freq_khz=4000;
        sdspi_device_config_t cfg=SDSPI_DEVICE_CONFIG_DEFAULT();
        cfg.host_id=SPI3_HOST;
        cfg.gpio_cs=9;
        esp_vfs_fat_sdmmc_mount_config_t mount={.format_if_mount_failed=false,.max_files=2};
        TRY(esp_vfs_fat_sdspi_mount("/sd",&host,&cfg,&mount,&card));
        UPDATE(live.sd=true);
    } else if (!strcmp(op,"unmount")) {
        if (!card) return ESP_ERR_INVALID_STATE;
        TRY(esp_vfs_fat_sdcard_unmount("/sd",card));
        card=NULL;
        UPDATE(live.sd=false);
        return ESP_OK;
    } else if (!strcmp(op,"log")) {
        if (!card) return ESP_ERR_INVALID_STATE;
        char json[1536];
        field_json(json,sizeof(json));
        FILE *f=fopen("/sd/NODE1.LOG","a");
        if (!f) return ESP_FAIL;
        bool failed=fprintf(f,"%s\n",json)<0;
        if (fclose(f)!=0 || failed) return ESP_FAIL;
        return ESP_OK;
    } else if (strcmp(op,"info")) return ESP_ERR_INVALID_ARG;
    if (!card) return ESP_ERR_INVALID_STATE;
    snprintf(out,cap,"OK SD %llu MiB",((unsigned long long)card->csd.capacity*card->csd.sector_size)>>20);
    return ESP_OK;
}

static void sampler(void *arg) {
    (void)arg;
    uint32_t last_rtc=0,last_io=0;
    for (;;) {
        uint32_t now=now_ms();
        UPDATE(live.worker_ms=now);
        adc_step(now);
        if (now-last_rtc>=1000 && xSemaphoreTake(rtc_lock,0)) {
            if (rtc_read()!=ESP_OK) { UPDATE(live.rtc_ok=false); }
            last_rtc=now;
            xSemaphoreGive(rtc_lock);
        }
        if (now-last_io>=250) {
            uint16_t value;
            (void)field_io_read(&value);
            last_io=now;
        }
        snapshot_t s=snapshot();
        for (int p=0;p<PORT_COUNT;p++) {
            if (s.port[p].up && xSemaphoreTake(port_lock[p],0)) {
                if (drain_serial(p)!=ESP_OK) {
                    UPDATE(live.port[p].errors++; if (p>=2) live.port[p].up=false);
                }
                xSemaphoreGive(port_lock[p]);
            }
        }
        if (s.can_up && xSemaphoreTake(can_lock,0)) {
            if (snapshot().can_up && can_receive()!=ESP_OK) can_fault();
            xSemaphoreGive(can_lock);
        }
        vTaskDelay(TICKS(10));
    }
}
esp_err_t field_init(void) {
    if (gpio_up) return ESP_ERR_INVALID_STATE;
    gpio_config_t in={.pin_bit_mask=BIT64(DI1)|BIT64(DI2)|BIT64(SW_USER)|BIT64(8)|BIT64(16)|BIT64(47),
        .mode=GPIO_MODE_INPUT,.pull_up_en=GPIO_PULLUP_ENABLE};
    TRY(gpio_config(&in));
    const int pins[]={DO1,DO2,WDT_DONE,39,42,9,ETH_CS,CAN_CS};
    for (int i=0;i<8;i++) {
        TRY(gpio_set_level(pins[i],i>=5));
        TRY(gpio_set_direction(pins[i],GPIO_MODE_OUTPUT));
    }
    gpio_up=true;
    for (unsigned i=0;i<2;i++) {
        esp_timer_create_args_t t={.callback=low,.arg=(void *)(uintptr_t)i,.name="do_stop"};
        TRY(esp_timer_create(&t,&pulse[i]));
    }
    io_lock=xSemaphoreCreateMutex();
    rtc_lock=xSemaphoreCreateMutex();
    can_lock=xSemaphoreCreateMutex();
    if (!io_lock || !rtc_lock || !can_lock) return ESP_ERR_NO_MEM;
    for (int p=0;p<PORT_COUNT;p++) {
        port_lock[p]=xSemaphoreCreateMutex();
        if (!port_lock[p]) return ESP_ERR_NO_MEM;
    }
    spi_bus_config_t spi={.mosi_io_num=35,.miso_io_num=36,.sclk_io_num=48,
                          .quadwp_io_num=-1,.quadhd_io_num=-1,.max_transfer_sz=4096};
    TRY(spi_bus_initialize(SPI2_HOST,&spi,SPI_DMA_CH_AUTO));
    spi_device_interface_config_t dev={.clock_speed_hz=1000000,.mode=0,.spics_io_num=CAN_CS,.queue_size=1};
    TRY(spi_bus_add_device(SPI2_HOST,&dev,&can_dev));
    i2c_master_bus_config_t i2c={.i2c_port=I2C_NUM_0,.sda_io_num=17,.scl_io_num=18,
                                .clk_source=I2C_CLK_SRC_DEFAULT,.glitch_ignore_cnt=7};
    TRY(i2c_new_master_bus(&i2c,&bus));
    TRY(add_device(0x74,&tca));
    TRY(add_device(0x48,&ads));
    TRY(add_device(0x68,&rtc));
    TRY(add_device(0x4d,&sc));
    io_configured=tca_start()==ESP_OK;
    uint16_t state;
    (void)field_io_read(&state);
    bool bridge=sc_start()==ESP_OK;
    for (int p=0;p<PORT_COUNT;p++) {
        bool up=p<2 ? uart_start(p)==ESP_OK : bridge;
        UPDATE(live.port[p].up=up; live.port[p].baud=9600);
    }
    if (can_setup(LISTEN)!=ESP_OK) can_fault();
    if (xTaskCreate(sampler,"field_sample",5120,NULL,4,NULL)!=pdPASS) return ESP_ERR_NO_MEM;
    started=true;
    return ESP_OK;
}

static const char *mode_string(const snapshot_t *s) {
    if (!s->can_up) return s->bus_off?"bus-off":"off";
    if (s->mode==LISTEN) return "listen";
    if (s->mode==LOOP) return "loop";
    return "normal";
}
void field_json(char *out,size_t cap) {
    if (!out || !cap) return;
    snapshot_t s=snapshot();
    uint32_t now=now_ms();
    char ma[2][20],raw[2][16],date[32]="null",ports[420];
    size_t used=0;
    for (int i=0;i<2;i++) {
        if (s.sampled[i] && now-s.sampled[i]<500) {
            snprintf(ma[i],sizeof(ma[i]),"%.4f",s.adc[i]/960.0);
            snprintf(raw[i],sizeof(raw[i]),"%d",s.adc[i]);
        } else {
            strcpy(ma[i],"null");
            strcpy(raw[i],"null");
        }
    }
    if (s.rtc_ok && now-s.rtc_ms<3000) snprintf(date,sizeof(date),"\"%s\"",s.utc);
    for (int p=0;p<PORT_COUNT && used<sizeof(ports);p++) {
        serial_info_t *v=&s.port[p];
        used+=snprintf(ports+used,sizeof(ports)-used,"%s[%u,%u,%u,%u,%u,%u]",
            p?",":"",v->up,v->baud,v->rx,v->tx,v->lost,v->errors);
    }
    int n=snprintf(out,cap,
        "{\"di1\":%u,\"di2\":%u,\"do1\":%u,\"do2\":%u,"
        "\"ai1_ma\":%s,\"ai2_ma\":%s,\"raw\":[%s,%s],\"rtc\":%s,"
        "\"tca\":%u,\"io\":%u,\"sd\":%u,\"wdt\":%u,\"worker\":%u,\"serial\":[%s],"
        "\"can\":\"%s\",\"can_rx\":%u,\"can_tx\":%u,\"can_loss\":%u,"
        "\"can_errors\":%u,\"can_last\":\"%s\"}",
        s.di&1,(s.di>>1)&1,s.dout&1,(s.dout>>1)&1,ma[0],ma[1],raw[0],raw[1],date,
        s.tca,s.io,s.sd,s.beats,started && now-s.worker_ms<500,ports,mode_string(&s),
        s.can_rx,s.can_tx,s.can_loss,s.can_errors,s.can_last);
    if (n<0 || (size_t)n>=cap) snprintf(out,cap,"{}");
}

static bool number(const char *str,int base,unsigned max,unsigned *n) {
    if (!*str || *str=='-' || *str=='+') return false;
    errno=0;
    char *end;
    unsigned long x=strtoul(str,&end,base);
    if (errno || *end || x>max) return false;
    *n=x;
    return true;
}
static int unhex(const char *str,uint8_t *bytes) {
    size_t len=strlen(str);
    if (!len || len>128 || (len&1)) return -1;
    for (unsigned i=0;i<len;i+=2) {
        char byte[]={str[i],str[i+1],0};
        unsigned x;
        if (!number(byte,16,255,&x)) return -1;
        bytes[i/2]=(uint8_t)x;
    }
    return (int)len/2;
}
static esp_err_t serial_command(int argc,char **argv,char *out,size_t cap) {
    if (argc<2) return ESP_ERR_INVALID_ARG;
    int p=port_num(argv[1]);
    if (p<0) return ESP_ERR_INVALID_ARG;
    if (!xSemaphoreTake(port_lock[p],TICKS(100))) return ESP_ERR_TIMEOUT;
    uint8_t buf[128];
    unsigned a,b,c,d;
    esp_err_t rc=ESP_ERR_INVALID_ARG;
    if (!snapshot().port[p].up) rc=ESP_ERR_INVALID_STATE;
    else if (argc==2 && !strcmp(argv[0],"rx")) {
        rc=drain_serial(p);
        if (rc==ESP_OK) {
            ring_t *q=&rings[p];
            unsigned n=0;
            while (q->len && n<sizeof(buf) && 5+2*n<cap) {
                buf[n++]=q->buf[q->head];
                q->head=(q->head+1)%RX_SIZE;
                --q->len;
            }
            if (n) {
                snprintf(out,cap,"OK ");
                hex_encode(buf,n,out+3,cap-3);
            } else snprintf(out,cap,"OK empty");
        }
    } else if (argc==3 && !strcmp(argv[0],"send")) {
        int n=unhex(argv[2],buf);
        if (n>0) rc=send_bytes(p,buf,n);
    } else if (argc==3 && !strcmp(argv[0],"baud") && number(argv[2],10,115200,&a)) {
        rc=serial_baud(p,a);
    } else if (argc==6 && !strcmp(argv[0],"mb") &&
               number(argv[2],10,247,&a) && number(argv[3],10,4,&b) &&
               number(argv[4],10,65535,&c) && number(argv[5],10,32,&d)) {
        rc=modbus_read(p,a,b,c,d,out,cap);
    }
    if (rc!=ESP_OK && rc!=ESP_ERR_INVALID_ARG) { UPDATE(live.port[p].errors++); }
    xSemaphoreGive(port_lock[p]);
    return rc;
}
static esp_err_t can_command(int argc,char **argv) {
    if (!xSemaphoreTake(can_lock,TICKS(100))) return ESP_ERR_TIMEOUT;
    esp_err_t rc=ESP_ERR_INVALID_ARG;
    if (argc==2) {
        int mode=!strcmp(argv[1],"listen") ? LISTEN : !strcmp(argv[1],"loop") ? LOOP :
                 !strcmp(argv[1],"normal") ? NORMAL : !strcmp(argv[1],"off") ? CONFIG : -1;
        if (mode>=0) {
            rc=can_setup(mode);
            if (rc!=ESP_OK) can_fault();
        }
    } else if (argc==4 && (!strcmp(argv[1],"tx") || !strcmp(argv[1],"fd"))) {
        unsigned id;
        uint8_t frame[64];
        int len=unhex(argv[3],frame);
        if (len>0 && number(argv[2],16,0x1fffffff,&id)) {
            rc=can_send(id,!strcmp(argv[1],"fd"),frame,len);
            if (rc!=ESP_OK && rc!=ESP_ERR_INVALID_SIZE && rc!=ESP_ERR_INVALID_ARG &&
                snapshot().mode!=LISTEN) can_fault();
        }
    }
    xSemaphoreGive(can_lock);
    return rc;
}
bool field_cmd(const char *line,char *out,size_t cap) {
    if (!line || strncmp(line,"field",5) || (line[5] && !isspace((unsigned char)line[5]))) return false;
    if (!out || !cap) return true;
    out[0]=0;
    char copy[256],*argv[7],*save=NULL;
    if (strlen(line)>=sizeof(copy)) {
        snprintf(out,cap,"ERR line too long");
        return true;
    }
    strcpy(copy,line+5);
    int argc=0;
    for (char *w=strtok_r(copy," \t\r\n",&save); w && argc<7; w=strtok_r(NULL," \t\r\n",&save))
        argv[argc++]=w;
    unsigned a,b;
    esp_err_t rc=ESP_ERR_INVALID_ARG;
    if (!argc || (argc==1 && !strcmp(argv[0],"help"))) {
        snprintf(out,cap,"field status | do off | do 1/2 10..2000(ms) | led 1..3 0/1 | "
            "baud 1/2/a/b RATE | rx PORT | send PORT HEX | mb 1/2 UNIT 3/4 ADDR COUNT | "
            "can listen/loop/normal/off | can tx/fd HEXID HEX | "
            "rtc YYYY-MM-DDThh:mm:ssZ | sd mount/info/log/unmount");
        return true;
    }
    if (argc==1 && !strcmp(argv[0],"status")) { field_json(out,cap); return true; }
    if (argc==2 && !strcmp(argv[0],"do") && !strcmp(argv[1],"off")) {
        safe_off();
        rc=ESP_OK;
    } else if (!started) rc=ESP_ERR_INVALID_STATE;
    else if (argc==3 && !strcmp(argv[0],"do") && number(argv[1],10,2,&a) && a &&
             number(argv[2],10,2000,&b)) rc=output_pulse(a-1,b);
    else if (argc==3 && !strcmp(argv[0],"led") && number(argv[1],10,3,&a) && a &&
             number(argv[2],10,1,&b)) rc=write_outputs(1U<<(a+10),b?0:0xffff);
    else if (argc==2 && !strcmp(argv[0],"rtc")) {
        if (!xSemaphoreTake(rtc_lock,TICKS(100))) rc=ESP_ERR_TIMEOUT;
        else {
            rc=rtc_write(argv[1]);
            xSemaphoreGive(rtc_lock);
        }
    } else if (argc==2 && !strcmp(argv[0],"sd")) rc=sd_command(argv[1],out,cap);
    else if (!strcmp(argv[0],"can")) rc=can_command(argc,argv);
    else rc=serial_command(argc,argv,out,cap);
    if (rc!=ESP_OK) snprintf(out,cap,"ERR %s",esp_err_to_name(rc));
    else if (!out[0]) snprintf(out,cap,"OK");
    return true;
}
