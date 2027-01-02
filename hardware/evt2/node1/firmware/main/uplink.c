/* Node-1, ESP-IDF 5.5.2. Keep GPIO pulse deadlines independent of USB traffic.
 * No raw modem responses, SIM/USB serials or APNs are exported or logged. */
#include "uplink.h"
#include "field.h"
#include <stdlib.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <stdatomic.h>
#include "driver/gpio.h"
#include "driver/spi_master.h"
#include "esp_eth.h"
#include "esp_eth_mac_spi.h"
#include "esp_eth_phy.h"
#include "esp_eth_netif_glue.h"
#include "esp_event.h"
#include "esp_mac.h"
#include "esp_netif.h"
#include "esp_timer.h"
#include "esp_intr_alloc.h"
#include "freertos/FreeRTOS.h"
#include "freertos/queue.h"
#include "freertos/task.h"
#include "usb/usb_host.h"

#if !CONFIG_USB_HOST_HUBS_SUPPORTED || !CONFIG_ETH_SPI_ETHERNET_W5500
#error "Enable the ESP-IDF external USB hub and SPI W5500 drivers"
#endif

enum {
    KEY = 1 << 0, RESET = 1 << 1, STATE_N = 1 << 2, SELECT = 1 << 3,
    VBUS = 1 << 4, OC_N = 1 << 5, MODEM_PORT = 2,
    ML_VID = 0x2ecc, ML_PID = 0x3012, AT_IFACE = 2,
    FRAME_MAX = 1536, APN_MAX = 63,
};
typedef enum {
    USB_ON, USB_OFF, USB_CLEAR, LTE_ON, LTE_OFF, LTE_RESET, SIM_NANO, SIM_ESIM,
    SET_ECM, DIAL, HANGUP, QUERY
} opcode_t;
typedef struct { opcode_t op; char apn[APN_MAX+1]; } command_t;
typedef struct {
    bool io, powered, esim, vbus, fault;
    const char *result;
} power_state_t;
typedef struct {
    bool usb, at, ecm, dialed, mac_from_usb, reboot;
    uint8_t count;
    uint16_t vid[4], pid[4]; /* 0 = root hub, 1 = USB-A, 2 = LTE, 3 = extension */
    int csq, reg;
    const char *sim, *result;
    uint32_t rx, tx, drops;
    esp_ip4_addr_t ip;
} link_state_t;
typedef struct {
    bool ready, link;
    esp_ip4_addr_t ip;
    esp_err_t err;
} lan_state_t;
static portMUX_TYPE state_lock = portMUX_INITIALIZER_UNLOCKED;
static power_state_t power = {.result="init"};
static link_state_t link_view = {.reg=-1, .csq=-1, .sim="unknown", .result="init"};
static lan_state_t lan = {.err=ESP_ERR_INVALID_STATE};
static QueueHandle_t power_q, cmd_q, frame_q;
static TaskHandle_t power_task;
static usb_host_client_handle_t client;
static esp_netif_t *lan_if, *cell_if;
static atomic_bool net_active, lan_link;
static int64_t ms_now(void) { return esp_timer_get_time() / 1000; }

void uplink_json(char *out, size_t cap)
{
    if (!out || !cap) return;
    portENTER_CRITICAL(&state_lock);
    power_state_t p = power;
    link_state_t l = link_view;
    lan_state_t w = lan;
    portEXIT_CRITICAL(&state_lock);
    int n = snprintf(out, cap,
        "{\"eth\":{\"ready\":%u,\"link\":%u,\"ip\":\"" IPSTR "\",\"error\":%d},"
        "\"usb\":{\"host\":%u,\"hub\":%u,\"devices\":%u,\"io\":%u,\"vbus\":%u,\"oc_latched\":%u,"
        "\"ports\":[\"%04x:%04x\",\"%04x:%04x\",\"%04x:%04x\"]},"
        "\"lte\":{\"power\":%u,\"slot\":\"%s\",\"power_state\":\"%s\",\"at\":%u,\"ecm\":%u,"
        "\"modem_mac\":%u,\"restart_needed\":%u,\"cpin\":\"%s\",\"reg\":%d,\"csq\":%d,"
        "\"dialed\":%u,\"ip\":\"" IPSTR "\",\"state\":\"%s\",\"rx\":%lu,\"tx\":%lu,\"drops\":%lu}}",
        w.ready, w.link, IP2STR(&w.ip), w.err,
        l.usb, !!l.vid[0], l.count, p.io, p.vbus, p.fault,
        l.vid[1], l.pid[1], l.vid[2], l.pid[2], l.vid[3], l.pid[3],
        p.powered, p.esim ? "esim":"nano", p.result, l.at, l.ecm, l.mac_from_usb, l.reboot,
        l.sim, l.reg, l.csq, l.dialed, IP2STR(&l.ip), l.result,
        (unsigned long)l.rx, (unsigned long)l.tx, (unsigned long)l.drops);
    if (n < 0 || (size_t)n >= cap) snprintf(out, cap, "{}");
}

static bool valid_apn(const char *s)
{
    size_t n = strlen(s);
    if (!n || n > APN_MAX || s[0]=='-' || s[0]=='.' || s[n-1]=='-' || s[n-1]=='.') return false;
    for (size_t i=0; i<n; ++i) {
        char c=s[i];
        if (!((c>='0' && c<='9') || (c>='a' && c<='z') || (c>='A' && c<='Z') || c=='-' || c=='.')) return false;
        if (i && ((c=='.' && (s[i-1]=='.'||s[i-1]=='-')) || (c=='-'&&s[i-1]=='.'))) return false;
    }
    return true;
}

bool uplink_cmd(const char *line, char *out, size_t cap)
{
    if (!line || !out || !cap) return false;
    if (!strcmp(line,"net")) { uplink_json(out,cap); return true; }
    if (strncmp(line,"usb ",4) && strncmp(line,"lte ",4)) return false;
    static const struct { const char *text; opcode_t op; } actions[] = {
        {"usb on",USB_ON}, {"usb off",USB_OFF}, {"usb clear",USB_CLEAR},
        {"lte on",LTE_ON}, {"lte off",LTE_OFF}, {"lte reset",LTE_RESET},
        {"lte sim nano",SIM_NANO}, {"lte sim esim",SIM_ESIM}, {"lte mode ecm",SET_ECM},
        {"lte dial",DIAL}, {"lte hangup",HANGUP}, {"lte status",QUERY}
    };
    command_t c = {0};
    bool known = false;
    for (size_t i=0; i<sizeof(actions)/sizeof(actions[0]); ++i) {
        if (!strcmp(line,actions[i].text)) { c.op=actions[i].op; known=true; break; }
    }
    if (!strncmp(line,"lte dial ",9) && valid_apn(line+9)) {
        known=true;
        c.op=DIAL;
        memcpy(c.apn,line+9,strlen(line+9)+1);
    }
    QueueHandle_t q = c.op<=SIM_ESIM ? power_q : cmd_q;
    portENTER_CRITICAL(&state_lock);
    bool usb_online=link_view.usb;
    portEXIT_CRITICAL(&state_lock);
    if (known && !usb_online && (c.op==USB_ON || c.op>=SET_ECM)) {
        snprintf(out,cap,"{\"queued\":false,\"result\":\"usb_unavailable\"}");
        return true;
    }
    bool queued = known && q && xQueueSend(q,&c,0)==pdTRUE;
    snprintf(out,cap,"{\"queued\":%s,\"result\":\"%s\"}",queued?"true":"false",
             queued?"check_net":(!known?"bad_command":"busy_or_unavailable"));
    return true;
}

/* The periodic wakeup remains available even if the application loop stalls. */
void uplink_poll(void)
{
    if (power_task) xTaskNotifyGive(power_task);
}

static void control_task(void *unused)
{
    power_state_t p = {.result="idle"};
    int64_t boot=ms_now(), release=0, ready=boot+500, off_since=0;
    uint16_t pulse=0;
    bool shutdown_pending=false, need_off=false;
    for (;;) {
        uint16_t bits=0;
        int64_t now=ms_now();
        p.io = field_io_read(&bits)==ESP_OK;
        if (p.io) {
            p.powered = !(bits & STATE_N);
            p.vbus = !!(bits & VBUS);
            p.esim = !!(bits & SELECT);
            if (p.powered || pulse) off_since=0;
            else if (!off_since) off_since=now;
            if (shutdown_pending && !p.powered && !pulse) {
                shutdown_pending=false; p.result="off";
            }
            if (!(bits & OC_N)) { p.fault=true; need_off=true; }
        } else {
            need_off=true;
            off_since=0;
            p.result="io_error";
        }
        if (need_off) {
            if (field_io_write(VBUS,0)==ESP_OK) { need_off=false; p.vbus=false; }
        }
        if (pulse && now>=release && field_io_write(pulse,0)==ESP_OK) {
            pulse=0;
            ready=now+1500;
            p.result=shutdown_pending ? "stopping":"released";
        }
        command_t c;
        if (xQueueReceive(power_q,&c,0)==pdTRUE) {
            if (c.op==USB_OFF) {
                need_off=true; p.result="usb_off";
            } else if (!p.io) {
                p.result="io_error";
            } else if (c.op==USB_CLEAR) {
                if (!p.vbus && (bits & OC_N)) { p.fault=false; p.result="oc_cleared"; }
                else p.result="switch_off_first";
            } else if (c.op==USB_ON) {
                if (p.fault || need_off) p.result="oc_or_off_pending";
                else if (field_io_write(VBUS,VBUS)==ESP_OK) p.result="usb_on";
                else p.result="io_error";
            } else if (pulse || now<ready) {
                p.result="pulse_busy";
            } else if (c.op==SIM_NANO || c.op==SIM_ESIM) {
                if (p.powered || !off_since || now-off_since<3000) p.result="wait_modem_off";
                else if (field_io_write(SELECT,c.op==SIM_ESIM?SELECT:0)==ESP_OK) {
                    ready=now+500; p.result="slot_selected";
                } else p.result="io_error";
            } else if ((c.op==LTE_ON && p.powered) || (c.op!=LTE_ON && !p.powered)) {
                p.result=p.powered?"already_on":"already_off";
            } else {
                uint16_t mask=c.op==LTE_RESET ? RESET:KEY;
                if (field_io_write(mask,mask)==ESP_OK) {
                    pulse=mask;
                    shutdown_pending=c.op==LTE_OFF;
                    release=ms_now()+(c.op==LTE_ON?2500:c.op==LTE_OFF?3750:350);
                    p.result=c.op==LTE_ON?"starting":c.op==LTE_OFF?"stopping":"resetting";
                } else p.result="io_error";
            }
        }
        portENTER_CRITICAL(&state_lock);
        power=p;
        portEXIT_CRITICAL(&state_lock);
        ulTaskNotifyTake(pdTRUE,pdMS_TO_TICKS(20)+1);
    }
}

/* W5500 uses MACRAW mode. The field driver owns the SPI bus and its GPIO mux. */
static void ethernet_event(void *arg, esp_event_base_t base, int32_t id, void *data)
{
    if (id==ETHERNET_EVENT_CONNECTED) atomic_store(&lan_link,true);
    if (id==ETHERNET_EVENT_DISCONNECTED || id==ETHERNET_EVENT_STOP) atomic_store(&lan_link,false);
}

static esp_err_t start_w5500(void)
{
    esp_err_t err=gpio_install_isr_service(0);
    if (err!=ESP_OK && err!=ESP_ERR_INVALID_STATE) return err;
    spi_device_interface_config_t spi = {
        .clock_speed_hz=10*1000*1000, .mode=0, .spics_io_num=GPIO_NUM_13, .queue_size=8,
    };
    eth_w5500_config_t chip = ETH_W5500_DEFAULT_CONFIG(SPI2_HOST,&spi);
    chip.int_gpio_num=GPIO_NUM_14;
    eth_mac_config_t mac_config=ETH_MAC_DEFAULT_CONFIG();
    eth_phy_config_t phy_config=ETH_PHY_DEFAULT_CONFIG();
    phy_config.reset_gpio_num=GPIO_NUM_1;
    esp_eth_mac_t *mac=esp_eth_mac_new_w5500(&chip,&mac_config);
    esp_eth_phy_t *phy=esp_eth_phy_new_w5500(&phy_config);
    err=ESP_ERR_NO_MEM;
    if (!mac || !phy) goto fail;
    esp_eth_config_t config=ETH_DEFAULT_CONFIG(mac,phy);
    esp_eth_handle_t handle=NULL;
    err=esp_eth_driver_install(&config,&handle);
    if (err!=ESP_OK) goto fail;
    uint8_t addr[6];
    if ((err=esp_read_mac(addr,ESP_MAC_ETH))!=ESP_OK ||
        (err=esp_eth_ioctl(handle,ETH_CMD_S_MAC_ADDR,addr))!=ESP_OK) goto uninstall;
    esp_netif_inherent_config_t base=ESP_NETIF_INHERENT_DEFAULT_ETH();
    base.route_prio=110;
    esp_netif_config_t cfg=ESP_NETIF_DEFAULT_ETH();
    cfg.base=&base;
    lan_if=esp_netif_new(&cfg);
    esp_eth_netif_glue_handle_t glue=lan_if ? esp_eth_new_netif_glue(handle):NULL;
    if (!glue) { err=ESP_ERR_NO_MEM; goto net_cleanup; }
    err=esp_netif_attach(lan_if,glue);
    if (err==ESP_OK) err=esp_event_handler_register(ETH_EVENT,ESP_EVENT_ANY_ID,ethernet_event,NULL);
    if (err==ESP_OK) err=esp_eth_start(handle);
    if (err==ESP_OK) return ESP_OK;
    esp_eth_del_netif_glue(glue);
net_cleanup:
    if (lan_if) { esp_netif_destroy(lan_if); lan_if=NULL; }
uninstall:
    esp_eth_driver_uninstall(handle);
fail:
    if (mac) mac->del(mac);
    if (phy) phy->del(phy);
    return err;
}

/* All host calls and callback-owned objects below are serialized in host_task.
 * An Ethernet TX frame is copied once into a bounded queue from tcpip_thread. */
typedef struct { size_t len; uint8_t data[]; } frame_t;
typedef struct { uint8_t iface, alt, in, out; } pipe_pair_t;
enum { AT_RX, AT_TX, ECM_RX, ECM_TX, CONTROL, NUM_XFERS };
typedef enum { C_NONE, C_MAC, C_ALT, C_FILTER } control_op_t;
typedef enum { A_IDLE, A_PING, A_ECHO, A_PIN, A_REG, A_SIGNAL, A_MODE, A_SET,
               A_APN, A_START, A_CHECK, A_STOP } at_op_t;
typedef struct {
    usb_device_handle_t dev;
    pipe_pair_t at, data;
    uint8_t ctrl_if, mac_index, mac[6];
    bool have_ecm, at_claimed, data_claimed, closing, cancel_sent;
    usb_transfer_t *xfer[NUM_XFERS];
    bool busy[NUM_XFERS];
    control_op_t ctrl;
    at_op_t op;
    int64_t deadline, next_probe, dial_deadline;
    char line[192];
    size_t used;
    bool overflow, dialing;
} modem_t;
static modem_t m;
static link_state_t view = {.reg=-1, .csq=-1, .sim="unknown", .result="no_modem"};
static usb_device_handle_t slots[4];
static uint8_t addresses[4];
static bool cell_started;

static esp_err_t ethernet_tx(void *ctx, void *buf, size_t len)
{
    if (!atomic_load(&net_active) || len<14 || len>FRAME_MAX) return ESP_ERR_INVALID_STATE;
    frame_t *packet=malloc(sizeof(frame_t)+len);
    if (!packet) return ESP_ERR_NO_MEM;
    packet->len=len;
    memcpy(packet->data,buf,len);
    if (xQueueSend(frame_q,&packet,0)!=pdTRUE) { free(packet); return ESP_ERR_NO_MEM; }
    usb_host_client_unblock(client);
    return ESP_OK;
}

static void ethernet_free(void *ctx, void *buf) { free(buf); }

static esp_err_t cell_interface(void)
{
    esp_netif_inherent_config_t base=ESP_NETIF_INHERENT_DEFAULT_ETH();
    base.if_key="LTE_ECM";
    base.if_desc="lte";
    base.route_prio=20;
    esp_netif_driver_ifconfig_t driver={.handle=&m,.transmit=ethernet_tx,.driver_free_rx_buffer=ethernet_free};
    esp_netif_config_t cfg=ESP_NETIF_DEFAULT_ETH();
    cfg.base=&base;
    cfg.driver=&driver;
    cell_if=esp_netif_new(&cfg);
    return cell_if ? ESP_OK : ESP_ERR_NO_MEM;
}

static void set_carrier(bool up)
{
    frame_t *f;
    if (up==atomic_load(&net_active)) return;
    if (up) {
        if (!cell_if || !view.ecm) return;
        if (esp_netif_set_mac(cell_if,m.mac)!=ESP_OK) { view.result="ecm_mac_error"; return; }
        if (!cell_started) {
            esp_netif_action_start(cell_if,NULL,0,NULL);
            cell_started=true;
        }
        atomic_store(&net_active,true);
        esp_netif_action_connected(cell_if,NULL,0,NULL);
    } else {
        atomic_store(&net_active,false);
        esp_netif_action_disconnected(cell_if,NULL,0,NULL);
        view.ip.addr=0;
        while (xQueueReceive(frame_q,&f,0)) free(f);
    }
}

/* Walk bInterfaceNumber/bAlternateSetting, not Linux tty indices. Reject malformed
 * lengths and missing endpoint pairs before claiming any interface. */
static bool describe(const usb_config_desc_t *cfg)
{
    const uint8_t *raw=(const uint8_t *)cfg;
    size_t total=cfg->wTotalLength;
    pipe_pair_t *pair=NULL;
    bool in_control=false;
    int union_data=-1;
    for (size_t off=0; off+2<=total; ) {
        const uint8_t *d=raw+off;
        unsigned size=d[0];
        if (size<2 || off+size>total) return false;
        if (d[1]==4 && size>=9) {
            pair=NULL;
            in_control=d[5]==2 && d[6]==6;
            if (in_control) { m.have_ecm=true; m.ctrl_if=d[2]; }
            if (d[2]==AT_IFACE && d[5]==0xff && d[3]==0) pair=&m.at;
            if (d[5]==0x0a && d[4]>=2 && (union_data<0 || union_data==d[2])) pair=&m.data;
            if (pair) *pair=(pipe_pair_t){.iface=d[2],.alt=d[3]};
        } else if (d[1]==0x24 && in_control && size>=5) {
            if (d[2]==0x0f) m.mac_index=d[3]; /* CDC Ethernet functional descriptor */
            if (d[2]==0x06 && d[3]==m.ctrl_if) union_data=d[4];
        } else if (pair && d[1]==5 && size>=7 && (d[3]&3)==2) {
            if (d[2]&0x80) pair->in=d[2]; else pair->out=d[2];
        }
        off+=size;
    }
    m.have_ecm=m.have_ecm && m.data.in && m.data.out &&
               (union_data<0 || m.data.iface==union_data);
    return m.at.in && m.at.out;
}

static void transfer_done(usb_transfer_t *t);
static bool submit(int id, uint8_t ep, int n)
{
    usb_transfer_t *t=m.xfer[id];
    if (!t || m.busy[id] || m.closing || n<0 || n>(int)t->data_buffer_size) return false;
    t->device_handle=m.dev;
    t->bEndpointAddress=ep;
    t->callback=transfer_done;
    t->context=(void *)(uintptr_t)id;
    t->flags=id==ECM_TX ? USB_TRANSFER_FLAG_ZERO_PACK : 0;
    t->num_bytes=n;
    esp_err_t err=id==CONTROL ? usb_host_transfer_submit_control(client,t):usb_host_transfer_submit(t);
    m.busy[id]=err==ESP_OK;
    return m.busy[id];
}

static void setup_ecm(control_op_t op)
{
    usb_setup_packet_t *s=(usb_setup_packet_t *)m.xfer[CONTROL]->data_buffer;
    m.ctrl=op;
    if (op==C_MAC) {
        USB_SETUP_PACKET_INIT_GET_STR_DESC(s,m.mac_index,0x0409,64);
    } else if (op==C_ALT) {
        USB_SETUP_PACKET_INIT_SET_INTERFACE(s,m.data.iface,m.data.alt);
    } else {
        /* CDC SET_ETHERNET_PACKET_FILTER: directed + multicast + broadcast. */
        s->bmRequestType=0x21; s->bRequest=0x43; s->wValue=0x0e;
        s->wIndex=m.ctrl_if; s->wLength=0;
    }
    if (!submit(CONTROL,0,USB_SETUP_PACKET_SIZE+s->wLength)) {
        m.ctrl=C_NONE; view.result="control_submit_error";
    }
}

static bool read_mac_string(const usb_transfer_t *t)
{
    const uint8_t *s=t->data_buffer+USB_SETUP_PACKET_SIZE;
    if (t->actual_num_bytes<USB_SETUP_PACKET_SIZE+26 || s[1]!=3 || s[0]<26) return false;
    uint8_t mac[6]={0}, any=0;
    for (int i=0;i<12;i++) {
        uint8_t c=s[2+2*i];
        int x=(c>='0' && c<='9') ? c-'0' :
              (c>='A' && c<='F') ? c-'A'+10 :
              (c>='a' && c<='f') ? c-'a'+10 : -1;
        if (x<0 || s[3+2*i]) return false;
        mac[i/2]=(mac[i/2]<<4)|x;
        any|=x;
    }
    if ((mac[0]&1) || !any) return false;
    memcpy(m.mac,mac,6);
    return true;
}

static void finish_control(usb_transfer_t *t, bool ok)
{
    control_op_t op=m.ctrl;
    m.ctrl=C_NONE;
    if (op==C_MAC) {
        view.mac_from_usb=ok && read_mac_string(t);
        setup_ecm(m.data.alt ? C_ALT:C_FILTER);
    } else if (op==C_ALT) {
        if (ok) setup_ecm(C_FILTER);
        else view.result="ecm_alt_error";
    } else if (op==C_FILTER) {
        /* Some ECM firmware has a fixed packet filter and stalls this request. */
        if (!ok && t->status!=USB_TRANSFER_STATUS_STALL) { view.result="ecm_filter_error"; return; }
        view.ecm=submit(ECM_RX,m.data.in,FRAME_MAX);
        if (!view.ecm) view.result="ecm_rx_error";
        else if (view.dialed) set_carrier(true);
    }
}

static bool at_send(at_op_t op, const char *cmd)
{
    if (!m.at_claimed || m.busy[AT_TX] || m.closing || m.op!=A_IDLE) return false;
    usb_transfer_t *t=m.xfer[AT_TX];
    int n=snprintf((char *)t->data_buffer,t->data_buffer_size,"%s\r",cmd);
    if (n<=0 || n>=(int)t->data_buffer_size || !submit(AT_TX,m.at.out,n)) return false;
    m.op=op;
    m.deadline=ms_now()+(op==A_START || op==A_STOP ? 20000:4000);
    return true;
}

static void probe_status(void)
{
    if (!at_send(A_PING,"AT")) view.result="at_not_ready";
}

static void handle_line(const char *s)
{
    int a,b;
    if (!strcmp(s,"OK")) {
        at_op_t prev=m.op;
        m.op=A_IDLE;
        view.at=true;
        switch (prev) {
        case A_PING: at_send(A_ECHO,"ATE0"); break;
        case A_ECHO: at_send(A_PIN,"AT+CPIN?"); break;
        case A_PIN: at_send(A_REG,"AT+CEREG?"); break;
        case A_REG: at_send(A_SIGNAL,"AT+CSQ"); break;
        case A_SIGNAL: at_send(A_MODE,"AT+MDIALUPCFG=\"mode\""); break;
        case A_MODE:
            if (!m.have_ecm && !view.reboot) view.result="needs_ecm_mode";
            else if (view.ecm && !view.reboot && !m.dialing && !view.dialed) view.result="ready";
            if (view.ecm && !view.reboot) at_send(A_CHECK,"AT+MDIALUP?");
            break;
        case A_SET: view.reboot=true; view.result="power_cycle_required"; break;
        case A_APN:
            if (!at_send(A_START,"AT+MDIALUP=1,1")) { view.result="dial_not_sent"; m.dialing=false; }
            break;
        case A_STOP:
            m.dialing=false; view.dialed=false; set_carrier(false); view.result="disconnected";
            break;
        default: break;
        }
        return;
    }
    if (!strcmp(s,"ERROR") || !strcmp(s,"NO CARRIER") || !strncmp(s,"+CME ERROR",10)) {
        if (m.op==A_PIN) view.sim="not_ready";
        if (m.op==A_START || m.op==A_APN) m.dialing=false;
        if (!strcmp(s,"NO CARRIER")) { view.dialed=false; set_carrier(false); }
        if (m.op!=A_CHECK) view.result="at_error";
        m.op=A_IDLE;
    } else if (!strncmp(s,"+CPIN:",6)) {
        const char *value=s+6;
        while (*value==' ') value++;
        view.sim=!strcmp(value,"READY")?"ready":strstr(value,"PIN REQUIRED")||strstr(value,"SIM PIN")?"locked":"not_ready";
    } else if (sscanf(s,"+CSQ: %d",&a)==1) {
        view.csq=(a>=0 && a<=31) ? a:-1;
    } else if (sscanf(s,"+CEREG: %d,%d",&a,&b)==2) {
        view.reg=b;
    } else if (sscanf(s,"+CEREG: %d",&a)==1) {
        view.reg=a;
    } else if (sscanf(s,"+MDIALUP: %d,%d",&a,&b)==2 && a==1 && (b==0 || b==1)) {
        view.dialed=(b==1);
        if (view.dialed) { m.dialing=false; view.result="dialed"; }
        else if (!m.dialing) view.result="disconnected";
        set_carrier(view.dialed);
    }
}

static void parse_serial(const uint8_t *bytes, size_t len)
{
    for (size_t i=0;i<len;i++) {
        uint8_t c=bytes[i];
        if (c=='\r' || c=='\n') {
            if (m.used && !m.overflow) { m.line[m.used]=0; handle_line(m.line); }
            m.used=0; m.overflow=false;
        } else if (c>=32 && c<=126 && m.used<sizeof(m.line)-1) {
            m.line[m.used++]=(char)c;
        } else m.overflow=true;
    }
}

static void transfer_done(usb_transfer_t *t)
{
    int id=(int)(uintptr_t)t->context;
    m.busy[id]=false;
    if (m.closing) return;
    bool ok=t->status==USB_TRANSFER_STATUS_COMPLETED;
    if (id==CONTROL) { finish_control(t,ok); return; }
    if (!ok) { view.result="bulk_error"; m.closing=true; return; }
    if (id==AT_RX) {
        parse_serial(t->data_buffer,t->actual_num_bytes);
        if (!submit(AT_RX,m.at.in,64)) m.closing=true;
    } else if (id==ECM_RX) {
        size_t len=t->actual_num_bytes;
        if (len>=14 && len<=FRAME_MAX && atomic_load(&net_active)) {
            uint8_t *frame=malloc(len);
            if (frame) {
                memcpy(frame,t->data_buffer,len);
                /* The IDF 5.5 Ethernet netstack takes ownership, even on an input drop. */
                esp_netif_receive(cell_if,frame,len,NULL);
                view.rx++;
            } else view.drops++;
        }
        if (!submit(ECM_RX,m.data.in,FRAME_MAX)) m.closing=true;
    } else if (id==ECM_TX) view.tx++;
}

static void modem_open(usb_device_handle_t dev)
{
    const usb_config_desc_t *cfg=NULL;
    m=(modem_t){.dev=dev};
    view.reg=-1; view.csq=-1; view.sim="unknown";
    view.result="binding";
    if (usb_host_get_active_config_descriptor(dev,&cfg)!=ESP_OK || !cfg || !describe(cfg)) {
        view.result="missing_at_interface";
        return;
    }
    const size_t sizes[NUM_XFERS]={64,128,FRAME_MAX,FRAME_MAX,USB_SETUP_PACKET_SIZE+64};
    for (int i=0;i<NUM_XFERS;i++) {
        if (usb_host_transfer_alloc(sizes[i],0,&m.xfer[i])!=ESP_OK) {
            view.result="usb_no_memory";
            m.closing=true;
            return;
        }
    }
    m.at_claimed=usb_host_interface_claim(client,dev,m.at.iface,m.at.alt)==ESP_OK;
    if (!m.at_claimed || !submit(AT_RX,m.at.in,64)) {
        view.result="at_claim_error";
        m.closing=true;
        return;
    }
    m.next_probe=ms_now()+600;
    if (m.have_ecm && cell_if) {
        m.data_claimed=usb_host_interface_claim(client,dev,m.data.iface,m.data.alt)==ESP_OK;
        if (!m.data_claimed) { view.result="ecm_claim_error"; return; }
        /* Fallback if the device has no CDC iMACAddress. Keep LAN and LTE distinct. */
        if (esp_read_mac(m.mac,ESP_MAC_ETH)!=ESP_OK) { view.result="mac_error"; return; }
        m.mac[0]=(m.mac[0]|2)&0xfe;
        m.mac[5]^=0x80;
        setup_ecm(m.mac_index ? C_MAC : m.data.alt ? C_ALT:C_FILTER);
    }
}

static void modem_teardown(void)
{
    if (!m.cancel_sent) {
        m.cancel_sent=true;
        set_carrier(false);
        view.at=view.ecm=view.dialed=view.mac_from_usb=false;
        view.csq=-1; view.reg=-1; view.sim="unknown";
        for (int i=0;i<CONTROL;i++) {
            if (!m.busy[i]) continue;
            uint8_t ep=m.xfer[i]->bEndpointAddress;
            if (usb_host_endpoint_halt(m.dev,ep)==ESP_OK) usb_host_endpoint_flush(m.dev,ep);
        }
    }
    /* Leave the transfer alive until the library has returned its final callback. */
    for (int i=0;i<NUM_XFERS;i++) if (m.busy[i]) return;
    if (m.data_claimed) {
        if (usb_host_interface_release(client,m.dev,m.data.iface)!=ESP_OK) return;
        m.data_claimed=false;
    }
    if (m.at_claimed) {
        if (usb_host_interface_release(client,m.dev,m.at.iface)!=ESP_OK) return;
        m.at_claimed=false;
    }
    if (usb_host_device_close(client,m.dev)!=ESP_OK) return;
    for (int i=0;i<NUM_XFERS;i++) if (m.xfer[i]) usb_host_transfer_free(m.xfer[i]);
    slots[MODEM_PORT]=NULL;
    addresses[MODEM_PORT]=0;
    view.vid[MODEM_PORT]=view.pid[MODEM_PORT]=0;
    m=(modem_t){0};
}

static void attached(uint8_t address)
{
    for (int i=0; i<4; ++i) if (addresses[i]==address) return;
    usb_device_handle_t dev=NULL;
    const usb_device_desc_t *d=NULL;
    usb_device_info_t info;
    if (usb_host_device_open(client,address,&dev)!=ESP_OK) return;
    if (usb_host_get_device_descriptor(dev,&d)!=ESP_OK || !d ||
        usb_host_device_info(dev,&info)!=ESP_OK) goto ignore;
    unsigned port=info.parent.port_num;
    if (port>=4 || slots[port]) goto ignore;
    if (port==0) {
        /* The IDF hub driver consumes its own NEW_DEV and DEV_GONE events.
         * Observe the descriptor but never keep a reference on its behalf. */
        if (d->bDeviceClass==9) {
            addresses[0]=address;
            view.vid[0]=d->idVendor;
            view.pid[0]=d->idProduct;
        }
        goto ignore;
    }
    slots[port]=dev;
    addresses[port]=address;
    view.vid[port]=d->idVendor;
    view.pid[port]=d->idProduct;
    if (port==MODEM_PORT) {
        if (d->idVendor==ML_VID && d->idProduct==ML_PID) {
            view.reboot=false;
            modem_open(dev);
        } else view.result="unsupported_usb_id";
    }
    return;
ignore:
    usb_host_device_close(client,dev);
}

static void host_event(const usb_host_client_event_msg_t *event, void *arg)
{
    if (event->event==USB_HOST_CLIENT_EVENT_NEW_DEV) {
        attached(event->new_dev.address);
    } else if (event->event==USB_HOST_CLIENT_EVENT_DEV_GONE) {
        usb_device_handle_t gone=event->dev_gone.dev_hdl;
        for (int i=0;i<4;i++) {
            if (slots[i]!=gone) continue;
            if (gone==m.dev) {
                m.closing=true;
                view.result="detached";
            } else {
                usb_host_device_close(client,gone);
                slots[i]=NULL;
                addresses[i]=0;
                view.vid[i]=view.pid[i]=0;
            }
            break;
        }
    }
}

static void modem_command(const command_t *c)
{
    if (!m.at_claimed || m.closing) { view.result="no_at_port"; return; }
    if (m.op!=A_IDLE || m.busy[AT_TX]) { view.result="at_busy"; return; }
    if (c->op==QUERY) { probe_status(); return; }
    if (!view.at) { view.result="at_not_ready"; return; }
    if (c->op==HANGUP) {
        if (!at_send(A_STOP,"AT+MDIALUP=1,0")) view.result="hangup_error";
    } else if (view.dialed || m.dialing) {
        view.result="already_dialing_or_up";
    } else if (c->op==SET_ECM) {
        if (m.have_ecm) view.result="already_ecm";
        else if (!at_send(A_SET,"AT+MDIALUPCFG=\"mode\",1")) view.result="mode_error";
    } else if (c->op==DIAL) {
        if (!view.ecm || view.reboot) { view.result="need_ecm_then_restart"; return; }
        if (strcmp(view.sim,"ready") || (view.reg!=1 && view.reg!=5)) {
            view.result="check_sim_or_registration"; return;
        }
        if (c->apn[0]) {
            char cmd[112];
            snprintf(cmd,sizeof(cmd),"AT+CGDCONT=1,\"IPV4V6\",\"%s\"",c->apn);
            m.dialing=at_send(A_APN,cmd);
        } else {
            m.dialing=at_send(A_START,"AT+MDIALUP=1,1");
        }
        view.result=m.dialing?"dialing":"dial_error";
        m.dial_deadline=ms_now()+60000;
        m.next_probe=ms_now()+2000;
    }
}

static void modem_tick(int64_t now)
{
    if (m.closing) { modem_teardown(); return; }
    if (m.op!=A_IDLE && now>m.deadline) {
        if (m.op==A_PING) view.at=false;
        if (m.op==A_APN) m.dialing=false;
        m.op=A_IDLE;
        view.result="at_timeout";
    }
    if (m.dialing && now>m.dial_deadline) { m.dialing=false; view.result="dial_timeout"; }
    command_t cmd;
    if (xQueueReceive(cmd_q,&cmd,0)==pdTRUE) {
        modem_command(&cmd);
    } else if (m.at_claimed && m.op==A_IDLE && now>=m.next_probe) {
        if (m.dialing) at_send(A_CHECK,"AT+MDIALUP?");
        else probe_status();
        m.next_probe=now+(m.dialing?3000:view.at?15000:4000);
    }
    if (atomic_load(&net_active) && !m.busy[ECM_TX]) {
        frame_t *f;
        if (xQueueReceive(frame_q,&f,0)==pdTRUE) {
            memcpy(m.xfer[ECM_TX]->data_buffer,f->data,f->len);
            if (!submit(ECM_TX,m.data.out,(int)f->len)) view.drops++;
            free(f);
        }
    }
}

static esp_ip4_addr_t ipv4(esp_netif_t *dev)
{
    esp_netif_ip_info_t info={0};
    if (dev && esp_netif_is_netif_up(dev)) esp_netif_get_ip_info(dev,&info);
    return info.ip;
}

static void host_task(void *unused)
{
    int64_t snapshot=0,scan=0;
    for (;;) {
        if (client) {
            usb_host_client_handle_events(client,pdMS_TO_TICKS(10)+1);
            modem_tick(ms_now());
        } else vTaskDelay(pdMS_TO_TICKS(100));
        int64_t now=ms_now();
        if (client && now>=scan) {
            uint8_t list[8];
            int count=0;
            scan=now+2000;
            if (usb_host_device_addr_list_fill(sizeof(list),list,&count)==ESP_OK) {
                if (!memchr(list,addresses[0],count)) {
                    addresses[0]=0; view.vid[0]=view.pid[0]=0;
                }
                for (int i=0;i<count;i++) attached(list[i]);
            }
        }
        if (now<snapshot) continue;
        snapshot=now+200;
        bool up=atomic_load(&lan_link);
        esp_ip4_addr_t ip=ipv4(up ? lan_if:NULL);
        view.ip=ipv4(atomic_load(&net_active) ? cell_if:NULL);
        view.count=!!view.vid[0];
        for (int i=1;i<4;i++) if (slots[i]) view.count++;
        portENTER_CRITICAL(&state_lock);
        link_view=view;
        lan.link=up;
        lan.ip=ip;
        portEXIT_CRITICAL(&state_lock);
    }
}

static void usb_daemon(void *unused)
{
    for (;;) {
        uint32_t flags;
        if (usb_host_lib_handle_events(portMAX_DELAY,&flags)!=ESP_OK) vTaskDelay(pdMS_TO_TICKS(20));
    }
}

static esp_err_t start_usb(void)
{
    const usb_host_config_t config={.intr_flags=ESP_INTR_FLAG_LEVEL1};
    esp_err_t err=usb_host_install(&config);
    if (err!=ESP_OK) return err;
    const usb_host_client_config_t cfg={
        .is_synchronous=false, .max_num_event_msg=12,
        .async={.client_event_callback=host_event}
    };
    err=usb_host_client_register(&cfg,&client);
    if (err!=ESP_OK) return err;
    if (xTaskCreate(usb_daemon,"usb_events",4096,NULL,7,NULL)!=pdPASS) {
        usb_host_client_deregister(client);
        client=NULL;
        return ESP_ERR_NO_MEM;
    }
    view.usb=true;
    return ESP_OK;
}

esp_err_t uplink_init(void)
{
    if (power_q || cmd_q) return ESP_ERR_INVALID_STATE;
    power_q=xQueueCreate(5,sizeof(command_t));
    cmd_q=xQueueCreate(4,sizeof(command_t));
    frame_q=xQueueCreate(6,sizeof(frame_t *));
    if (!power_q || !cmd_q || !frame_q) return ESP_ERR_NO_MEM;
    if (xTaskCreate(control_task,"lte_power",3584,NULL,8,&power_task)!=pdPASS) return ESP_ERR_NO_MEM;
    esp_err_t eth=start_w5500();
    portENTER_CRITICAL(&state_lock);
    lan.err=eth;
    lan.ready=eth==ESP_OK;
    portEXIT_CRITICAL(&state_lock);
    esp_err_t ecm=cell_interface();
    esp_err_t usb=start_usb();
    if (usb!=ESP_OK) view.result="host_init_error";
    else if (ecm!=ESP_OK) view.result="ecm_netif_error";
    if (xTaskCreate(host_task,"usb_uplink",6144,NULL,6,NULL)!=pdPASS) return ESP_ERR_NO_MEM;
    /* Workers are available. Report individual driver failures in the snapshot
     * so a failed USB PHY never hides a working LAN, or vice versa. */
    return ESP_OK;
}
