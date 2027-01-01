"""Priority Network Failover Manager for RWC Industrial Node-1.

Priority order (strict):
  1. ``ETH``  — WCH CH182H 10/100M RMII RJ45 Ethernet (primary)
  2. ``WIFI`` — ESP32-S31 Wi-Fi 6 2.4 GHz STA (secondary)
  3. ``LTE``  — Onboard ML307C LTE Cat.1 PPP/AT with dual-SIM failover (tertiary)
                (Slot 0: onboard eSIM footprint <-> Slot 1: physical Nano-SIM via analog switch)

Includes:
  - Consecutive failure threshold & recovery hysteresis to prevent link flapping
  - Exponential reconnect backoff per interface
  - Deterministic AT-command driver for ML307C (CPIN, CSQ->dBm, CREG/CEREG, APN/PPP dial,
    clean CFUN=0 -> SIM_SEL GPIO toggle -> CFUN=1 dual-SIM switch)
"""

from ._hal import MockPin, make_pin, sleep_ms, ticks_diff, ticks_ms

LINK_ETH = "ETH"
LINK_WIFI = "WIFI"
LINK_LTE = "LTE"
LINK_NONE = "NONE"

SIM_ESIM = 0
SIM_NANO = 1

STATE_DOWN = "DOWN"
STATE_UP = "UP"
STATE_BACKOFF = "BACKOFF"


def parse_csq_dbm(at_response):
    """Parse ``+CSQ: <rssi>,<ber>`` response into RSSI in dBm (or None if unknown/99)."""
    if not at_response:
        return None
    text = at_response.decode("ascii", "ignore") if isinstance(at_response, (bytes, bytearray)) else str(at_response)
    idx = text.find("+CSQ:")
    if idx < 0:
        return None
    rest = text[idx + 5 :].strip()
    line = rest.splitlines()[0] if rest else ""
    parts = line.split(",")
    if not parts:
        return None
    try:
        rssi = int(parts[0].strip())
    except ValueError:
        return None
    if rssi == 99 or rssi < 0 or rssi > 31:
        return None
    return -113 + (2 * rssi)


def parse_creg_registered(at_response):
    """Return True if ``+CREG:`` or ``+CEREG:`` reports stat 1 (home) or 5 (roaming)."""
    if not at_response:
        return False
    text = at_response.decode("ascii", "ignore") if isinstance(at_response, (bytes, bytearray)) else str(at_response)
    for tag in ("+CEREG:", "+CREG:"):
        idx = text.find(tag)
        if idx >= 0:
            rest = text[idx + len(tag) :].strip()
            line = rest.splitlines()[0] if rest else ""
            parts = [p.strip() for p in line.split(",")]
            if len(parts) >= 2:
                try:
                    stat = int(parts[1])
                    if stat in (1, 5):
                        return True
                except ValueError:
                    pass
    return False


class ML307CModem:
    """AT-command & dual-SIM controller for onboard ML307C LTE Cat.1 cellular module."""

    def __init__(
        self,
        uart,
        sim_sel_pin=None,
        sim_sel_pin_id=None,
        pwr_key_pin=None,
        apn="internet",
        default_sim=SIM_NANO,
        sim_nano_level=0,
        mock=False,
    ):
        self.uart = uart
        self.apn = str(apn)
        self.sim_nano_level = 1 if sim_nano_level else 0
        self.active_sim = int(default_sim)
        self.pwr_key_pin = pwr_key_pin
        if sim_sel_pin is not None:
            self.sim_sel_pin = sim_sel_pin
        elif sim_sel_pin_id is not None:
            init_lvl = self.sim_nano_level if self.active_sim == SIM_NANO else (1 - self.sim_nano_level)
            self.sim_sel_pin = make_pin(sim_sel_pin_id, MockPin.OUT, value=init_lvl, mock=mock)
        else:
            init_lvl = self.sim_nano_level if self.active_sim == SIM_NANO else (1 - self.sim_nano_level)
            self.sim_sel_pin = MockPin("SIM_SEL", MockPin.OUT, value=init_lvl)

        self.ppp_active = False
        self.last_rssi_dbm = None
        self.sim_switch_count = 0
        self._apply_sim_pin(self.active_sim)

    def _apply_sim_pin(self, slot):
        lvl = self.sim_nano_level if int(slot) == SIM_NANO else (1 - self.sim_nano_level)
        self.sim_sel_pin.value(lvl)

    def send_at(self, command, timeout_ms=500):
        """Send one AT command and collect response bytes until OK/ERROR/CONNECT or timeout."""
        # Drain stale bytes
        while self.uart.any():
            if not self.uart.read():
                break
        cmd_bytes = (str(command).strip() + "\r\n").encode("ascii")
        self.uart.write(cmd_bytes)
        deadline = ticks_ms() + int(timeout_ms)
        buf = bytearray()
        while ticks_diff(deadline, ticks_ms()) > 0:
            if self.uart.any():
                chunk = self.uart.read()
                if chunk:
                    buf.extend(chunk)
                    if (
                        b"OK\r\n" in buf
                        or b"ERROR" in buf
                        or b"CONNECT" in buf
                        or b"+CME ERROR" in buf
                    ):
                        break
            else:
                sleep_ms(5)
        return bytes(buf).decode("ascii", "ignore")

    def check_sim_ready(self):
        resp = self.send_at("AT+CPIN?")
        return "READY" in resp

    def read_signal_dbm(self):
        resp = self.send_at("AT+CSQ")
        self.last_rssi_dbm = parse_csq_dbm(resp)
        return self.last_rssi_dbm

    def is_registered(self):
        resp = self.send_at("AT+CEREG?")
        if parse_creg_registered(resp):
            return True
        resp2 = self.send_at("AT+CREG?")
        return parse_creg_registered(resp2)

    def switch_sim(self, target_slot=None):
        """Safely switch active SIM slot (CFUN=0 -> toggle analog switch -> CFUN=1)."""
        if target_slot is None:
            target_slot = SIM_NANO if self.active_sim == SIM_ESIM else SIM_ESIM
        target = SIM_NANO if int(target_slot) == SIM_NANO else SIM_ESIM
        self.ppp_active = False
        self.send_at("AT+CFUN=0")
        sleep_ms(50)
        self._apply_sim_pin(target)
        self.active_sim = target
        self.sim_switch_count += 1
        sleep_ms(50)
        self.send_at("AT+CFUN=1")
        sleep_ms(100)
        return self.check_sim_ready()

    def connect_ppp(self):
        """Initialize modem, verify SIM & registration (auto dual-SIM fallback), and dial PPP."""
        if "OK" not in self.send_at("AT"):
            return False
        self.send_at("ATE0")
        if not self.check_sim_ready():
            if not self.switch_sim():
                return False
        if not self.is_registered():
            # Try alternate SIM slot if current SIM cannot register on LTE network
            if not self.switch_sim():
                return False
            if not self.is_registered():
                return False
        self.read_signal_dbm()
        self.send_at('AT+CGDCONT=1,"IP","%s"' % self.apn)
        dial_resp = self.send_at("ATD*99#", timeout_ms=1500)
        if "CONNECT" in dial_resp or "OK" in dial_resp:
            self.ppp_active = True
            return True
        self.ppp_active = False
        return False

    def disconnect_ppp(self):
        self.ppp_active = False
        self.send_at("ATH")
        return True

    def sim_name(self):
        return "NANO_SIM" if self.active_sim == SIM_NANO else "ESIM"


class NetworkLinkAdapter:
    """Clean interface wrapper for each physical network interface (ETH / WIFI / LTE)."""

    def __init__(
        self,
        name,
        priority,
        connect_fn=None,
        disconnect_fn=None,
        probe_fn=None,
        modem=None,
    ):
        self.name = str(name)
        self.priority = int(priority)
        self._connect_fn = connect_fn
        self._disconnect_fn = disconnect_fn
        self._probe_fn = probe_fn
        self.modem = modem
        self.connected = False

    def connect(self):
        if self.modem is not None:
            ok = bool(self.modem.connect_ppp())
        elif self._connect_fn is not None:
            ok = bool(self._connect_fn())
        else:
            ok = False
        self.connected = ok
        return ok

    def disconnect(self):
        if self.modem is not None:
            self.modem.disconnect_ppp()
        elif self._disconnect_fn is not None:
            self._disconnect_fn()
        self.connected = False

    def probe(self):
        if not self.connected:
            return False
        if self._probe_fn is not None:
            return bool(self._probe_fn())
        if self.modem is not None:
            return bool(self.modem.ppp_active)
        return self.connected


class NetFailoverManager:
    """Deterministic ETH -> Wi-Fi 6 -> LTE Cat.1 (dual-SIM) priority failover FSM."""

    def __init__(
        self,
        eth_link=None,
        wifi_link=None,
        lte_link=None,
        fail_threshold=3,
        recover_threshold=2,
        base_backoff_ms=5000,
        max_backoff_ms=120000,
    ):
        self.links = []
        if eth_link is not None:
            self.links.append(eth_link)
        if wifi_link is not None:
            self.links.append(wifi_link)
        if lte_link is not None:
            self.links.append(lte_link)
        # Strict priority ordering: lower priority number = higher precedence (ETH=0, WIFI=1, LTE=2)
        self.links.sort(key=lambda lk: lk.priority)

        self.fail_threshold = max(1, int(fail_threshold))
        self.recover_threshold = max(1, int(recover_threshold))
        self.base_backoff_ms = max(100, int(base_backoff_ms))
        self.max_backoff_ms = max(self.base_backoff_ms, int(max_backoff_ms))

        self.active_link = LINK_NONE
        self.failover_count = 0
        self.failback_count = 0
        self.last_transition_reason = "INIT"

        self._meta = {}
        for lk in self.links:
            self._meta[lk.name] = {
                "state": STATE_DOWN,
                "consec_fail": 0,
                "consec_ok": 0,
                "backoff_attempts": 0,
                "next_retry_ms": 0,
                "sim_failover_tried": False,
            }

    def _get_link(self, name):
        for lk in self.links:
            if lk.name == name:
                return lk
        return None

    def _schedule_backoff(self, lk, now_ms):
        m = self._meta[lk.name]
        m["backoff_attempts"] += 1
        shift = min(m["backoff_attempts"] - 1, 10)
        delay = min(self.max_backoff_ms, self.base_backoff_ms * (1 << shift))
        m["next_retry_ms"] = now_ms + delay
        m["state"] = STATE_BACKOFF
        m["consec_ok"] = 0
        lk.disconnect()

    def _reset_backoff(self, lk):
        m = self._meta[lk.name]
        m["backoff_attempts"] = 0
        m["next_retry_ms"] = 0
        m["consec_fail"] = 0
        m["sim_failover_tried"] = False
        m["state"] = STATE_UP

    def _try_bring_up(self, lk, now_ms):
        m = self._meta[lk.name]
        if m["state"] == STATE_BACKOFF and ticks_diff(now_ms, m["next_retry_ms"]) < 0:
            return False
        if not lk.connected:
            if not lk.connect():
                self._schedule_backoff(lk, now_ms)
                return False
        if lk.probe():
            m["consec_ok"] += 1
            return True
        # Probe failed even after connect
        if lk.modem is not None and not m["sim_failover_tried"]:
            m["sim_failover_tried"] = True
            if lk.modem.switch_sim() and lk.connect() and lk.probe():
                m["consec_ok"] += 1
                return True
        self._schedule_backoff(lk, now_ms)
        return False

    def _select_best_available(self, now_ms, exclude_name=None):
        for lk in self.links:
            if lk.name == exclude_name:
                continue
            if self._try_bring_up(lk, now_ms):
                self._reset_backoff(lk)
                return lk
        return None

    def step(self):
        """Advance failover state machine by one non-blocking tick; returns active link name."""
        now_ms = ticks_ms()

        # 1. If we currently have an active link, verify its health
        if self.active_link != LINK_NONE:
            cur = self._get_link(self.active_link)
            cur_meta = self._meta[cur.name]
            if cur.probe():
                cur_meta["consec_fail"] = 0
                cur_meta["state"] = STATE_UP
            else:
                cur_meta["consec_fail"] += 1
                if cur_meta["consec_fail"] >= self.fail_threshold:
                    # For LTE active link, attempt dual-SIM failover once before demoting
                    if cur.modem is not None and not cur_meta["sim_failover_tried"]:
                        cur_meta["sim_failover_tried"] = True
                        if cur.modem.switch_sim() and cur.connect() and cur.probe():
                            cur_meta["consec_fail"] = 0
                            cur_meta["state"] = STATE_UP
                            self.last_transition_reason = "LTE_DUAL_SIM_FAILOVER_%s" % cur.modem.sim_name()
                            return self.active_link
                    old_name = cur.name
                    self._schedule_backoff(cur, now_ms)
                    nxt = self._select_best_available(now_ms, exclude_name=old_name)
                    if nxt is not None:
                        self.active_link = nxt.name
                        self.failover_count += 1
                        self.last_transition_reason = "FAILOVER_%s_TO_%s" % (old_name, nxt.name)
                    else:
                        self.active_link = LINK_NONE
                        self.failover_count += 1
                        self.last_transition_reason = "ALL_LINKS_DOWN_FROM_%s" % old_name
                    return self.active_link

            # 2. Check higher-priority links for controlled failback (with recovery hysteresis)
            for cand in self.links:
                if cand.priority >= cur.priority:
                    break
                cm = self._meta[cand.name]
                if cm["state"] == STATE_BACKOFF and ticks_diff(now_ms, cm["next_retry_ms"]) < 0:
                    continue
                if self._try_bring_up(cand, now_ms):
                    if cm["consec_ok"] >= self.recover_threshold:
                        old_name = cur.name
                        cur.disconnect()
                        self._meta[old_name]["state"] = STATE_DOWN
                        self._reset_backoff(cand)
                        self.active_link = cand.name
                        self.failback_count += 1
                        self.last_transition_reason = "FAILBACK_%s_TO_%s" % (old_name, cand.name)
                        return self.active_link
            return self.active_link

        # 3. No active link: pick highest-priority link that comes up cleanly
        best = self._select_best_available(now_ms)
        if best is not None:
            self.active_link = best.name
            self.last_transition_reason = "CONNECTED_%s" % best.name
        return self.active_link

    def status(self):
        lte_lk = self._get_link(LINK_LTE)
        active_sim = None
        lte_rssi = None
        sim_switches = 0
        if lte_lk is not None and lte_lk.modem is not None:
            active_sim = lte_lk.modem.sim_name()
            lte_rssi = lte_lk.modem.last_rssi_dbm
            sim_switches = lte_lk.modem.sim_switch_count
        return {
            "active_link": self.active_link,
            "online": self.active_link != LINK_NONE,
            "active_sim": active_sim,
            "lte_rssi_dbm": lte_rssi,
            "sim_switch_count": sim_switches,
            "failover_count": self.failover_count,
            "failback_count": self.failback_count,
            "last_transition_reason": self.last_transition_reason,
            "links": {
                lk.name: {
                    "priority": lk.priority,
                    "state": self._meta[lk.name]["state"],
                    "consec_fail": self._meta[lk.name]["consec_fail"],
                    "backoff_attempts": self._meta[lk.name]["backoff_attempts"],
                }
                for lk in self.links
            },
        }
