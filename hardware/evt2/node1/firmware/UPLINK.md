# Node-1 有线网络、USB 与蜂窝固件

## 首次联网

1. 断电插入已开通数据业务的 J301 Nano-SIM，给 J302 接匹配 LTE 天线，再给主板接外部直流电。J3 为串口，接电脑使用 115200 8N1。USB-A 和板载 4G 默认不主动上电或发起连接。
2. 插网线，执行 `net` 查看 `eth.ready`、`eth.link` 和 `eth.ip`。W5500 初始化成功、链路接通和拿到 DHCP 地址分别检查。USB 主机安装成功后 `usb.host` 应为 1，约两秒内能看到 `usb.hub=1`。
3. 执行 `lte on`，等开机和枚举。再次 `net`，第二个下游口通常应显示 `2ecc:3012`。待 `lte.power=1`、`at=1`。若已是 ECM 模式则跳过下一步。
4. 仅当 `state=needs_ecm_mode` 且已确认允许改变模组持久配置时执行 `lte mode ecm`。看到 `restart_needed=1` 后执行 `lte off`，等 `power=0` 且 USB 已拔离，再等至少 3 秒后执行 `lte on`。该配置按厂商说明掉电保存。板子不会自动改变模组工作模式。
5. 执行 `lte status` 后等两秒再读 `net`。确认 `ecm=1`、`cpin=ready`、`reg=1` 或 `5`。5 表示漫游，可能另行收费。确认数据资费后执行 `lte dial` 使用模组已有 CID 1 配置。有明确运营商 APN 时可输入 `lte dial cmnet` 一类命令，替换为实际 APN。指定 APN 会向模组写入 CID 1 的 IPV4V6 配置，可能覆盖原参数。
6. 最长等 60 秒观察 `dialed=1`，随后等 `lte.ip` 获得非零地址。两者分别代表蜂窝侧拨号状态和主机 ECM 接口的 DHCP 结果。最后通过应用验证目标地址或服务可达性。执行 `lte hangup`，等 `dialed=0` 后用 `lte off` 正常关机。

`net` 是缓存快照。其余命令回复中的 `queued=true` 只确认已加入工作队列。查看 `lte.power_state`、`lte.state` 和相应硬件标志判断结果。遇 `at_busy`、`pulse_busy` 等待当前操作完成再发一次。无任意 AT 透传，串口中不回显原始 AT、SIM ID、APN 或密码。远程状态接口不应开放控制命令。

| 命令 | 行为 |
|---|---|
| `usb on` / `usb off` | 只控制 J300 的 TPS2051B 高边开关。过流拉低 P05 会关断并锁存。排除短路和异常负载后保持关断，执行 `usb clear`，再人工开启 |
| `lte sim nano` / `lte sim esim` | 仅在模组持续关机 3 秒以上切换 U303。U304 首样不贴，eSIM 模式必须先装合适的已配置 MFF2。正常操作先确认 USIM_PWR 实际掉电 |
| `lte on` / `lte off` | TCA9539 P00 通过 Q300 分别产生约 2.5 s、3.75 s 低脉冲。以 P02 低判断模组开机。上电后至少 500 ms 才允许开机 |
| `lte reset` | P01 经 Q301 产生约 350 ms 复位脉冲，仅用于模组不响应。正常断网使用 hangup，再关机 |
| `lte status` | 触发 AT、CPIN、CEREG、CSQ、模式与拨号状态查询。CSQ 取值 0–31，未知为 −1。状态更新周期约 15 秒，拨号期间约 3 秒 |
| `lte mode ecm` / `lte dial [APN]` / `lte hangup` | 分别写拨号模式、触发数据业务、断开 CID 1。仅本地命令触发拨号。若模组自身已配置自动拨号，软件仍会识别已有连接 |

## 设计依据和边界

- [ML307R 拨号上网用户手册 V1.0.0](https://whycan.com/files/202412/ML307/4_ML307R_%E6%8B%A8%E5%8F%B7%E4%B8%8A%E7%BD%91%E7%94%A8%E6%88%B7%E5%86%8C_V1.0.0.pdf#page=11) 表 3–5 给出 VID/PID、AT 接口号 02，PPP 接口栏为空。按 §3.3 使用 `AT+MDIALUPCFG="mode",1`、`AT+MDIALUP=1,1` 和 `AT+MDIALUP=1,0`。本版仅声明支持这套标识和接口布局，默认 RNDIS 需人工切换。更换型号或固件时先采集设备描述符。
- [ESP-IDF USB Host](https://docs.espressif.com/projects/esp-idf/en/v5.5.2/esp32s3/api-reference/peripherals/usb_host.html) 原生客户端仅向 CH334R 第 2 口且精确匹配的设备发送 AT。根据 CDC 描述符选择 ECM 数据接口和备用设置，读取以太网 MAC，发送 SET_INTERFACE 和包过滤请求。无法读取 MAC 时生成本地单播地址，`modem_mac=0`。主机通过 esp_netif 进行收发和 DHCP。若固件强制要求特定 MAC、控制接口通知或其他私有初始化，需基于实物抓包调整。
- CH334R 为 4 口 Hub，板上使用 1/2/3 口。空口显示 `0000:0000`。根 Hub、模组和各端点共享 S3 的 8 个主机通道及 12 Mb/s 上行带宽。优先单独验证蜂窝。USB-A 与 J1 只记录枚举、拔离和 VID/PID，未实现键盘、U 盘或其他扩展卡协议。通道不足时需拔掉多余外设后重新枚举。过流保护依赖 TPS2051B 硬件，I²C 故障时软件只能反复请求关断，必要时切断主电。
- W5500 使用 IDF 5.5.2 内置驱动及 MACRAW。SPI2 由 `field_init()` 初始化，时钟 10 MHz、CS 13、INT 14、RST 1。网卡路由优先级为有线 110，蜂窝 20。主程序如启用 Wi-Fi STA，IDF 默认优先级为 100。此策略依据接口链路和 IP 状态选路，未提供上游探活、断线自动重拨、转发、NAT 或会话无缝迁移。
- 上层先初始化 esp_netif、默认事件循环和 field，再调用 `uplink_init()`。主循环约每 20 ms 调用一次 `uplink_poll()`，只唤醒电源任务。USB 事件和命令处理在后台执行。构建启用 `CONFIG_ETH_USE_SPI_ETHERNET`、`CONFIG_ETH_SPI_ETHERNET_W5500` 和 `CONFIG_USB_HOST_HUBS_SUPPORTED`，关闭多级 Hub。无需外置 USB 或 PPP 组件。
- 独立验证覆盖 Xtensa 编译，以及宿主机模拟的 USB 复合描述符、错误长度、APN 非法输入、分段 AT 响应和掉线。未完成样板枚举、USB 抓包、AT 注册、真实运营商拨号、路由、过流和热插拔测试。首板应在台架验证以上过程，再接业务网络。
