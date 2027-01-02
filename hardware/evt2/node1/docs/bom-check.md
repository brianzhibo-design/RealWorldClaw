# Node-1 采购料号交叉核对

本次按 `build/parts.json` 的位号、MPN、立创编号、标称值、封装和不装状态核对。该集合的 SHA-256 前 16 位为 `cc553011e5986c30`，不包含坐标和走线。

| 核查范围 | 结果 |
|---|---:|
| 原理图位号 | 327 |
| 跳过装配 | 45 |
| 每板装配件数，含后焊 | 282 |
| 有立创货号的装配件数 | 280 |
| 有立创货号的独立订货项 | 101 |
| 对应目录 MPN 逐字符相同 | 100 |
| 未配立创货号，单独采购 | 2 |

逐项读取下表所链立创商城国际站公开商品页的结构化商品信息，先确认 SKU 与指定货号一致，再比较制造商料号。商品页也用于交叉核对主要电气标称和外形类别。数量按一块板统计，不含贴片损耗、最小起订量和配套线缆。**本次没有查询嘉立创贴片库即时可用库存、报价或代贴资格。** 自定义封装的焊盘坐标、极性、装配高度仍需对实物图纸和首件核验。

## 下单前的处理项

- J101 使用 [Phoenix Contact 1715792](https://www.phoenixcontact.com/us/products/1715792)，蓝色 MKDS 1,5/3-5,08 BU，侧向接线，3 位 5.08 mm。未核实对应立创货号，按原型号单买。若缺货，同系列 [1715734](https://www.phoenixcontact.com/en-us/products/printed-circuit-board-terminal-mkds-15-3-508-1715734) 有 [C480520](https://www.lcsc.com/product-detail/C480520.html) 目录条目，采用前须确认配色、板边开口、引脚和机械尺寸。
- BT1 为 Panasonic CR-1220/VCN，立式带厂焊引脚的原电池。该件单独采购，回流后仅焊引脚，核查正负脚方向，禁止给一次电池充电。参照 [松下锂电池引脚焊接说明](https://api.pim.na.industrial.panasonic.com/file_stream/main/fileversion/3561)。未焊 BT1 时断电保持功能不参与验收。
- J200–J203、J204–J206 在板上只装排针座。配套线端插头另计，每板 3 位 [1803581](https://www.phoenixcontact.com/en-us/products/pcb-plug-mc-15-3-st-381-1803581) 四只、4 位 [1803594](https://www.phoenixcontact.com/en-us/products/pcb-plug-mc-15-4-st-381-1803594) 三只。
- Q300–Q302 的 [C20526](https://www.lcsc.com/product-detail/C20526.html) 目录标明 `MMBT3904(RANGE:100-300)`，后缀指定分档。锁定该货号及 JSCJ 品牌，来料核对 SOT-23 基极、发射极、集电极脚序。
- D1–D3 的 [C72043](https://www.lcsc.com/product-detail/C72043.html) 目录正向压降典型值为 3.3 V。实际电流会随压降和温度变化，3.3 V 轨经 1 kΩ 串联使用时需实测亮度，不能仅凭目录压降判断。
- 36 个 TP、3 个 JP 和 H101 是裸铜或机械位置。C306、C307、U304、R12、R24 首版不装。R23、R24 不能同时安装，否则会短接两路电源。

## 已回查的关键变更

- C15849 现配 CL10A105KB8NNNC，1 µF / 50 V / X5R / 0603。C15850 现配 CL21A106KAYNNNE，10 µF / 25 V / X5R / 0805。不要将 C15850 与 16 V 的 C1713 混作同一项目。
- Y1 采用 C2981710，40 MHz / 10 pF。Y2 采用 C1985671，14.7456 MHz / 18 pF。Y300 采用 C596894，12 MHz / 18 pF。晶体的负载电容与外接单颗电容数值不同，首件需测起振、工作频偏与温度余量。
- U1 为外置天线的 1U 版 N16R2。USB 维护口新增 U8 采用 C128396，对应 [TI TS3USB221A](https://www.ti.com/lit/ds/symlink/ts3usb221a.pdf) 的 RSE 封装。J3 的 GCT USB4105-GF-A 有 16 个逻辑接触点，KiCad 库将四组电源与地分别共用同坐标焊盘，实际为 12 个信号或供电焊盘位置，参照 [GCT 尺寸图](https://www.mouser.com/catalog/specsheets/Global_Connector_Technology_usb4105.pdf)。

## 逐项对照

同一货号跨电路重复使用时按货号合并。位号仅计实装，DNP 位号已在上面单列。货号是原始核查页面的链接。

### 半导体及有源器件

| 位号 | 数量 | BOM 型号 | 立创编号 | 目录品牌 | MPN |
|---|---:|---|---|---|---|
| D1–D3 | 3 | `19-217/GHC-YR1S2/3T` | [C72043](https://www.lcsc.com/product-detail/C72043.html) | EVERLIGHT | 一致 |
| D101 | 1 | `SMCJ36CA` | [C18212963](https://www.lcsc.com/product-detail/C18212963.html) | SMC | 一致 |
| D102 | 1 | `BZT52C12` | [C43491](https://www.lcsc.com/product-detail/C43491.html) | JSCJ | 一致 |
| D200 | 1 | `PESD2CAN,215` | [C75176](https://www.lcsc.com/product-detail/C75176.html) | Nexperia | 一致 |
| D201–D202 | 2 | `SM712-02HTG` | [C172881](https://www.lcsc.com/product-detail/C172881.html) | Littelfuse | 一致 |
| D203 | 1 | `PESD15VL2BT,215` | [C38838](https://www.lcsc.com/product-detail/C38838.html) | Nexperia | 一致 |
| D204–D205 | 2 | `SMAJ6.0A` | [C2683697](https://www.lcsc.com/product-detail/C2683697.html) | ZHIDE | 一致 |
| D206–D207 | 2 | `BAT54S,215` | [C47546](https://www.lcsc.com/product-detail/C47546.html) | Nexperia | 一致 |
| D208–D209 | 2 | `1N4148W` | [C81598](https://www.lcsc.com/product-detail/C81598.html) | ST(Semtech) | 一致 |
| D210–D213 | 4 | `SMAJ36CA` | [C353451](https://www.lcsc.com/product-detail/C353451.html) | Jingdao Microelectronics | 一致 |
| D4, D300 | 2 | `USBLC6-2SC6` | [C7519](https://www.lcsc.com/product-detail/C7519.html) | ST | 一致 |
| D301 | 1 | `TPD3E001DRLR` | [C470828](https://www.lcsc.com/product-detail/C470828.html) | TI | 一致 |
| Q1 | 1 | `2N7002` | [C8545](https://www.lcsc.com/product-detail/C8545.html) | JSCJ | 一致 |
| Q101 | 1 | `STD40P8F6AG` | [C2969776](https://www.lcsc.com/product-detail/C2969776.html) | ST | 一致 |
| Q200–Q201 | 2 | `AO3400A` | [C20917](https://www.lcsc.com/product-detail/C20917.html) | AOS | 一致 |
| Q300–Q302 | 3 | `MMBT3904` | [C20526](https://www.lcsc.com/product-detail/C20526.html) | JSCJ | 分档后缀 |
| U1 | 1 | `ESP32-S3-WROOM-1U-N16R2` | [C3013945](https://www.lcsc.com/product-detail/C3013945.html) | ESPRESSIF | 一致 |
| U2 | 1 | `TPL5010DDCR` | [C473912](https://www.lcsc.com/product-detail/C473912.html) | TI | 一致 |
| U3 | 1 | `TCA9539PWR` | [C131972](https://www.lcsc.com/product-detail/C131972.html) | TI | 一致 |
| U4 | 1 | `MCP2518FDT-E/SL` | [C626758](https://www.lcsc.com/product-detail/C626758.html) | MICROCHIP | 一致 |
| U5 | 1 | `SC16IS752IPW,128` | [C57156](https://www.lcsc.com/product-detail/C57156.html) | NXP | 一致 |
| U6 | 1 | `CH340C` | [C84681](https://www.lcsc.com/product-detail/C84681.html) | WCH | 一致 |
| U7 | 1 | `DS3231SN#` | [C722469](https://www.lcsc.com/product-detail/C722469.html) | MAXIM | 一致 |
| U8 | 1 | `TS3USB221ARSER` | [C128396](https://www.lcsc.com/product-detail/C128396.html) | TI | 一致 |
| U101–U103 | 3 | `LMR51635XDDCR` | [C42432812](https://www.lcsc.com/product-detail/C42432812.html) | TI | 一致 |
| U200 | 1 | `TCAN1042HGVDR` | [C124014](https://www.lcsc.com/product-detail/C124014.html) | TI | 一致 |
| U201–U202 | 2 | `THVD1450DR` | [C2671361](https://www.lcsc.com/product-detail/C2671361.html) | TI | 一致 |
| U203 | 1 | `TRS3232IPWR` | [C2877034](https://www.lcsc.com/product-detail/C2877034.html) | TI | 一致 |
| U204 | 1 | `ADS1115IDGSR` | [C37593](https://www.lcsc.com/product-detail/C37593.html) | TI | 一致 |
| U205–U206 | 2 | `EL357N(C)(TA)-G` | [C29981](https://www.lcsc.com/product-detail/C29981.html) | EVERLIGHT | 一致 |
| U207–U208 | 2 | `TLP172A(TP,F)` | [C99477](https://www.lcsc.com/product-detail/C99477.html) | TOSHIBA | 一致 |
| U300 | 1 | `ML307R-DL` | [C48982537](https://www.lcsc.com/product-detail/C48982537.html) | Chinamobile | 一致 |
| U301 | 1 | `CH334R` | [C4154405](https://www.lcsc.com/product-detail/C4154405.html) | WCH | 一致 |
| U302 | 1 | `TPS2051BDBVR` | [C24593](https://www.lcsc.com/product-detail/C24593.html) | TI | 一致 |
| U303 | 1 | `FSA2567MPX` | [C512961](https://www.lcsc.com/product-detail/C512961.html) | onsemi | 一致 |
| U400 | 1 | `W5500` | [C32843](https://www.lcsc.com/product-detail/C32843.html) | WIZNET | 一致 |

### 接插件和开关

| 位号 | 数量 | BOM 型号 | 立创编号 | 目录品牌 | MPN |
|---|---:|---|---|---|---|
| J1 | 1 | `PCIE-52P80H` | [C2982553](https://www.lcsc.com/product-detail/C2982553.html) | XUNPU | 一致 |
| J2 | 1 | `NSIM-2-C` | [C29799059](https://www.lcsc.com/product-detail/C29799059.html) | Same Sky/CUI | 一致 |
| J3 | 1 | `USB4105-GF-A` | [C3020560](https://www.lcsc.com/product-detail/C3020560.html) | Global Connector Technology | 一致 |
| J4 | 1 | `DM3AT-SF-PEJM5(40)` | [C597971](https://www.lcsc.com/product-detail/C597971.html) | HRS | 一致 |
| J200–J203 | 4 | `1803280` | [C480530](https://www.lcsc.com/product-detail/C480530.html) | Phoenix Contact | 一致 |
| J204–J206 | 3 | `1803293` | [C480536](https://www.lcsc.com/product-detail/C480536.html) | Phoenix Contact | 一致 |
| J300 | 1 | `676433910` | [C19170946](https://www.lcsc.com/product-detail/C19170946.html) | MOLEX | 一致 |
| J301 | 1 | `SIM8060-6-0-14-00-A` | [C6296715](https://www.lcsc.com/product-detail/C6296715.html) | Global Connector Technology | 一致 |
| J302 | 1 | `U.FL-R-SMT-1(10)` | [C88373](https://www.lcsc.com/product-detail/C88373.html) | HRS | 一致 |
| J400 | 1 | `HR911105A` | [C12074](https://www.lcsc.com/product-detail/C12074.html) | HANRUN(Zhongshan HanRun Elec) | 一致 |
| SW1–SW3 | 3 | `KMR221GLFS` | [C72443](https://www.lcsc.com/product-detail/C72443.html) | C&K | 一致 |

### 时钟、磁性元件和保险

| 位号 | 数量 | BOM 型号 | 立创编号 | 目录品牌 | MPN |
|---|---:|---|---|---|---|
| F101 | 1 | `0451005.MRL` | [C48467](https://www.lcsc.com/product-detail/C48467.html) | Littelfuse | 一致 |
| F200–F201 | 2 | `1206L005/60NR` | [C7542924](https://www.lcsc.com/product-detail/C7542924.html) | LUTE | 一致 |
| FB400 | 1 | `BLM18PG121SN1D` | [C14709](https://www.lcsc.com/product-detail/C14709.html) | muRata | 一致 |
| L101–L102 | 2 | `XAL7030-682MEC` | [C20417035](https://www.lcsc.com/product-detail/C20417035.html) | Coilcraft | 一致 |
| L103 | 1 | `XAL7030-103MEC` | [C19191652](https://www.lcsc.com/product-detail/C19191652.html) | Coilcraft | 一致 |
| Y1 | 1 | `3225-40-10-10-10/A` | [C2981710](https://www.lcsc.com/product-detail/C2981710.html) | LIMING | 一致 |
| Y2 | 1 | `ABM8G-14.7456MHZ-18-D2Y-T` | [C1985671](https://www.lcsc.com/product-detail/C1985671.html) | ABRACON | 一致 |
| Y300 | 1 | `ABM8-12.000MHZ-B2-T` | [C596894](https://www.lcsc.com/product-detail/C596894.html) | ABRACON | 一致 |
| Y400 | 1 | `TSX-3225 25.0000MF18X-C0` | [C5968227](https://www.lcsc.com/product-detail/C5968227.html) | EPSON | 一致 |

### 电阻

| 位号 | 数量 | BOM 型号 | 立创编号 | 目录品牌 | MPN |
|---|---:|---|---|---|---|
| R5–R6 | 2 | `0603WAF220JT5E` | [C23345](https://www.lcsc.com/product-detail/C23345.html) | UNI-ROYAL | 一致 |
| R7–R8 | 2 | `0603WAF2201T5E` | [C4190](https://www.lcsc.com/product-detail/C4190.html) | UNI-ROYAL | 一致 |
| R10 | 1 | `0603WAF3242T5E` | [C13187](https://www.lcsc.com/product-detail/C13187.html) | UNI-ROYAL | 一致 |
| R11 | 1 | `0603WAF3482T5E` | [C23141](https://www.lcsc.com/product-detail/C23141.html) | UNI-ROYAL | 一致 |
| R23 | 1 | `1206W4F0000T5E` | [C17888](https://www.lcsc.com/product-detail/C17888.html) | UNI-ROYAL | 一致 |
| R30–R31 | 2 | `0603WAF5101T5E` | [C23186](https://www.lcsc.com/product-detail/C23186.html) | UNI-ROYAL | 一致 |
| R101 | 1 | `1206W4F1002T5E` | [C17902](https://www.lcsc.com/product-detail/C17902.html) | UNI-ROYAL | 一致 |
| R110 | 1 | `RT0603BRD0737K4L` | [C326727](https://www.lcsc.com/product-detail/C326727.html) | YAGEO | 一致 |
| R111 | 1 | `RT0603BRD0710KL` | [C95204](https://www.lcsc.com/product-detail/C95204.html) | YAGEO | 一致 |
| R120 | 1 | `RT0603BRD0731K6L` | [C705766](https://www.lcsc.com/product-detail/C705766.html) | YAGEO | 一致 |
| R121, R131 | 2 | `RT0603BRD0710K2L` | [C515735](https://www.lcsc.com/product-detail/C515735.html) | YAGEO | 一致 |
| R130 | 1 | `RT0603BRD0753K6L` | [C861467](https://www.lcsc.com/product-detail/C861467.html) | YAGEO | 一致 |
| R203–R205 | 3 | `1206W4F1200T5E` | [C17909](https://www.lcsc.com/product-detail/C17909.html) | UNI-ROYAL | 一致 |
| R206–R207 | 2 | `RT1206BRD07120RL` | [C870389](https://www.lcsc.com/product-detail/C870389.html) | YAGEO | 一致 |
| R16–R18, R22, R32, R208–R209 | 7 | `0603WAF1001T5E` | [C21190](https://www.lcsc.com/product-detail/C21190.html) | UNI-ROYAL | 一致 |
| R212–R217 | 6 | `1206W4F1201T5E` | [C17891](https://www.lcsc.com/product-detail/C17891.html) | UNI-ROYAL | 一致 |
| R218–R219, R222–R223 | 4 | `0603WAF4700T5E` | [C23179](https://www.lcsc.com/product-detail/C23179.html) | UNI-ROYAL | 一致 |
| R300, R302 | 2 | `0603WAF4701T5E` | [C23162](https://www.lcsc.com/product-detail/C23162.html) | UNI-ROYAL | 一致 |
| R1–R4, R9, R13, R15, R20–R21, R27–R29, R33–R43, R200–R202, R210–R211, R220–R221, R301, R303–R304, R306, R310–R313, R409–R410 | 40 | `0603WAF1002T5E` | [C25804](https://www.lcsc.com/product-detail/C25804.html) | UNI-ROYAL | 一致 |
| R14, R305 | 2 | `0603WAF1003T5E` | [C25803](https://www.lcsc.com/product-detail/C25803.html) | UNI-ROYAL | 一致 |
| R25–R26, R307–R309 | 5 | `0603WAF0000T5E` | [C21189](https://www.lcsc.com/product-detail/C21189.html) | UNI-ROYAL | 一致 |
| R400–R403 | 4 | `0603WAF499JT5E` | [C23185](https://www.lcsc.com/product-detail/C23185.html) | UNI-ROYAL | 一致 |
| R404 | 1 | `0603WAF100JT5E` | [C22859](https://www.lcsc.com/product-detail/C22859.html) | UNI-ROYAL | 一致 |
| R405 | 1 | `0603WAF1242T5E` | [C22865](https://www.lcsc.com/product-detail/C22865.html) | UNI-ROYAL | 一致 |
| R406–R407 | 2 | `0603WAF3300T5E` | [C23138](https://www.lcsc.com/product-detail/C23138.html) | UNI-ROYAL | 一致 |
| R408 | 1 | `0603WAF1004T5E` | [C22935](https://www.lcsc.com/product-detail/C22935.html) | UNI-ROYAL | 一致 |

### 电容

| 位号 | 数量 | BOM 型号 | 立创编号 | 目录品牌 | MPN |
|---|---:|---|---|---|---|
| C12 | 1 | `CL21A475KAQNNNE` | [C1779](https://www.lcsc.com/product-detail/C1779.html) | Samsung Electro-Mechanics | 一致 |
| C13–C14 | 2 | `0603CG150J500NT` | [C91703](https://www.lcsc.com/product-detail/C91703.html) | FH | 一致 |
| C16–C17 | 2 | `0603CG270J500NT` | [C92670](https://www.lcsc.com/product-detail/C92670.html) | FH | 一致 |
| C101 | 1 | `EEE-FK2A220V` | [C2164083](https://www.lcsc.com/product-detail/C2164083.html) | PANASONIC | 一致 |
| C110–C111, C120–C121, C130–C131 | 6 | `CL10B104KC8VPNC` | [C307349](https://www.lcsc.com/product-detail/C307349.html) | Samsung Electro-Mechanics | 一致 |
| C112–C113, C122–C123, C132–C133 | 6 | `CQ3225X7R475K101NRK` | [C5250080](https://www.lcsc.com/product-detail/C5250080.html) | SAMWHA | 一致 |
| C114–C117, C124–C127, C134–C137 | 12 | `CS3225X7S476K160NRL` | [C5252683](https://www.lcsc.com/product-detail/C5252683.html) | SAMWHA | 一致 |
| C1, C4–C5, C11, C15, C19–C23, C25–C26, C200–C213, C300, C305, C308, C312–C313, C315, C320, C324, C405–C410, C413, C417 | 42 | `CC0603KRX7R9BB104` | [C14663](https://www.lcsc.com/product-detail/C14663.html) | YAGEO | 一致 |
| C2, C18, C301 | 3 | `CL21A226MAQNNNE` | [C45783](https://www.lcsc.com/product-detail/C45783.html) | Samsung Electro-Mechanics | 一致 |
| C302–C303, C311 | 3 | `6SVPC220MV` | [C128504](https://www.lcsc.com/product-detail/C128504.html) | PANASONIC | 一致 |
| C304, C317, C319, C321–C323 | 6 | `0603CG330J500NT` | [C91368](https://www.lcsc.com/product-detail/C91368.html) | FH | 一致 |
| C3, C309, C316, C318 | 4 | `CL10A105KB8NNNC` | [C15849](https://www.lcsc.com/product-detail/C15849.html) | Samsung Electro-Mechanics | 一致 |
| C24, C310, C314 | 3 | `CL21A106KAYNNNE` | [C15850](https://www.lcsc.com/product-detail/C15850.html) | Samsung Electro-Mechanics | 一致 |
| C400 | 1 | `CC0603KRX7R9BB223` | [C106222](https://www.lcsc.com/product-detail/C106222.html) | YAGEO | 一致 |
| C401, C412 | 2 | `CC0603KRX7R9BB103` | [C100042](https://www.lcsc.com/product-detail/C100042.html) | YAGEO | 一致 |
| C402–C403 | 2 | `CC0603KRX7R9BB682` | [C107097](https://www.lcsc.com/product-detail/C107097.html) | YAGEO | 一致 |
| C404, C414 | 2 | `CL21A106KOQNNNE` | [C1713](https://www.lcsc.com/product-detail/C1713.html) | Samsung Electro-Mechanics | 一致 |
| C411 | 1 | `CL10A475KP8NNNC` | [C1705](https://www.lcsc.com/product-detail/C1705.html) | Samsung Electro-Mechanics | 一致 |
| C415–C416 | 2 | `GCM1885C1H300JA16D` | [C425878](https://www.lcsc.com/product-detail/C425878.html) | muRata | 一致 |
