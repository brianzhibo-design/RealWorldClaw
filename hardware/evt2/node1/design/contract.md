函数接口统一如下。各人模块定义 def build(part): ，直接调用
part('R101','10k 1%','R0603',12.3,8.5,0,['+3V3','GND'],mpn='',lcsc='',dnp=False,names={},note='')
part('U101','part name','Package_SO:...',10,10,90,{1:'GND',2:None,3:'NET_NAME'},mpn='真实型号',names={1:'GND',2:'NC',3:'OUT'})
x、y使用分区本地坐标，x向右，y向下，原点分区左上角，单位mm；rot 为KiCad逆时针角度 0/90/180/270；焊盘号使用整型或字符串均可。pins为字典或1起始的列表，值为网络名称，空接写None。names非必选，关键芯片建议提供。默认正面，无底面。所有网络名全局共享，限ASCII。电源网络只用 '+3V3','+3V8','+5V','GND','PE'。本地网络加前缀防冲突。阻容封装简写 R0603、C0603、R0805、C0805、R1206、C1206、C1210、R1210，其他请写完整库名，如 Package_SO:SOIC-8_3.9x4.9mm_P1.27mm。标准库在 /Applications/KiCad/KiCad.app/Contents/SharedSupport/footprints 。如需自定义，自己在 node1/eda/Node1.pretty/ 加对应 KiCad .kicad_mod，使用 Node1:xxx。SMT和通孔均可。周边器件避免压到边界，直角端子可伸出指定外边缘。相邻贴片尽量保持本体间隙1mm以上，优先留布线空间。紧密相关引脚需短连请在文档注明。无须写其他框架。
