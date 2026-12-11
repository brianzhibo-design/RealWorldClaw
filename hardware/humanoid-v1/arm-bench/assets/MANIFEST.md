# 发布附件清单：单臂台架的 STEP / STL

设计值，未试制、未实测。

STEP 和 STL 不放在仓库里，打包成发布附件 `RWC-B1-cad-exports.zip`（包内路径与下表一致）。这些文件都可以用 `cad/b1.py build` 重新生成（需要先有人形版的 `cad/`，见 `README.md`）。

**暂勿打印**：无。台架版插头 `plug_shoulder` 的走线腔已打通，是第一对接口试打的用件；但整套接口尚未打印验证。

| 文件 | 用途 | 大小 | sha256 | 备注 |
|---|---|---|---|---|
| `step/B1_assembly_ready.step` | 台架整台总装（可装配状态） | 10.21 MB | `182e9bf9ea43b2f9ad7703df68e058219fe7e508a7654270ba325b76389a5efd` |  |
| `step/bench_block.step` | 肩口座 | 0.21 MB | `12e33099f680c40a61369dd599c3f99c619a42d80db64f17e6e324d806df1bd0` |  |
| `step/btn_shoulder.step` | 释放钮（肩） | 99 kB | `bbff3e80f4b575df5e735517f4848104ee593e8a143626a09ee8b05cfa7cbde6` |  |
| `step/btn_wrist.step` | 释放钮（腕） | 99 kB | `1aed700d24520d5fba053ce0c5a2f9af860ef093c2cadaca89d6b6abf34a6eed` |  |
| `step/carriage_a.step` | 滑块 A（带齿条） | 0.18 MB | `0385a88dae2998f6c19292ec3303169aa8b0381cc0677a0186249cd688694dcd` |  |
| `step/carriage_b.step` | 滑块 B（带齿条） | 0.20 MB | `92e67fb43b9b72a2e43003e069fedb7a719c28b0ee8058a0598bc215965d088f` |  |
| `step/ctrl_box.step` | 电控盒 | 0.22 MB | `836d1d1cb02f85d516043f8e0e2c06ef610aa83117bd5c5eedcd5a7c32fdde0f` |  |
| `step/ctrl_lid.step` | 电控盒盖 | 77 kB | `fe1a1d6a4e4125d7be956bbaeaf65b845362caf707300984f40834df3c8282e0` |  |
| `step/estop_box.step` | 急停盒 | 0.12 MB | `3a42bd603ac8612a2f0ea88ba52e472124f5473ce077799f801351e0b371fd31` |  |
| `step/fa_horn_plate.step` | 肘舵盘夹板 | 83 kB | `118bd4381c7c8ef524c2de62bd3a93e6c25c21c9d33ee180e65b11b518a45057` |  |
| `step/finger_a.step` | 力传感手指根 | 0.12 MB | `cc56162218305e0a64e48839613514be25e5477c0051c3e3714e3ea669e8fcf0` |  |
| `step/finger_b.step` | 手指 B | 0.12 MB | `f50b1a66acb6333a5c21a8ff7fd69081cbe43ef885fb5b423b375e8519e6cb5a` |  |
| `step/finger_sheath_a.step` | 力传感手指指套 | 92 kB | `7d25dc3a75e7e256fb913fe2e553304217886d1fdb90d74897bd65a24273f6f6` |  |
| `step/fingertip_a.step` | 力传感手指指尖 | 0.21 MB | `1fc79aefe44525f5a8391ebd08d104ff97a9572bd998585df1f519cd01a8f72b` |  |
| `step/fore_lid.step` | 前臂内侧盖（带腕被动轴） | 72 kB | `6580d0c1a000993d17bfac2bf99a59feaac1db3183e34b591ac64f46aef74b20` |  |
| `step/forearm.step` | 前臂 | 0.38 MB | `e966e40d10a95e52bea0bbd8e434e53a9a4dbe47cbaf25edd0bbf03015b02a52` |  |
| `step/grip_sleeve.step` | 示教握持套 TPU（背面开口，侧向扣上） | 0.48 MB | `1aeab637e5e57d53129dbfa5f8a96925470f1ac38196e2bc9b0a4ebfd5112a74` |  |
| `step/gripper_body.step` | 夹爪壳体 | 0.51 MB | `be51424645f0e6dd41856f2ac96a87c8136b4e780f983aaed1e842074c9577e9` |  |
| `step/gripper_cover.step` | 夹爪侧盖（带 S6 压块） | 0.11 MB | `556b001d6e307e03c4133aac504b5f2a4091661c746816d89fe7417a90633397` |  |
| `step/led_box.step` | LED 同步板盒（正面即靶标黑框） | 1.01 MB | `8720f2d08297cc61a57142baabffe6ca305e4fe7071ef5632c728678c807e54a` |  |
| `step/led_lid.step` | LED 同步板盒盖 | 93 kB | `a89291efaf3009a72f8e6bba21ae2f45eea05f1c142079246bc0f2a4d6749af2` |  |
| `step/mag_posts.step` | A 面护板（兼磁铁座） | 0.25 MB | `a900f0fbe2236e6b91ab8866c019cd76f5dca513e17845ab5be4d0039108f1fc` |  |
| `step/pad_a.step` | 指垫 TPU | 64 kB | `adfc192cd5c85ba7d50da8dffd1067548a0be852601d02d406b0f4f42c8de429` |  |
| `step/pad_b.step` | 指垫 TPU | 64 kB | `78eab73741a3eb7a0ef32617a40642f8bb63c94d19e1ce4d78cd36e5bb29c7ab` |  |
| `step/pinion_g.step` | 小齿轮 m1 z20 | 7 kB | `49bfcbc6c11c590146e2e0597472173525f34b13738da120e957b83f29482b72` |  |
| `step/plug_shoulder.step` | 插头（肩） | 0.23 MB | `42385abfbff9b204f8d4c3bbe9ae7e15768e2ac4d8a2b71c0e2277994fb4898b` |  |
| `step/plug_wrist.step` | 插头（腕） | 0.23 MB | `c2cad90b4759220310b5a0dff3caaf24ccc701c41101bf26650a19b088897126` |  |
| `step/psu_bracket.step` | 电源压板 | 33 kB | `fcc29b1fbe1a64cefd8eef6adc279a638605b7cf85d0126da2021e3267bf5d1c` |  |
| `step/s2_keeper.step` | S2 挡板 | 0.11 MB | `99e99113eb928223595edb7927ff28507174084974b2048e2a04fd0c7fc0f682` |  |
| `step/scene_cam_housing.step` | 场景摄像头壳 | 91 kB | `1629e95b1080e6c00990f8f4270037e76d7b908c517918b1b47d0fb4e1e72094` |  |
| `step/shoulder_body.step` | 肩座本体 | 0.43 MB | `3ddb76deeb8a88b741d7bf1ca806c56596c20bec1705e5715ab7c164f70a5a1b` |  |
| `step/shoulder_cap.step` | 肩座前盖 | 0.26 MB | `a611b181aaf048051da8cb777e07924b4ae162fbfb6fd53ca1b88a6f3e81dfff` |  |
| `step/shoulder_yoke.step` | 肩关节轭架 | 0.25 MB | `d8dfb2fa0950414161f080072649a85d4189f09359892b97882e3a3534b7de73` |  |
| `step/so_cam_clamp.step` | 转接件：腕部相机座（SO-101） | 0.19 MB | `62c79e93f948121db865991b1de150b97128c7e33419efc18aa0ae8a8dc93eee` |  |
| `step/so_clamp_strap.step` | 转接件：夹箍压条（SO-101） | 23 kB | `62085459b446aa983ad63809b9e1a2e6f604b0395ddd5a969f70cb17d3b8bdc3` |  |
| `step/so_force_clamp.step` | 转接件：力觉指座（SO-101） | 98 kB | `d01489307af0fccb555b232f47ea0f3f76c30b2825bc1c7df4f243eb56ce80b6` |  |
| `step/so_force_pad.step` | 转接件：指垫（SO-101） | 0.12 MB | `603319673834e9ae7c4d7be516f7dca69802085a0d2c9d99a1510d945bc5f0dc` |  |
| `step/so_scene_cam.step` | 场景相机壳和 45° 座（SO-101 台架） | 0.10 MB | `2a761adfe37fc511efc4f4219f48145a7def8ad9984d7b318a969af155338ad1` |  |
| `step/socket_cap.step` | 插座后盖 | 48 kB | `1841b38e8ef8463eeec5af4a862a4649f5e99563f0f06210410171a0f020381e` |  |
| `step/socket_shoulder.step` | 插座（肩，编码 180°） | 0.21 MB | `9ba05bf2c3f78c2b9636655eb6a0dc8045603382c9fb5057c426e9304916ed6f` |  |
| `step/socket_wrist.step` | 插座（腕，编码 315°，径向固定） | 0.24 MB | `5684e4fe9f8bc17199b339df243c9c6495a8aa2a41af66af148be1f90c0939a1` |  |
| `step/teach_button.step` | 示教键帽 | 78 kB | `3f8365b5efd59fc67c752464639acaeba8bbc6c139d19d907ed97f1021267c54` |  |
| `step/ua_horn_plate.step` | 上臂舵盘夹板 | 91 kB | `50d53685ad65d02d80e7259c1f790eb2215fbe70feb08006dd014a843d436ea4` |  |
| `step/upper_arm.step` | 上臂 | 0.36 MB | `71b1648d1ab5f1827ed6897c3e20cf12567a092892897fb6f5ebb0320e92d268` |  |
| `step/upper_lid.step` | 上臂内侧盖（带肘被动轴） | 43 kB | `2a2ff4b53c3cc95511238e6bd5687fe346062263e8513723678c65d4415c4144` |  |
| `step/wipe_body.step` | 擦拭模块壳体 | 0.16 MB | `57f113f96d1d46ebe38a3465cafbc4ef540a8f881c39d531e046369acd227cbe` |  |
| `step/wipe_tpu.step` | 顺应软层 TPU | 77 kB | `298296d5126c1d3cfb7c535367cf857fdd2b14246057a5e7ff8c1d71ae6fedc0` |  |
| `step/wr_bearing_plate.step` | 腕轴承夹板 | 54 kB | `42a9a60a09bf0ec2bb436299642ca37b5df373dbbe9b902a4adaea610ce9cd0a` |  |
| `step/wrist.step` | 腕部 | 0.33 MB | `7cbd8c9304c989341816aaa7f554d0e2936c03af1ae0c369c31b9cf0f2c576e0` |  |
| `step/wrist_flange.step` | 腕法兰 | 0.31 MB | `be96c139e6329e5d48fc1055eee5b911e1a5f848fdc0f1bd173de72290c3a8dc` |  |
| `step/wrist_floor.step` | 腕底板 | 0.14 MB | `d97367135d914142719d437c7055aeb9e91e8fba7fe54a3cf683c673853db719` |  |
| `stl/bench_block.stl` | 肩口座 | 0.70 MB | `d4bccad8e3178eedbd24f6ac35d447df2f9e0510ec9529103c22fe830c4c27cc` |  |
| `stl/btn_shoulder.stl` | 释放钮（肩） | 0.39 MB | `abd3394e610e42a9991fe82b21c923b96de8641c92caa8726e2089c22929cc0d` |  |
| `stl/btn_wrist.stl` | 释放钮（腕） | 0.39 MB | `3970709b9edb96f528a0dc33c45d2ecad6e823b1fe41ee7caa2351dd1199e9e5` |  |
| `stl/carriage_a.stl` | 滑块 A（带齿条） | 0.29 MB | `247d4365167073327d544ca618b32c9f09fae05b043a404ade3d1a6cb60355b0` |  |
| `stl/carriage_b.stl` | 滑块 B（带齿条） | 0.28 MB | `8e58bfa3e652757ddafbe10832aa02413b8b94fe8f4332d4d9a81324d75c1090` |  |
| `stl/ctrl_box.stl` | 电控盒 | 0.41 MB | `ba9ed83dcc184773ca120f17b14e274b1c4fbddecf5cb54ef6bc4646df76a1a5` |  |
| `stl/ctrl_lid.stl` | 电控盒盖 | 0.39 MB | `24a137d7656dc30d9a41511e143daebfa768c00398a2dcb9dddda46114c4e35f` |  |
| `stl/estop_box.stl` | 急停盒 | 0.44 MB | `cb195631354485ca3d7d08bf2c8eb9a41d78898e50362e42ac397002eec76e77` |  |
| `stl/fa_horn_plate.stl` | 肘舵盘夹板 | 0.23 MB | `cf6e2aa12590f2348a9fee88dfcc22d23ec0fe4506364d5b94ec5ffd0f337558` |  |
| `stl/finger_a.stl` | 力传感手指根 | 0.46 MB | `19b8aa4d3d4058b4c2e8665f3d222f4f328b6a4b75eb4a315aafe75f23955a7a` |  |
| `stl/finger_b.stl` | 手指 B | 0.43 MB | `0196bb0e7c62cfb763856b6fc05d9afe68c6dae776419ec3bf4ca0877a6ff5b0` |  |
| `stl/finger_sheath_a.stl` | 力传感手指指套 | 0.39 MB | `c12fdb0d8626997991da873affdec5238fbc8586aade2cc977366d256c54ecf3` |  |
| `stl/fingertip_a.stl` | 力传感手指指尖 | 0.46 MB | `8f59118fa77d1eb5cb25bdf356b047bbed7ea9687d3900d026475e1a6dcfb0f1` |  |
| `stl/fore_lid.stl` | 前臂内侧盖（带腕被动轴） | 0.15 MB | `b938432fe4240f41c975dd216cecb7e14284d4558f198d0544f7830460a9e213` |  |
| `stl/forearm.stl` | 前臂 | 0.53 MB | `f8aa6d22d2102c50f5868477c7d8879b66db20f15d42b5e1c5fe74294959ef20` |  |
| `stl/grip_sleeve.stl` | 示教握持套 TPU（背面开口，侧向扣上） | 0.56 MB | `b27bdb7fd49a16703e74e7377c26e400223a19326d1236df8fc368f0df7a7c51` |  |
| `stl/gripper_body.stl` | 夹爪壳体 | 0.74 MB | `fd340ea53a45fb7b847a761202d516b158a60da88ea8bdb08df9c88825016544` |  |
| `stl/gripper_cover.stl` | 夹爪侧盖（带 S6 压块） | 0.35 MB | `46f736e5e76729ae6b481f48365c45387e9445c87b0805c71aac38104776d78b` |  |
| `stl/led_box.stl` | LED 同步板盒（正面即靶标黑框） | 0.54 MB | `e207bc55d6d3446584c8953afdcdb30316f95c1552691517ce18141c7d55f7ad` |  |
| `stl/led_lid.stl` | LED 同步板盒盖 | 0.46 MB | `dbd0c1367dc505421821816451b0c61b4dd3dcc28ed45ed012c3b24036871f1a` |  |
| `stl/mag_posts.stl` | A 面护板（兼磁铁座） | 0.82 MB | `7de34ebe521b2d7a948965b237ada9fc3848bdae6278fea052b06cc4e5448cd0` |  |
| `stl/pad_a.stl` | 指垫 TPU | 0.21 MB | `c3d9f0f0629e36464e57eefed3e4dd1fb5fcd9099dcc137ac209fce39d51d715` |  |
| `stl/pad_b.stl` | 指垫 TPU | 0.21 MB | `c3d9f0f0629e36464e57eefed3e4dd1fb5fcd9099dcc137ac209fce39d51d715` |  |
| `stl/pinion_g.stl` | 小齿轮 m1 z20 | 17 kB | `c83f2f0d4706fd9968dce9d549ec0b7247687c168461e53635645d8faedc3b19` |  |
| `stl/plug_shoulder.stl` | 插头（肩） | 0.50 MB | `cda891551f3e727e635081fc6796150b69a3a5e10d5a92271e4bcb13290b5cc5` |  |
| `stl/plug_wrist.stl` | 插头（腕） | 0.50 MB | `4d87da2cec25a926cdd744ec5722eaaca2a1a67989c6fb67ce0a6f97b133a2a2` |  |
| `stl/psu_bracket.stl` | 电源压板 | 18 kB | `6e47944fe8a26792698d8a51ee7bf15dc17c087fcdaa585b7de3dc0d5f7d50b9` |  |
| `stl/s2_keeper.stl` | S2 挡板 | 0.21 MB | `741a07d68d45c94feda276b6d616841148b04eeebdc5bfbe2be7e59d847f9b61` |  |
| `stl/scene_cam_housing.stl` | 场景摄像头壳 | 21 kB | `3d6b8c802ac5188587c3643b797a932c6f8befe7bf37b37536b0e3eb0b705686` |  |
| `stl/shoulder_body.stl` | 肩座本体 | 0.65 MB | `cba128cfbf3e0d60160e1aa7577697ea2fc5b7b16716c3432509881a6e897b4d` |  |
| `stl/shoulder_cap.stl` | 肩座前盖 | 0.53 MB | `f1cd316b843a6846522f32c03274748451fc4155500d6e162ace5edc2209c5df` |  |
| `stl/shoulder_yoke.stl` | 肩关节轭架 | 0.36 MB | `d631a69e0d24d206bea1c43a1d573f9a0faaf56e548c9a60a640152bf6c7ca59` |  |
| `stl/so_cam_clamp.stl` | 转接件：腕部相机座（SO-101） | 0.26 MB | `c1453eeb9ee649b4e2b7226a0615c36cbbab1648dcbdce88864c6c8a26e4f7eb` |  |
| `stl/so_clamp_strap.stl` | 转接件：夹箍压条（SO-101） | 35 kB | `6c40422b663501adf071d351e3888c255524cf92aa39296ec747c9862aef2222` |  |
| `stl/so_force_clamp.stl` | 转接件：力觉指座（SO-101） | 60 kB | `cfa1052ee3ab850a6eb02dc0ae33f39a51d18ea6a21cb559a23f8fa337c67fee` |  |
| `stl/so_force_pad.stl` | 转接件：指垫（SO-101） | 40 kB | `ff438065f90a90d3bd1df4ac96742c30b156263bb6f57f7bf04fe205f3c08962` |  |
| `stl/so_scene_cam.stl` | 场景相机壳和 45° 座（SO-101 台架） | 89 kB | `be7a6d190fc85d0f64ba8cd5236963cff60b303ce22adfc3f279f2b8e5d3ae8e` |  |
| `stl/socket_cap.stl` | 插座后盖 | 0.20 MB | `ca3124da6723ca3c87b92acfa3cf6622738794fa337a03e117657b4e9ee601ce` |  |
| `stl/socket_shoulder.stl` | 插座（肩，编码 180°） | 0.21 MB | `52a61cc92555adea188802b578509787c2eefe07229119c08da8d6a5c2ff782a` |  |
| `stl/socket_wrist.stl` | 插座（腕，编码 315°，径向固定） | 0.21 MB | `b86ef4f99a2ce25937abc9e823fe4e6053611d5608ab47f6d7b09be79448f3fc` |  |
| `stl/teach_button.stl` | 示教键帽 | 0.21 MB | `51ef3f9a4fa74762169609603f247d76670a0208552b199c2807e4f00d656594` |  |
| `stl/ua_horn_plate.stl` | 上臂舵盘夹板 | 0.23 MB | `1b6ad27772e414d4d7d894c060b6254bf95cdf2adc93b389e3ed987ea97ef878` |  |
| `stl/upper_arm.stl` | 上臂 | 0.55 MB | `e0f2f764b52d5f9e80a462e0a5a927d6228a3df359b41bee2be27ff9a7b48c22` |  |
| `stl/upper_lid.stl` | 上臂内侧盖（带肘被动轴） | 0.14 MB | `bc48f050a78eec2fdf1e1f73ae9038153707569b58ec0f85e51aebef637ac0bb` |  |
| `stl/wipe_body.stl` | 擦拭模块壳体 | 0.54 MB | `9ad1e8fc732b6ebc77b501f22efa9180b6974a1690518c651d3041e5bee92c64` |  |
| `stl/wipe_tpu.stl` | 顺应软层 TPU | 0.39 MB | `d038bdc4f93d89be7f60e6229adcd677b2d4556bbecddb02990217a8f4468273` |  |
| `stl/wr_bearing_plate.stl` | 腕轴承夹板 | 94 kB | `920b09e665d3ca0bcccca3b15995aeac96dbae2d28c028dc4b47611f98478140` |  |
| `stl/wrist.stl` | 腕部 | 0.95 MB | `de403e82af18766b487f0ad319c95f78779ee3b2e1e9c3db87c4aa8708c9a621` |  |
| `stl/wrist_flange.stl` | 腕法兰 | 0.54 MB | `4f7e7bcb019926b28c9a215e9693108e1b1f1364dbfe19c29623b7e6ab82bd1a` |  |
| `stl/wrist_floor.stl` | 腕底板 | 0.58 MB | `9ba97452b3f3d3eacbf24b76bfb4ef34fa2907a1bd7dac0e894b4e29c71adc27` |  |
