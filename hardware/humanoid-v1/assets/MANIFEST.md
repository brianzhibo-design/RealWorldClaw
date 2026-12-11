# 发布附件清单：人形 H1 的 STEP / STL

最后更新：2026-12。设计值，未试制、未实测。

STEP 和 STL 不放在仓库里，打包成发布附件 `RWC-H1-cad-exports.zip`（包内路径与下表一致）。这些文件都可以用 `cad/h1.py` 重新生成（见 `README.md`）。

**暂勿打印**：`plug_shoulder`、`plug_neck`、`plug_waist`、`plug_wrist` 四个插头（STL 和 STEP）。走线腔在法兰一侧还封着 1 mm 的隔膜，线出不到模块里，腔内的打印支撑也取不出来，图 RWC-H1-06-002 画的也是这一版。改法已清楚（把走线腔打通，一个参数），尚未改。第一对接口打样请用台架版的插头 `plug_shoulder`（腔已打通，接口部分与人形版相同，只差固定螺钉的角度），见 `arm-bench/`。其余接口件（插座、后盖、A 面护板、释放钮）不受影响。

| 文件 | 用途 | 大小 | sha256 | 备注 |
|---|---|---|---|---|
| `cad/step/RWC-H1-00-000_总装_待机姿态.step` | 整机总装（待机姿态） | 18.77 MB | `66d4fcf85f5bde94ad4a07ed79ef08dae0d71d30e7028daa1a6089ef15b6698b` |  |
| `cad/step/base_body.step` | 底盘车体 | 0.38 MB | `277f3063e7b26866b4b992feddb24b9bf8f171275f8ade6b3db986dddb594570` |  |
| `cad/step/base_bottom.step` | 底盘底板 | 0.28 MB | `2fc383e91d6c6e35c8e056c7fded11e310d1ca43a67a57c97b139103437a94da` |  |
| `cad/step/battery_door.step` | 电池门 | 0.14 MB | `c1206b11ef657c640b75ca435b057ee837655be1da4f7b5e051e74eb4fc3a47e` |  |
| `cad/step/belly_back.step` | 躯干后下壳 | 1.08 MB | `779ff89372e5d87cd3399149d638c647287042b2a6d474df174d1769a02c08ef` |  |
| `cad/step/belly_front.step` | 躯干前下壳 | 0.86 MB | `90c270c87bb34d5b9d123504ff8799d4b3036b3ff956b722f57196ebbf7660b7` |  |
| `cad/step/board_frame.step` | 电子架 | 0.19 MB | `ba3c21f6777ca4cee63f931dd7b8fcca7140e7ab5ce2222620315feb197ac0eb` |  |
| `cad/step/bridge.step` | 肩架（骨架） | 0.28 MB | `cfddc4ba3ee3d712a48a2d98c8f4a4a416d9aedcbdeb3e4a9c02f3a90aae3548` |  |
| `cad/step/btn_neck.step` | 释放钮（颈） | 0.10 MB | `083db06bbf3a4b73771b0785202392a88efd8b629dfac40e4dbe97b40573e2c2` |  |
| `cad/step/btn_shoulder.step` | 释放钮（肩） | 0.10 MB | `dc3ad0da435cbbdd81436645da93dec6c5c48aa886bcab0b7413af9d50c44a5f` |  |
| `cad/step/btn_waist.step` | 释放钮（腰） | 0.10 MB | `99954f748667078781c0cf36d8cf753f12381e1aabba3506e42045d255712454` |  |
| `cad/step/btn_wrist.step` | 释放钮（腕） | 0.10 MB | `f27e15988c5f7370650a9d58889a1f8632bb46157941b778bbf18c6d8c3b6700` |  |
| `cad/step/carriage_a.step` | 滑块 A（带齿条） | 0.17 MB | `ecac0f1af1c29349c700e1e1441dc96afd5dd364321e6b498360a1f864069b6a` |  |
| `cad/step/carriage_b.step` | 滑块 B（带齿条） | 0.19 MB | `d452a3d3dbd655304e98ada413abab939ffa73a71ca200d6689ea57d5a0ee8f3` |  |
| `cad/step/carry_handle.step` | 提手 | 0.15 MB | `67fd3ff4aa5aa46e1123deb966a88f5fd5dced750c4ce733649d05e0736927a9` |  |
| `cad/step/chest_back.step` | 躯干后上壳 | 1.37 MB | `5b71fb7db6b694367d45650623d6003eb4b095f0b1853bb2d88e6d6b7fa0dfe7` |  |
| `cad/step/chest_front.step` | 躯干前上壳 | 0.74 MB | `85c52bf78c857f94f1da396cbdd19f2e5590cdb456103089635a4e997baa85e5` |  |
| `cad/step/finger_a.step` | 力传感手指根 | 94 kB | `772de107fc02b1bd64d84b60c5dfe7c7201f03ae2407753aa34351a742bf55c8` |  |
| `cad/step/finger_b.step` | 手指 B | 0.11 MB | `abc906a847e63fcbe6856eb47060c2f5a2b326243b3ceb32862c69de8dd2474d` |  |
| `cad/step/finger_sheath_a.step` | 力传感手指指套 | 94 kB | `1b2aa39dba50ee48089e93e01e324f5cc27ae55ef09df2c35b2dee0a8d8364b9` |  |
| `cad/step/fingertip_a.step` | 力传感手指指尖 | 0.22 MB | `9d033acc2ad662f4d6a05cd0b430e30232fe68c44e6920f977503d53dff67353` |  |
| `cad/step/forearm.step` | 前臂 | 0.30 MB | `545e67afca11d3fd25754d6defb61294e629a266e359b43445e24cab6f25feaf` |  |
| `cad/step/front_beam.step` | 前桥 | 0.47 MB | `476a121c3b2009c9b8664848d3a5b6a008b779b04fc9308f4c32eba912f523e8` |  |
| `cad/step/grip_sleeve.step` | 示教握持套 TPU | 0.40 MB | `f5419ef2c313004626e7c187f8c98b17f6dd2624c07454787ba91b228807e2a1` |  |
| `cad/step/gripper_body.step` | 夹爪壳体 | 0.35 MB | `1678669f6f301efb3325812148bd203b6d93976a9ac81d8093685e4abe610a5b` |  |
| `cad/step/gripper_cover.step` | 夹爪侧盖 | 65 kB | `fda8fdf674350a82e938494393444a9eec205dc20b94d4422b72b7b4ecaa3646` |  |
| `cad/step/head_back.step` | 头壳后 | 0.32 MB | `41ab05fde3c0677712a399cee6e28602eaee46245e2792af56f647e9e0d15566` |  |
| `cad/step/head_frame.step` | 头部骨架 | 91 kB | `2b017821209bb0fb811f979dbc3fec77e58284bccb9dfdf458a307362dd2dd84` |  |
| `cad/step/head_front.step` | 头壳前 | 0.24 MB | `742d5e44faa34d9da7fb84b3310a51b297c536b15a866270f81db0b408215c2e` |  |
| `cad/step/lidar_cover.step` | 雷达预留位盖板 | 94 kB | `787f02fbcc7628c5404e0f05ba5166e5cc8cef12b98845c1054eda412b72a32a` |  |
| `cad/step/light_strip.step` | 状态灯导光条（透明 PETG） | 87 kB | `ba1c8b2d8982e380a88413aaef9040267a9bcefbc973ef43e608920fe1748e2b` |  |
| `cad/step/mag_posts.step` | A 面护板（兼磁铁座） | 0.25 MB | `203fff0f9f81cebbd2f20b98ad06275c63581aa6d43b7bac20e249dbd8a48fc0` |  |
| `cad/step/neck_base.step` | 颈座 | 0.21 MB | `bdcaf4a48a52ad09de9360bb7eabded0b8989e88f9b87da3973be74f93b1e886` |  |
| `cad/step/neck_yoke.step` | 颈关节 | 0.14 MB | `0cb6500cbc91bba449773d64b6afc5acbea7b964d4781c55ec2658e98db8b3bd` |  |
| `cad/step/pad_a.step` | 指垫 TPU | 65 kB | `5d54e4e7a3cdbd296316bac7c07f7902a67649d3cf3c01fdf4715e51b837e77a` |  |
| `cad/step/pad_b.step` | 指垫 TPU | 65 kB | `f4db6a593b71a201732eea3c85dfafb9b5cb0e20258af5fe80d4cc819e7ae199` |  |
| `cad/step/pinion_g.step` | 小齿轮 m1 z20 | 7 kB | `cd516387d9c3ca674881ef5e6409bfa00e7d9a771962dca9f2d4264028006a6e` |  |
| `cad/step/plug_neck.step` | 插头（颈） | 0.25 MB | `c65934819588c3a00bf8929be1cf0294ae3e2ed2dff6230a9e2f0a5dbe2fa720` | 暂勿打印 |
| `cad/step/plug_shoulder.step` | 插头（肩） | 0.23 MB | `7aa2e349eb2c840c0341ca509b83abb6800ce327def071c5b3773cb4418d8794` | 暂勿打印 |
| `cad/step/plug_waist.step` | 插头（腰） | 0.23 MB | `e96fe9fe1081ef171f74e28f95ba9a51c835da1886d435ab801cd2b0534c10e0` | 暂勿打印 |
| `cad/step/plug_wrist.step` | 插头（腕） | 0.25 MB | `ea0f9d66da972e97ee86ee9ea7cb2ca185a101784aef423ded0530ea09115f40` | 暂勿打印 |
| `cad/step/rear_beam.step` | 后摆桥 | 0.30 MB | `54ac5684b73f74c5f056df23b29ded86f3620a3c7bb1fc0b7909b0e86eafd316` |  |
| `cad/step/shoulder_case.step` | 肩座 | 0.33 MB | `a54eb34b94a84db736a30f327f3aaf627d5b0e2eb3067d687dae398d0432d83c` |  |
| `cad/step/shoulder_yoke.step` | 肩关节 | 0.12 MB | `40f56516e0ffcf267a7408d0e6dc1083acd077480a7e40b07ee78b41a140287c` |  |
| `cad/step/socket_cap.step` | 插座后盖 | 49 kB | `be61fc8e1fb3d0a39641d4a1d11c3d20ed8847e61170aa94b4e119c03d9f670b` |  |
| `cad/step/socket_neck.step` | 插座（颈） | 0.21 MB | `27e2179e0d2ebc606ab7e7bbf10c977c14e183e7a7db5aa28a92a087c07026d6` |  |
| `cad/step/socket_shoulder.step` | 插座（肩） | 0.21 MB | `2a178e54371dee3978b98be776c342fd62f9b7a113ff65535ffe4416fc6e0ea8` |  |
| `cad/step/socket_waist.step` | 插座（腰） | 0.21 MB | `c7202b0bac7ada2b1cb39f4bff58973fd11e5e562dcc1bcfc6185d67f7f74211` |  |
| `cad/step/socket_wrist.step` | 插座（腕） | 0.27 MB | `52dddbe5c6eaf52c66b3627e276dd71806f15535188aa4753723b3bf1f2ca84f` |  |
| `cad/step/teach_button.step` | 示教键帽 | 80 kB | `9d302164766ceafc3987378aa0261e4983d38869a1438e06c06f2dca3269f819` |  |
| `cad/step/tire.step` | 轮胎 TPU 95A | 1.20 MB | `768f7806ebe5dd4bfc455765c96cd0020cc1e846b6f54ea15477ebd97d0e8c8b` |  |
| `cad/step/upper_arm.step` | 上臂 | 0.30 MB | `74c799a752e49e68104040496d0231e4876bfe539bb3d10da75d19bbeb37b66c` |  |
| `cad/step/waist_base.step` | 腰座（骨架） | 0.34 MB | `8ece6ee17c8c83bd96852455db484d4133f0e2ffc6d5ced74690130451006341` |  |
| `cad/step/waist_riser.step` | 腰座（胯部） | 0.72 MB | `18724e8c73a14b12a2321c0e4f3326e991e9156a5f5e7b994bab01db1a7c20df` |  |
| `cad/step/wheel_hub.step` | 轮毂 | 96 kB | `2092462423d958e8f353d4a215d163a907f88e68d5a32b007d3ed1c13c998b27` |  |
| `cad/step/wheel_pod.step` | 轮舱 | 0.19 MB | `eed187c23abc6e71ce29879ceacf9db81c602c00a9df7ee8c6589a59a7cb995f` |  |
| `cad/step/wrist.step` | 腕部 | 0.17 MB | `21d6707e8ffdf7a151ea3941aa4e1a84f08773cc4e3b43f911c1c4f889d725bd` |  |
| `cad/step/wrist_flange.step` | 腕法兰 | 0.23 MB | `510ccf563ea067a58c9d22116d55265234fc2e45612fd88ef128f7223f1ae9f2` |  |
| `cad/stl/base_body.stl` | 底盘车体 | 1.56 MB | `e2599502d512f41282689a1857513c8bac7f028c061781feea6c0d403d2909ef` |  |
| `cad/stl/base_bottom.stl` | 底盘底板 | 1.18 MB | `4fedba4f71362a84a1bc7f1cc8100db8b77b2b8c7a6e694d12d31e320cd1f88f` |  |
| `cad/stl/battery_door.stl` | 电池门 | 34 kB | `b06e543706af1a82dedd3898ec75ad8bea58b5de10538684fa8ca5695f57c583` |  |
| `cad/stl/belly_back.stl` | 躯干后下壳 | 1.20 MB | `926bab7327714ed7bc330d738cbabfed503661a626187b81a29ddd29218eb6d3` |  |
| `cad/stl/belly_front.stl` | 躯干前下壳 | 1.15 MB | `14b696ee7722518217c02401d245d2fac523d65e92fdc620ced31edb2a95d2f3` |  |
| `cad/stl/board_frame.stl` | 电子架 | 0.59 MB | `9a338ecaeba27864b3e68d86ba438d12bb07117b6a57ade454a17fe138efeb3d` |  |
| `cad/stl/bridge.stl` | 肩架（骨架） | 0.49 MB | `22abfd8ed44f058ecbc6fd5bb871b68858e9791cf8738e1ff5ca4d0dd38680c6` |  |
| `cad/stl/btn_neck.stl` | 释放钮（颈） | 0.88 MB | `f008070a61d4c2f559683e592aa6977ff3c57a1376639dae577788c3acd5cda3` |  |
| `cad/stl/btn_shoulder.stl` | 释放钮（肩） | 0.88 MB | `778e04a1779fb96f628fdaf64239453726c8a0b5219b2f121135ddfe8680ae16` |  |
| `cad/stl/btn_waist.stl` | 释放钮（腰） | 0.88 MB | `f5e04a25e51baa86a590597adc9c56dcdec0d59bba1fb82e34e5a5a2c15d6f03` |  |
| `cad/stl/btn_wrist.stl` | 释放钮（腕） | 0.88 MB | `cf106f4b8c0a3360b60d0a62c76df622a5662f9df5b7de7c011cf0f4e874d43b` |  |
| `cad/stl/carriage_a.stl` | 滑块 A（带齿条） | 0.54 MB | `b46e1d4c74391e822e14139909427cf5f0acf5718e032a0700c1b0737634e177` |  |
| `cad/stl/carriage_b.stl` | 滑块 B（带齿条） | 0.52 MB | `76a2196465b12e7fbdcf63552afb71232382cd0c91f8c097992bdc6bffa2a948` |  |
| `cad/stl/carry_handle.stl` | 提手 | 0.59 MB | `dfcf672551de74ca60c51aaaeb1e2bf76f5466c39534e2f31ae19894e5157a91` |  |
| `cad/stl/chest_back.stl` | 躯干后上壳 | 1.47 MB | `21bd37172538db79ee0264eb30018de323225ee1d909aa83eb6a993079c5dcba` |  |
| `cad/stl/chest_front.stl` | 躯干前上壳 | 1.02 MB | `20000810107c68be96fea3feaf8b2ba39aded534e8c514d19125267593840686` |  |
| `cad/stl/finger_a.stl` | 力传感手指根 | 0.87 MB | `909795fa51ad536b541be8d16bf623f4e93807407cb987f7b6297d9e17f704c9` |  |
| `cad/stl/finger_b.stl` | 手指 B | 0.80 MB | `c88c35f221e875992af2942199aab12dc40835939932ebba100ced23c3c615d1` |  |
| `cad/stl/finger_sheath_a.stl` | 力传感手指指套 | 0.87 MB | `38a80a2fdcbaad06a9efa26474ac0ea043cedeb7b975eb3bde3212d34d6d4b59` |  |
| `cad/stl/fingertip_a.stl` | 力传感手指指尖 | 1.01 MB | `e3b5dbfc84372cc8c27438a895912bc227457472e00d30ad89397a29e212c8a7` |  |
| `cad/stl/forearm.stl` | 前臂 | 0.90 MB | `65c73c814fbec85cfca1929e1e6893221c0906709ab36be07478fec1c6862001` |  |
| `cad/stl/front_beam.stl` | 前桥 | 1.26 MB | `64bde91c98f35bc62de64b6ff51e52c623f97f810a35e2ea1835e34f2bb6d057` |  |
| `cad/stl/grip_sleeve.stl` | 示教握持套 TPU | 1.11 MB | `2f589c3b5df17e13a354acd5215b3f881fb2cb17c2f4ecfd6b5a1d1a42f23299` |  |
| `cad/stl/gripper_body.stl` | 夹爪壳体 | 1.16 MB | `32a55c1571810c1afc46e11e3cef056fa33942302af5ae6031caadf337d53ae3` |  |
| `cad/stl/gripper_cover.stl` | 夹爪侧盖 | 0.47 MB | `b56600651dc356d81967cf68c49ccd8d5c3dd55857a9b4cb5eba7b8213d602ec` |  |
| `cad/stl/head_back.stl` | 头壳后 | 0.91 MB | `318a5ec0fd1d00d60d4e8535b51f8537b628024622608a02cfca772a00ffd553` |  |
| `cad/stl/head_frame.stl` | 头部骨架 | 0.16 MB | `48a6eaaeac6bee68899f4197af7717a161e799db04ad3748e9f6102eb5cced13` |  |
| `cad/stl/head_front.stl` | 头壳前 | 0.90 MB | `255c174ae3285ab10fa942af90e1289fd60d452142da4840c4e52c887e62b194` |  |
| `cad/stl/lidar_cover.stl` | 雷达预留位盖板 | 0.87 MB | `1952e02aca02c1de45127e0d39dac4dab6a9e82419a048a589d0ecee1c7d1977` |  |
| `cad/stl/light_strip.stl` | 状态灯导光条（透明 PETG） | 0.30 MB | `9d43f47379cd857811f419ee28aaf7ede739f249f1855cd8494d8944cce9826c` |  |
| `cad/stl/mag_posts.stl` | A 面护板（兼磁铁座） | 1.22 MB | `8e5f00473c93d449ac7e1a58f5056fe6d7e3e4845a577c2c33e34eff2dbcf4f3` |  |
| `cad/stl/neck_base.stl` | 颈座 | 1.05 MB | `55ea0e7d16efeb54b3b6f49bfe3547125ccab41f69493e8f55d977e884f56bcb` |  |
| `cad/stl/neck_yoke.stl` | 颈关节 | 0.82 MB | `9ca57bfa4aa870cd5fa0a33bba31d3eb2887f34350a02f9fb7aed7390a1bc6e1` |  |
| `cad/stl/pad_a.stl` | 指垫 TPU | 0.47 MB | `3947e3bc588f0b6fae99c0940531e23daa8358c47c3a2075dd5a3a9c7a01b167` |  |
| `cad/stl/pad_b.stl` | 指垫 TPU | 0.47 MB | `3947e3bc588f0b6fae99c0940531e23daa8358c47c3a2075dd5a3a9c7a01b167` |  |
| `cad/stl/pinion_g.stl` | 小齿轮 m1 z20 | 25 kB | `11f96b8825bad26b09b212abd8218a1068fc751580b63111bb2e09b5eea92b8e` |  |
| `cad/stl/plug_neck.stl` | 插头（颈） | 0.76 MB | `08ba7dcb7fc4ef90149c1239c6247bc128c8bd91c8b325732dcf69e577f6eb4a` | 暂勿打印 |
| `cad/stl/plug_shoulder.stl` | 插头（肩） | 0.74 MB | `81bfc7ccf6a207d2e60d9cb1d2034c788108f37195c71fe472515be04161fbab` | 暂勿打印 |
| `cad/stl/plug_waist.stl` | 插头（腰） | 0.74 MB | `173bb83bb508010fa6dd5c807959cf82608ffbe4d9067aa50dc6d6439af19205` | 暂勿打印 |
| `cad/stl/plug_wrist.stl` | 插头（腕） | 0.76 MB | `4eefbbe0a5f06ad6235ee04fc2a3c4656f90823dce83ae88dfdc9d7954f05e28` | 暂勿打印 |
| `cad/stl/rear_beam.stl` | 后摆桥 | 1.25 MB | `a01be8937c02dff7c00abf57a2fad6afe52505016d716598b54539cc8edd9789` |  |
| `cad/stl/shoulder_case.stl` | 肩座 | 1.39 MB | `30febd41997b9ce513b4220a4b715195ab8a8980d7a6fe17e7956fc42276500c` |  |
| `cad/stl/shoulder_yoke.stl` | 肩关节 | 0.52 MB | `a35d8e4d79e5f26d27f8e0bd63678e7a518c87a64dbdf2848d33bd0a69941c56` |  |
| `cad/stl/socket_cap.stl` | 插座后盖 | 0.30 MB | `75686f37a13b9b5693fae68afbf60484c0fa3282a74710226cc2b04a4d8c8b7f` |  |
| `cad/stl/socket_neck.stl` | 插座（颈） | 0.32 MB | `54e3bc061f304510b0c8347335c8af67f74675fe74fcde437ed8d6815ed7784a` |  |
| `cad/stl/socket_shoulder.stl` | 插座（肩） | 0.32 MB | `62df94a6a2fb370c36efdad5fdd52598530c0dcf311726193dffb00dc1a42237` |  |
| `cad/stl/socket_waist.stl` | 插座（腰） | 0.32 MB | `9931d09b70c72bc1b299a838770b288af612c59580899e78bbe880a9bf4c4b87` |  |
| `cad/stl/socket_wrist.stl` | 插座（腕） | 0.43 MB | `73ff2b8c7573fece409786bf1977f2b616a2db8ba445d5e80efbac14b9b88a0f` |  |
| `cad/stl/teach_button.stl` | 示教键帽 | 0.47 MB | `0e7be837b5fbf343d6c05c0a0f8deedb9c43294ce5aa31189b04e0ca8d674877` |  |
| `cad/stl/tire.stl` | 轮胎 TPU 95A | 0.15 MB | `27ab1ab480c6d4eff7b714c95d346a5ae8cc6fb47448f3db9946cf7188a51a36` |  |
| `cad/stl/upper_arm.stl` | 上臂 | 0.98 MB | `ff5837c81165a7d10757b218538271bcfbe4214faf2bda7de5955009e234d4d2` |  |
| `cad/stl/waist_base.stl` | 腰座（骨架） | 1.26 MB | `410b4a2fcb35c143a813844d38da35394c2810c321f568caeac8e94c68841edc` |  |
| `cad/stl/waist_riser.stl` | 腰座（胯部） | 0.99 MB | `e6e6d738013dad10241a3c011c2cd98960468d78bb19c0bcd06ce974c9c4ce05` |  |
| `cad/stl/wheel_hub.stl` | 轮毂 | 0.51 MB | `adea83204ee77d2519422baeba420786b6ef2efb6d1b7db0f2ebef4d54911cc8` |  |
| `cad/stl/wheel_pod.stl` | 轮舱 | 1.01 MB | `5f6c70a349d51782e386d1ba9d3d83dd51bddc99f22699d69c89d0ef87e16eb0` |  |
| `cad/stl/wrist.stl` | 腕部 | 1.01 MB | `ecf771e4c7925b3e9ae2115583f08fd431f796cfd2aa1c48d7be788756fc7819` |  |
| `cad/stl/wrist_flange.stl` | 腕法兰 | 1.35 MB | `8f688d5633f7dd306e8d3835f962adc0ea43f7b59e358ba7b31988a68c2a7986` |  |
| `cad/dxf/latch_plate_standin_PETG_2mm.stl` | 锁板的 PETG 替代件（仅供试装，正式件是 304 不锈钢切割） | 58 kB | `eed0f20f8cb15f60dd30002b4ac494e0fca15aa4206cd0534cd390b3baadc12b` |  |
