#!/bin/sh
# 在机器人的树莓派上装控制软件（Raspberry Pi OS Bookworm 64 位）。用法：sudo sh deploy/install.sh
# 不在这里设 Wi-Fi 密码：Wi-Fi 用 Raspberry Pi Imager 写卡时填，或在机器人上用 nmtui 设。
set -eu
SRC=$(cd "$(dirname "$0")/.." && pwd)
apt-get update
apt-get install -y --no-install-recommends python3 openssl ffmpeg espeak-ng avahi-daemon
id rwc >/dev/null 2>&1 || useradd --system --home /var/lib/rwc --shell /usr/sbin/nologin rwc
usermod -aG dialout,video,audio rwc
install -d -m 0755 /opt/rwc
cp -r "$SRC/rwc_h1a" "$SRC/manifests" /opt/rwc/
install -m 0644 "$SRC/deploy/99-rwc.rules" /etc/udev/rules.d/99-rwc.rules
# 机器人配置：名字、端口。已有就不覆盖。面型号（F0 标准面罩 / F1 全屏面 / F2 隐私面 / F3 开放面）存在屏板里，
# 换前壳后用 rwc face-type 设；要固定某一种，就在这里加 "face_type": "F1"（每次启动以它为准）。
install -d -m 0755 /etc/rwc
[ -f /etc/rwc/robot.json ] || printf '{\n "name": "%s",\n "port": 8443\n}\n' "$(hostname)" > /etc/rwc/robot.json
chmod 0644 /etc/rwc/robot.json
PORT=$(python3 -I -c 'import json; print(int(json.load(open("/etc/rwc/robot.json")).get("port", 8443)))')
sed "s|<port>8443</port>|<port>$PORT</port>|" "$SRC/deploy/rwc.service" > /etc/avahi/services/rwc.service
chmod 0644 /etc/avahi/services/rwc.service
install -m 0644 "$SRC/deploy/rwc-robotd.service" /etc/systemd/system/rwc-robotd.service
udevadm control --reload && udevadm trigger
systemctl daemon-reload
systemctl enable --now avahi-daemon rwc-robotd
echo "装好了。电脑上：rwc pair $(hostname).local --port $PORT    （先在机器人背后长按确认键 3 秒）"
echo "换了前壳：rwc face-type F2（操作员令牌；存在屏板里，重启也记得）"
