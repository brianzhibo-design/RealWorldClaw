# RWC-H1A 发布附件清单

附件：`RWC-H1A-print-and-cad.zip`（对应 GitHub 发布 `design-drafts-2026-12-h1a`），`2026-12-18` 归档（含选配 `W-SHIM` 全向轮宽垫片组、`M1` 抬升维护支架与 `README.md` 同步）共 `161881330` 字节，sha256 为 `8167db2a5f87eb8a211672912ac67d5da059e53fae59eaae67d89f5ce7a7e2af`（与下表及文末最新 7 项新增 + 6 项更新共 13 个文件逐字节一致，总条目数 172，含 167 个文件条目 + 5 个目录条目；GitHub Release 附件上传与标签对齐在发布时执行）。

> **重要打印数量提示（P1 夹爪 `04-0xx`）**：`print/` 下 `RWC-H1A-04-001` 至 `RWC-H1A-04-021`（P1 夹爪及硬/软指尖）文件名末尾的 `_x1` / `_x2` 表示**单只手（per-hand）**数量；制作**完整双臂整机需全部打印 ×2**（即 `04-001/002/003/004/006/007` 各 ×2，`04-005/011/012` 各 ×4，与 `bom/print-plan.csv` 整机数量一致）。选配 `V1`（`04-101/102`）、`T1`（`04-201/202`）与 `G1`（`04-301/302`）同样为单只手数量；选配 `J1`（`04-401`）为单件拔指夹具（A/B 两指通用）；选配 `K1`（`04-501/502/503`）为 3 件单件免支撑打印校准试片套件；选配 `W-SHIM`（`05-201..205`）须先购 1 只实物全向轮实测宽与孔距后**仅打印匹配的单种规格 `_x4`（切勿打印全部 5 种）**；选配 `M1`（`05-301`）为 4 件同款抬升维护支架（`_x4` 为整机数量）。

- `print/`：A 版打印件 STL（文件名带图号和数量，已摆好打印朝向；`04-0xx` 为单只手数量，见上方提示）；`print/H1-base/`：沿用 H1 底座的打印件（插头已打通走线腔）。
- `dxf/`：PC 裁切件展开、锁板切割文件。
- `cad/`、`cad-base/`：生成脚本。
- **2026-12-17 更新（P1 装配修复 + 硬指尖 r2）**：`RWC-H1A-04-001`（`p1_body`）两端增光轴轴向止位凸台（`−x` 盲孔 + `+x` `M2×12 PT` 挡钉 `A57`）；`04-003/004`（滑块 A/B）`A52i` 热熔螺母底孔改 `Φ3.15`；`04-011`（`tip_hard` r2）臂宽 `8.0 mm`、背后让位槽 `1.0 mm`（`R0.50` 切点 `z = 109.5`）、钩深 `0.70`、退出角 `57.99°` 并削平底面满宽贴床（`1.35 × 8.00 mm`）。见 README 已知问题与计算书第 16.10 节；**未打样，首件需实测**。
- **2026-12-17 更新（紧固件补孔 + BOM/线束/DFM 同步）**：`shoulder_yoke`、`upper_arm_a/b`（`03-003/004`）、`forearm_lid`（`03-006`）6 处实心 6800 轴端补 `Φ2.5×6.0` 挡钉底孔（`F26`）；`head_frame_a`（`02-004`）屏铜柱底孔改 `Φ3.15`（`F28`）、头部板立柱孔加深至 `5.5 mm`（`F30`）；`F31` 直接复用已有喇叭托 `2×Φ2.2` 通孔（不增新 STL）；同步更新线束/电池/BOM/计算/出图脚本与 `README.md`（共 14 项，见文末明细）。

- **2026-12-18 更新（选配 G1 通用腕座与 J1 拔指夹具）**：新增 `RWC-H1A-04-301`（`g1_body`，PETG 骨白，`Φ64×46`，两级顺次搭桥免支撑出 `Φ6.8` `1/4″-20` 过孔，复用 `plug_wrist`）、`RWC-H1A-04-302`（`g1_pad`，TPU 95A 石墨防滑垫）与 `RWC-H1A-04-401`（`j1_puller`，PETG 骨白单件 0 支撑拔指夹具，`10.43°` 双叉楔面）；同步更新 8 个 `cad/` 生成脚本与 `README.md`（共 3 项新增 + 9 项更新 = 12 项，归档总条目数 `152 → 155`，见文末明细）。
- **2026-12-18 更新（双 6806-2RS 轮端跨距与 F32 臂板基准孔）**：轮端改为每轮双 `6806-2RS`（`30×42×7`，跨距 `S = 17.0 mm`，轮心半径 `175.0 → 194.0 mm`），新增 `RWC-H1A-05-018`（内圈隔套，`×4`）、`RWC-H1A-05-019`（外圈隔套，`×4`）与 `RWC-H1A-05-020`（轮端压盖/轮宽垫片，`×4`），更新 `05-012`（`pod`，`Φ42.1×24.0` 双轴承座与轮罩延伸）与 `05-017`（`wheel_adapter`，`Φ30.00` 过渡配轴颈，取代旧版 `−0.12 mm` 过盈）；肩球前半 `03-001`（`ball_a`，`×2`）新增 2 根 `F32` 臂板基准立柱（`x = 118.0, z = 361.0/409.0`，孔距 `48.0 mm`，`M2×5 PA`）；同步更新 12 个 `cad/` 脚本与 `README.md`（共 3 项新增 + 16 项更新 = 19 项，归档总条目数 `155 → 158`，见文末明细）。
- **2026-12-18 更新（补充线束、散热/坡道校核与 CAD 便携路径）**：新增 `cad/paths_a.py` 与 `cad/smoke_cad.py` 并将全部 17 个含硬编码路径的 A 版脚本切换为便携路径解析（`cad-base/` 零改动）；`bom_a.py` 补入核心板 H 所需 `W06b`（`J6` `+5 V`）、`W07b`（`J7` 急停前 `VBAT` + `ESTOP_SENSE`）、`W09b`（`J8` 确认键 + RGB 灯环）三根估算价线束（`+¥5.5`，整机 `¥9,465 → ¥9,471`）；`calc_a.py` 重算典型/持续/峰值散热（`η = 0.90/0.85`）、`5°`/`10°` 坡道急停滑行及 `15.8 mm` vs `20 mm` 门槛校核；`draw_a.py` 同步更新 `00-000` 总装图参数表；无任何 STL/DXF 改动（共 2 项新增 + 18 项更新 = 20 项，归档总条目数 `158 → 160`，见文末明细）。
- **2026-12-18 更新（选配 K1 打印校准套件与线束位号同步）**：新增 `RWC-H1A-04-501`（`k1_bearing_gauge`，`6806-2RS` 5 阶轴颈 `Φ29.96–30.04` + 3 阶座孔 `Φ42.00/42.10/42.20`，`6.36 g`）、`RWC-H1A-04-502`（`k1_hole_coupon`，8 孔全通 `Φ1.60–4.00` 试片，`3.92 g`）与 `RWC-H1A-04-503`（`k1_ft1_test`，`RWC-FT1` 指尖口测试座，`−y` 朝下，`4.99 g`），3 件均为 `0.00 g` 支撑 PETG（合计 `15.27 g` / `1h 27m 9s` = `1.45 h` / 约 `¥1.15` 估算，不计入整机主 BOM）；新增 `cad/calib_a.py` 并更新 `7` 个 `cad/` 脚本（含 `bom_a.py` 同步 `W06b → J8`、`W07b → J9` 电源板位号，主 BOM 维持 `¥9,471` / `9,470.8` 与 `10,042 g` 不变）及 `README.md`（共 4 项新增 + 8 项更新 = 12 项，归档总条目数 `160 → 164`，见文末明细）。
- **2026-12-18 更新（附带卡扣校核脚本与 README 同步）**：新增 `cad/snap_calc.py`（硬指尖 `04-011` r2 精确 P-Δ 耦合悬臂卡扣独立校核脚本，需 `numpy`，与计算书第 16.10 节一致，零硬编码路径）并同步 `README.md`（6 张重渲染效果图说明、`electronics/` 6/11 项 / 5 个工程索引与 165 条目归档说明）；`render_a.py` / `render_fh.py` 及全部既有 STL/DXF 零改动（共 1 项新增 + 1 项更新 = 2 项，归档总条目数 `164 → 165`，见文末明细）。
- **2026-12-18 更新（选配 W-SHIM 全向轮宽垫片组与 M1 抬升维护支架）**：新增 `RWC-H1A-05-201..205`（`W-SHIM`，`Φ34/Φ10`、`3×Φ3.4 @ R10`，适配 `16/20/25/30/35 mm` 实宽，垫厚 `11.0/9.0/6.5/4.0/1.5 mm` 维持 `RW = 194.0 mm`，按实测单选 1 种 ×4，`0.00 g` 支撑，`×4` `5.88–30.08 g` / `0.82–3.51 h`）与 `RWC-H1A-05-301`（`m1_stand_riser`，`74×56×60.5 mm`，×4，四轮悬空 `32.0 / 27.0 mm`，`±2°` 摆动仍 `≥ 26.79 / 22.78 mm`，`0.00 g` 支撑，×4 `184.52 g` / `16.62 h`）；新增 `cad/base_kits_a.py` 并更新 5 个 `cad/` 脚本与 `README.md`（主 BOM 维持 `¥9,471` / `9,470.8` 与 `10,042 g` 不变，全部既有 STL/DXF 与 `cad/slice_a.sh` 零改动；共 7 项新增 + 6 项更新 = 13 项，归档总条目数 `165 → 172`，见文末明细）。

| 文件 | 字节 | sha256 |
|---|---|---|
| dxf/RWC-H1-06-003_latch_plate_304_2mm.dxf | 16262 | 120af9bf33084563… |
| dxf/RWC-H1A-01-002_chest_pc.dxf | 42348 | 12e987c9c7aeb567… |
| dxf/RWC-H1A-02-003_visor_pc_flat.dxf | 88560 | a70414dd7532ab1f… |
| dxf/RWC-H1A-02-012_visor_pc_f1_flat.dxf | 24085 | f0e1939f4828da5e… |
| print/H1-base/board_frame.stl | 585884 | 419eada79f00acac… |
| print/H1-base/btn_neck.stl | 877084 | f008070a61d4c2f5… |
| print/H1-base/btn_shoulder.stl | 877084 | 778e04a1779fb96f… |
| print/H1-base/btn_waist.stl | 877084 | f5e04a25e51baa86… |
| print/H1-base/btn_wrist.stl | 877084 | cf106f4b8c0a3360… |
| print/H1-base/grip_sleeve.stl | 1111484 | 2f589c3b5df17e13… |
| print/H1-base/mag_posts.stl | 1224884 | 8e5f00473c93d449… |
| print/H1-base/neck_base.stl | 1052884 | 55ea0e7d16efeb54… |
| print/H1-base/neck_yoke.stl | 596284 | 2afba3fb33668b88… |
| print/H1-base/pivot_cap_l.stl | 84484 | 72125f411fed60f1… |
| print/H1-base/pivot_cap_r.stl | 88484 | f034ffb145d57e2a… |
| print/H1-base/plug_neck.stl | 755284 | e43d4d4df7adfacd… |
| print/H1-base/plug_shoulder.stl | 741584 | a6b1f06082aa19d9… |
| print/H1-base/plug_waist.stl | 741484 | ea7857f7050421ab… |
| print/H1-base/plug_wrist.stl | 755284 | 3b9cf4e2b681e34b… |
| print/H1-base/shoulder_yoke.stl | 740584 | f557c256b3e5bf4c… |
| print/H1-base/socket_cap.stl | 303284 | 75686f37a13b9b56… |
| print/H1-base/socket_neck.stl | 322684 | 54e3bc061f304510… |
| print/H1-base/socket_shoulder.stl | 322784 | 62df94a6a2fb370c… |
| print/H1-base/socket_waist.stl | 322584 | 9931d09b70c72bc1… |
| print/H1-base/socket_wrist.stl | 429984 | 73ff2b8c7573fece… |
| print/H1-base/teach_button.stl | 871884 | 569a65a3949f21d3… |
| print/H1-base/waist_base.stl | 1308884 | 021154e550f2f9aa… |
| print/H1-base/wrist_flange.stl | 1347884 | 8f688d5633f7dd30… |
| print/H1-base/yoke_arm_l.stl | 278584 | 153ee9ed61605cd4… |
| print/RWC-H1A-01-001_sternum_x1.stl | 9168084 | 440f8691d35a1dec… |
| print/RWC-H1A-01-003_chest_clamp_x1.stl | 1501584 | d8f7212e42d8f17d… |
| print/RWC-H1A-01-004_clavicle_x1.stl | 2520084 | b9d51eea4a63cf31… |
| print/RWC-H1A-01-005_acromion_L_x1.stl | 1476084 | 02b5357bf0ea55e4… |
| print/RWC-H1A-01-005_acromion_R_x1.stl | 1476084 | d205f19ee28c1c1a… |
| print/RWC-H1A-01-006_rib_u_L_x1.stl | 1629084 | ca6d5455605f3ba4… |
| print/RWC-H1A-01-006_rib_u_R_x1.stl | 1629084 | c4d07eb79072f350… |
| print/RWC-H1A-01-007_rib_l_L_x1.stl | 1501484 | da20e5fd808d7d42… |
| print/RWC-H1A-01-007_rib_l_R_x1.stl | 1501484 | 67486611d9100601… |
| print/RWC-H1A-01-008_scapula_L_x1.stl | 4173084 | fcef9f4acf667bdc… |
| print/RWC-H1A-01-008_scapula_R_x1.stl | 4173084 | 134735927947cf0f… |
| print/RWC-H1A-01-009_spine_x1.stl | 2810984 | 407510d022940970… |
| print/RWC-H1A-01-010_bay_frame_x1.stl | 5163084 | d81d5e9197b1432a… |
| print/RWC-H1A-01-011_drawer_x1.stl | 6397584 | 6b1839a7fe9574e7… |
| print/RWC-H1A-01-012_bridge_a_x1.stl | 1223484 | 4c6afbea18541cab… |
| print/RWC-H1A-02-001_head_front_a_x1.stl | 8442084 | 36dbc884b06a380d… |
| print/RWC-H1A-02-002_head_back_a_x1.stl | 13278084 | 80daa3b9740b3d83… |
| print/RWC-H1A-02-004_head_frame_a_x1.stl | 1246684 | 3969cf4b3edc2960… |
| print/RWC-H1A-02-011_head_front_f1_x1.stl | 9000084 | aec51fbbaf7f0fef… |
| print/RWC-H1A-02-021_head_front_f2_x1.stl | 9999884 | b8f62c8e877dde85… |
| print/RWC-H1A-02-022_eyelid_u_f2_x1.stl | 1500084 | 972932595a8f955e… |
| print/RWC-H1A-02-023_eyelid_l_f2_x1.stl | 1500084 | 721f6d8c1a44ac0b… |
| print/RWC-H1A-02-031_head_front_f3_x1.stl | 9000084 | 02d24e2694d9347f… |
| print/RWC-H1A-03-001_ball_a_x2.stl | 4000084 | 1da649d2088b561a… |
| print/RWC-H1A-03-002_ball_b_x2.stl | 3375084 | 63d25407a1accecd… |
| print/RWC-H1A-03-003_upper_arm_a_x2.stl | 2737584 | 02da3e55cb429919… |
| print/RWC-H1A-03-004_upper_arm_b_x2.stl | 2781084 | ae219f2557ceb72f… |
| print/RWC-H1A-03-005_forearm_body_x2.stl | 3732084 | 008cb0b3280aa066… |
| print/RWC-H1A-03-006_forearm_lid_x2.stl | 2266584 | 557e079c488134b0… |
| print/RWC-H1A-03-007_wrist_body_x2.stl | 3201084 | 91dc2ca0852cfce6… |
| print/RWC-H1A-03-008_wrist_lid_x2.stl | 1678584 | ff00ca9104ace2ee… |
| print/RWC-H1A-04-001_p1_body_x1.stl | 10000084 | 5785fcc5b52836a8… |
| print/RWC-H1A-04-002_p1_cover_x1.stl | 3000084 | d1f71fb957a5b82f… |
| print/RWC-H1A-04-003_p1_carriage_a_x1.stl | 3000084 | 6d6f1de2a2645c18… |
| print/RWC-H1A-04-004_p1_carriage_b_x1.stl | 2999984 | 5d3315ec253c5cce… |
| print/RWC-H1A-04-005_p1_finger_x2.stl | 3000084 | 40cee31df02554ab… |
| print/RWC-H1A-04-006_p1_tip_seat_a_x1.stl | 1999984 | 9e62dbe9ed4d7cda… |
| print/RWC-H1A-04-007_p1_finger_bar_b_x1.stl | 2000084 | dad28a6fce340f3e… |
| print/RWC-H1A-04-011_tip_hard_x2.stl | 3000084 | 0a45a556e9c58421… |
| print/RWC-H1A-04-012_pad_hard_x2.stl | 1500084 | 5d7a3f172eb76424… |
| print/RWC-H1A-04-021_tip_finray_x2.stl | 6000084 | c1b118f9bfe250f2… |
| print/RWC-H1A-04-101_v1_base_x1.stl | 4999984 | a3f8b118f50f3dc2… |
| print/RWC-H1A-04-102_v1_cover_x1.stl | 5999984 | 455e7cfadf45e305… |
| print/RWC-H1A-04-201_t1_body_x1.stl | 5000084 | 137baf6bb4d08543… |
| print/RWC-H1A-04-202_t1_cap_x1.stl | 1000084 | 5c38ea7aa92a5db9… |
| print/RWC-H1A-04-301_g1_body_x1.stl | 2918284 | 81e6a25bbfcb9a46… |
| print/RWC-H1A-04-302_g1_pad_x1.stl | 126884 | 6ae04d2c44c4d4e4… |
| print/RWC-H1A-04-401_j1_puller_x1.stl | 50784 | d66e404a326e13ca… |
| print/RWC-H1A-04-501_k1_bearing_gauge_x1.stl | 1592884 | 334dd605251e7b3e… |
| print/RWC-H1A-04-502_k1_hole_coupon_x1.stl | 751884 | d3360ada4a638264… |
| print/RWC-H1A-04-503_k1_ft1_test_x1.stl | 69084 | f5341d8f8c531683… |
| print/RWC-H1A-05-001_pelvis_l_x1.stl | 6219084 | 0f31fc7ce2b86a39… |
| print/RWC-H1A-05-002_pelvis_r_x1.stl | 11749584 | 02e17cb935904d9c… |
| print/RWC-H1A-05-003_rocker_x1.stl | 2031084 | 29eb515f655c53e0… |
| print/RWC-H1A-05-004_rocker_cap_x1.stl | 750084 | b0cafc21d9768b48… |
| print/RWC-H1A-05-005_belly_x1.stl | 2559084 | da36c4259164460d… |
| print/RWC-H1A-05-006_col_flange_x1.stl | 2395584 | 5902fcc1c28cee6d… |
| print/RWC-H1A-05-007_vertebra_x5.stl | 1081584 | 1b04627f7fec168a… |
| print/RWC-H1A-05-008_disc_x6.stl | 750084 | 06c4660b6c0bfd28… |
| print/RWC-H1A-05-009_leg_a_x4.stl | 2083584 | e58b49e0bb929d3a… |
| print/RWC-H1A-05-010_leg_b_x4.stl | 1989084 | 22f6c1a30df8d16a… |
| print/RWC-H1A-05-011_peg_x8.stl | 750084 | 1b571e85834edb6e… |
| print/RWC-H1A-05-012_pod_x4.stl | 8749484 | 26ba714b8cf54793… |
| print/RWC-H1A-05-013_pod_cover_x4.stl | 787584 | 77bdf4238c6e947a… |
| print/RWC-H1A-05-014_brg_ring_x4.stl | 750084 | 3d9975b964b32ba1… |
| print/RWC-H1A-05-015_ring_bar_x4.stl | 1909584 | 1c91d06156cec821… |
| print/RWC-H1A-05-017_wheel_adapter_x4.stl | 935884 | 5457630b2ddceb69… |
| print/RWC-H1A-05-018_brg_spacer_in_x4.stl | 100884 | 50b119817e3ce1d6… |
| print/RWC-H1A-05-019_brg_spacer_out_x4.stl | 100884 | a5c68d46cbf75990… |
| print/RWC-H1A-05-020_wheel_cap_x4.stl | 303084 | 9617aa87d0a65f7c… |
| print/RWC-H1A-05-201_wshim_w16_x4.stl | 464784 | 8e73115e353ceedd… |
| print/RWC-H1A-05-202_wshim_w20_x4.stl | 465584 | bd9ea6f101a750a7… |
| print/RWC-H1A-05-203_wshim_w25_x4.stl | 466384 | 098a7b752d095889… |
| print/RWC-H1A-05-204_wshim_w30_x4.stl | 465584 | 4b980c7303123c69… |
| print/RWC-H1A-05-205_wshim_w35_x4.stl | 466384 | f3cc23c9b05c2e0a… |
| print/RWC-H1A-05-301_m1_stand_riser_x4.stl | 24484 | 450812e8e9cbc94b… |

## 2026-12-17 归档更新明细（P1 装配修复与硬指尖 r2）

相对 `2026-12-16` 归档，以下 9 个文件已更新并打入本 `2026-12-17` 归档（其余 143 个条目不变，归档总条目数保持 152）：

| 归档内路径 | 字节 | 完整 sha256 | 说明 |
|---|---|---|---|
| print/RWC-H1A-04-001_p1_body_x1.stl | 10000084 | `5785fcc5b52836a81a77388a4284c9314349d9cc270f0290800fd1def55df274` | 两端新增 45° 斜托光轴止位凸台（`−x` 盲孔 + `+x` `A57` 竖直挡钉孔，原 `85548002…`） |
| print/RWC-H1A-04-003_p1_carriage_a_x1.stl | 3000084 | `6d6f1de2a2645c1841984823642733def829342b85b0184aae4d4746fd4b4325` | `A52i` M2.5 热熔螺母底孔 `Φ3.5 → Φ3.15`（原 `3eae2cd6…`） |
| print/RWC-H1A-04-004_p1_carriage_b_x1.stl | 2999984 | `5d3315ec253c5cce31077f18ab826f2133d33ee00c20f6a6dfe11269aa8d966d` | `A52i` M2.5 热熔螺母底孔 `Φ3.5 → Φ3.15`（原 `50b8d853…`） |
| print/RWC-H1A-04-011_tip_hard_x2.stl | 3000084 | `0a45a556e9c584212c2dcf775dc0851c08e082af11a5907de719b88844a27129` | 硬指尖 r2：底面削平满宽贴床 + 卡扣臂 r2（原 `751f5d75…`） |
| cad/hands_a.py | 49927 | `89d7e38f8b4f78f28694cc0302ec275b3df1f150d7aceefc6cd80f75b8e84a43` | 更新 `p1_body`、`carriage`、`TIP`、`tip_socket_cut`、`tip_hard_local` 及注释 |
| cad/draw_a.py | 48336 | `2591ab157a7d1bc5d76e046c9d793362c330798e0a25ce3997c48c440ae8b4bd` | 更新图 `04-000` 装配步骤与 `04-010` 硬指尖 r2 说明 |
| cad/calc_a.py | 33811 | `7b82b865f0f67c6bf94075df416479aee4a8b38f450f52acbb2decdcb07fbf12` | 补算肩侧摆 S2、腕俯仰 S4、腕转 S5 静力矩 |
| cad/bom_a.py | 41587 | `0961094e2509f543cb4481f5b9322c1262263b3784c93cedd72f6d42db390b49` | `F34` 改 `模型`、更新 `B05`/`A52i`、新增 `A57`、同步选配 S3 差价说明 |
| README.md | 6824 | `a71d127b462bd90ad49e45343d5f440ee1ec382929369e7e42ce6747f5f1b434` | 同步 `hardware/humanoid-a/README.md` |

## 2026-12-17 归档更新明细（紧固件补孔与 BOM/线束/DFM 同步）

相对上版 `2026-12-17` 归档，以下 14 个文件已更新并打入本 `2026-12-17` 归档（其余 138 个条目不变，归档总条目数保持 152；3 个 PC 展开 DXF 仅元数据时间戳变化，沿用原归档条目不替换）：

| 归档内路径 | 字节 | 完整 sha256 | 说明 |
|---|---|---|---|
| print/H1-base/shoulder_yoke.stl | 740584 | `f557c256b3e5bf4c32b8ad5ed9ec32d694c101e1044a39436dbdc5678bdab137` | 肩对侧 6800 轴端补 `Φ2.5×6.0` 底孔（`F26`，原 `72c6c860…`） |
| print/RWC-H1A-02-004_head_frame_a_x1.stl | 1246684 | `3969cf4b3edc2960d81f0be44c06126fe65148752955b83ef53f8beeb14ff0b1` | 屏铜柱底孔 `Φ3.5 → Φ3.15`（`F28`）；头部板立柱孔加深至 `5.5 mm`（`F30`）（原 `b02eebe8…`） |
| print/RWC-H1A-03-003_upper_arm_a_x2.stl | 2737584 | `02da3e55cb429919e79621fb2452d2e126569d2f762dc5807f9b03a8bcfc6189` | 肘对侧 6800 轴端补 `Φ2.5×6.0` 底孔前半（`F26`，原 `7d1d79ae…`） |
| print/RWC-H1A-03-004_upper_arm_b_x2.stl | 2781084 | `ae219f2557ceb72f9231c941f9db057be5e609b2d6589b0dcd0325e8b0e7e3be` | 肘对侧 6800 轴端补 `Φ2.5×6.0` 底孔后半（`F26`，原 `051da09a…`） |
| print/RWC-H1A-03-006_forearm_lid_x2.stl | 2266584 | `557e079c488134b08b7b49e8991229c30af73a4303f8677e2a5f124eae990756` | 腕对侧 6800 轴端补 `Φ2.5×6.0` 底孔（`F26`，原 `951c964d…`） |
| cad/arm_a.py | 16608 | `b4c951f455014c46583ac07a3ab4c1e279e828134f47300103d7f9f7b1d9ac77` | 上臂肘轴与前臂腕轴补 `F26` `Φ2.5×6.0` 底孔 |
| cad/bridge_a.py | 5236 | `931053dbafc37bd0ddbe94eeeec48e162fa65dcdc5787309c8955aeece81089f` | `head_frame_a` 修正 `F28`（`Φ3.15`）与加深 `F30`（`5.5 mm`） |
| cad/bom_a.py | 48692 | `b1a8e55abc340efc7a22c8102ccdef70ec5e62c60ddafbc6f43669b95865cbdb` | 补 `W08b`、升级 `W05`/`W06`/`W09`；补电池倍率/BMS/`83.25 Wh`；修正核心板 `¥180` 差额与页价占比；更新 `F24–F33` 与热床/PC 工艺说明 |
| cad/calc_a.py | 36386 | `9d3fcc41ee73b2fb5f1c49beeca35324785e2959cdb19ed6855548f83f79bea0` | 补算 `braking_and_push`（环梁卸荷叠加制动后轮载荷与头顶推力倾覆） |
| cad/codes_a.py | 8575 | `c6a6413a246c61353dad1ed753a3494b2cc35b98a64e49983e063b70bd538189` | `chest_pc` 备注改为 `CNC 铣削/刀裁` |
| cad/draw_a.py | 48379 | `d6c54bce389c7b332ac7326a9124a6efd019b3d86f295fbb409cbddd2e41c0b4` | 图 `01-000` 电池名称更新为 `83.25 Wh` |
| cad/dxf_a.py | 11932 | `5678f4d344a9a581d43203d54359efb9c6f6b8e14438c462759d93c06640bdf5` | 图 `00-004`、`02-110` 去除 PC 激光切割推荐 |
| cad-base/h1_limbs.py | 40155 | `0fff54192e4809d139c99ca04ff89bf965ffdcc91b37cfc30dc075834c704a0d` | `shoulder_yoke` 补 `F26` `Φ2.5×6.0` 底孔 |
| README.md | 7784 | `e99859c28828772dfe85660a78f663ab1490c51dd4eded54be30877a4c254e26` | 同步 `hardware/humanoid-a/README.md` |

## 2026-12-18 归档更新明细（选配 G1 通用腕座与 J1 拔指夹具）

相对上版 `2026-12-17` 归档（152 条目），以下 **12 个文件**（**3 项新增 + 9 项更新**）已打入本 `2026-12-18` 归档；其余 143 个条目不变，归档总条目数为 **155**：

| 变更 | 归档内路径 | 字节 | 完整 sha256 | 说明 |
|---|---|---:|---|---|
| 新增 | print/RWC-H1A-04-301_g1_body_x1.stl | 2918284 | `81e6a25bbfcb9a46c4c79b6961d6050fea6c8906fd36de07d08de9c352d03f31` | 选配 G1 通用腕座本体（PETG 骨白，`Φ64×46`，两级免支撑搭桥，`TCP z = 50.0`） |
| 新增 | print/RWC-H1A-04-302_g1_pad_x1.stl | 126884 | `6ae04d2c44c4d4e4841ba59c12383f6117121ea33ddcef8fdfe3ede694aa37b4` | 选配 G1 顶面防滑垫（TPU 95A 石墨，`Φ39.4×1.5`，嵌入 1.0 深槽） |
| 新增 | print/RWC-H1A-04-401_j1_puller_x1.stl | 50784 | `d66e404a326e13ca49f3096bdaab347971b51c3e8ba8dffa1e5bf6aa8773fe50` | 选配 J1 P1 拔指夹具（PETG 骨白，单件 0 支撑，零紧固件，`10.43°` 双叉楔面） |
| 更新 | cad/hands_a.py | 59193 | `75962ea353df54c51b5d7cd3a8d9b827b2f4214f324ab48049f4e5cddacca9b7` | 新增 `G1`、`J1` 参数与 `build123d` 精确建模函数（`g1_body/pad/id_board/screw`、`j1_puller`） |
| 更新 | cad/codes_a.py | 9016 | `901fd18470cbc09044e398077ff7ec83f1450cef5636a744ad1a7214b5889c72` | 登记 `RWC-H1A-04-301/302/401`、`g1_id_board`、`g1_screw` 图号与材料 |
| 更新 | cad/orient_a.py | 8465 | `db1b10bd86f8fe8fc45cc11f81428fa0bb1002031785151fb973a2511279b8cf` | 新增 `g1_body`、`g1_pad`、`j1_puller` 打印朝向覆盖 |
| 更新 | cad/slice_a.sh | 3188 | `7a2945790365b1197cea5487493c40eb05d919688dce6535e4c0ab40e983bf8c` | `g1_pad` 归入 TPU 切片规则，`g1_body` 归入树状支撑规则 |
| 更新 | cad/bom_a.py | 49803 | `326233e3edf6bd8b2c235c8396fbe23ce7ed6555fa40539a81bfd6ac42672a63` | 新增 `G1 通用腕座` 与 `J1 拔指夹具` 选配套件（整机主 BOM 维持 `¥9,415` 不变） |
| 更新 | cad/calc_a.py | 46410 | `a20998f92caf9033cf2a3c21ab5a11fb873a98c45cc4a664af85f4e481bec290` | 补算 `G1` 全臂关节力矩（`S1–S5`，含 `+50 mm` 质心灵敏度）及 `G1`/`J1` 结构校核 |
| 更新 | cad/ex_fh.py | 11661 | `6b40074c341bab3cabe8f00308319acf5946f838f19fa2c9aa82d52027669123` | 新增 `x_g1`、`x_g1_asm`、`x_j1_side`、`x_j1_front`、`x_j1_iso` 图纸视图场景 |
| 更新 | cad/draw_a.py | 59463 | `c2478515383764fc10b01876d543a3c14d3175ec648b6f4be2c5c01f4c313f23` | 新增图 `RWC-H1A-04-300`（G1 通用腕座）与 `RWC-H1A-04-400`（J1 拔指夹具） |
| 更新 | README.md | 8810 | `4d0f133f1910ffbf452f29d9ca8c1aef85972e6ee00cd9c52b64ea697c6d01f3` | 同步 `hardware/humanoid-a/README.md`（18 张工程图、选配 `G1`/`J1` 说明） |

## 2026-12-18 归档更新明细（双 6806-2RS 轮端跨距与 F32 臂板基准孔）

相对上版 `2026-12-18` 归档（155 条目，`dd2d388c…`），以下 **19 个文件**（**3 项新增 + 16 项更新**）已打入本 `2026-12-18` 归档；其余 139 个条目不变，归档总条目数为 **158**（153 个文件条目 + 5 个目录条目）：

| 变更 | 归档内路径 | 字节 | 完整 sha256 | 说明 |
|---|---|---:|---|---|
| 新增 | print/RWC-H1A-05-018_brg_spacer_in_x4.stl | 100884 | `50b119817e3ce1d6ea5ea2c865d2ffa5e6511fc753ba157fa32acf66154ee5ab` | 6806 内圈隔套（PETG 石墨，`Φ30.2/Φ33.2×10.0`，0 支撑，`1.85 g`） |
| 新增 | print/RWC-H1A-05-019_brg_spacer_out_x4.stl | 100884 | `a5c68d46cbf759901f58130c1cb238abc2932797c386fae4135007522643884f` | 6806 外圈隔套（PETG 石墨，`Φ38.6/Φ41.8×10.0`，0 支撑，`2.51 g`） |
| 新增 | print/RWC-H1A-05-020_wheel_cap_x4.stl | 303084 | `9617aa87d0a65f7c13d356e6fd79c8a940378a43ea5823c0ccd65c7e5f8b823b` | 轮端压盖/轮宽垫片（PETG 石墨，`Φ34×5.0`，`Φ33×0.8` 窄唇，0 支撑，`3.85 g`） |
| 更新 | print/RWC-H1A-03-001_ball_a_x2.stl | 4000084 | `1da649d2088b561a2d8d22b480cac08cbb3bc2658d46dcd630f688e7b6af4e08` | 肩球前半新增 2 根 `F32` 臂板基准立柱（`x=118.0, z=361.0/409.0`，45° 托筋，`Φ1.80×6.5`；原 `e7f68e87…`） |
| 更新 | print/RWC-H1A-05-012_pod_x4.stl | 8749484 | `26ba714b8cf5479337bb9057f03cc55a1a1eb18b70b2d706ae7cb032ff403e54` | 轮舱轴承座延伸至 `u=146..170`（`Φ42.1×24.0`）、轮罩延伸至 `u=220`（原 `47237983…`） |
| 更新 | print/RWC-H1A-05-017_wheel_adapter_x4.stl | 935884 | `5457630b2ddceb69954cc7bfb17bb335fb32c090343fb5f753c187fac3f33f61` | 双 6806 轮毂转接件（`build123d`，`Φ30.00` 过渡配轴颈，`Φ33` 内肩，两级桥接；原 `ec5e3d88…`） |
| 更新 | cad/arm_a.py | 17863 | `4f741008649419a65d3d2898d1f130f8c5d1e5d08c6c949eefc3b30a682ac37a` | `shoulder_ball` 新增 2 根 `F32` `Φ6` 立柱、45° 托筋与 `Φ1.80×6.5` 底孔（避让插头螺母） |
| 更新 | cad/asm_a.py | 8940 | `698f8cacea960e0f40e1c591f30a61c07739122a34af21f53ee8caaddda39574` | 每轮装配外侧 `brg6806_out`、`brg_spacer_in/out` 与 `wheel_cap` |
| 更新 | cad/base_a.py | 42379 | `a49daccf4a687ec8a32d19c97a482957c69b14fa52b7365d77af64fb6e83b80a` | 扩展 `pod` 双轴承座、`brg_ring` 定位，新增 `build123d` `wheel_adapter`/`spacers`/`wheel_cap` |
| 更新 | cad/bom_a.py | 51615 | `35d685078089a87f8b4c210c4eeb4b27e63437f4ebf942e8450e39864b5dc39f` | `B02` `4→8`、`A10` `M3×50`、`F07` 过孔、`F24` `24→8`、`F32` 标 `模型`、更新全向轮宽与 `F33` 说明 |
| 更新 | cad/calc_a.py | 50129 | `63722d8837384a6134e783fd044beea6347a2542c654af68e508f7de64b2c8e3` | 新增 `wheel_bearings` 双 6806 跨距支反力（静/制动扭转/2 g 冲击/外排滚子）vs SKF `C_r/C_0` |
| 更新 | cad/check_wheel.py | 2233 | `9747437de72d5eb2f0d8fe4d8f3b8af042e7a70295c40ff589d8f08ec1fdbc57` | 轮端干涉脚本覆盖双 `6806`、内外隔套、压盖与滚子 |
| 更新 | cad/codes_a.py | 9196 | `cfda3a60b998dcbc84b126f3f64130efb095dbdc34d44c14278a4112f23a0754` | 登记 `RWC-H1A-05-018/019/020` 图号与材料 |
| 更新 | cad/draw_a.py | 62727 | `529cbc1ba4c1c63e5240fc3f309da71f4a91068743c4b718122a63d071e0977a` | 更新 `00-000` 轮心距、`00-002` 螺钉、`03-000` 臂板立柱说明、`05-100` BOM 与 `1:1.25` 轮端剖面 |
| 更新 | cad/ex_a.py | 9884 | `a4afbe00a05d9fad1728b9994794f19cb8c97e102e3611227842c97a56ec9dea` | 更新 `x_corner` 轮端爆炸序列（含双 `6806`、内外隔套与压盖） |
| 更新 | cad/orient_a.py | 8755 | `30b1a1d55e32ae610a618d69261ec3e7e2b0338fcaeecf89cbbf71d88c788441` | 新增 4 件轮端打印朝向覆盖并合并 `build/*_parts.json` 数量 |
| 更新 | cad/params.py | 4881 | `13af4ea816663eff60f97940f19b1cd164a324a5dbf03ee47429dc43382a90b6` | `RW = 175.0 → 194.0`、`POD` 双轴承座/跨距/隔套/压盖/轮罩参数 |
| 更新 | cad/sect_a.py | 17430 | `757dd1a0b5f15d78de9e0ef365279dda4c8a37361316c221b563068d7ac71a87` | 优先加载较新 A 版网格，扩展 `A-A` 剖面与标注至 `u = 226` |
| 更新 | README.md | 10675 | `e6e934b19ed34b91738736a8c87dba8a62a3b9857f031d9a1678aae2fb075fb9` | 同步 `hardware/humanoid-a/README.md`（含双 6806 轮端、`F32` 与核心板 H 原理图草案入口） |

## 2026-12-18 归档更新明细（补充线束、散热/坡道校核与 CAD 便携路径）

相对上版 `2026-12-18` 归档（158 条目，`67b50814…`），以下 **20 个文件**（**2 项新增 + 18 项更新**）已打入本 `2026-12-18` 归档（共 `160668949` 字节，sha256 为 `7c4202c5a2359bea0dd192f746eb0c67bedb3c322a9390b3abccc13581d433b9`）；其余 140 个条目不变，无 STL/DXF 改动，归档总条目数为 **160**（155 个文件条目 + 5 个目录条目）：

| 变更 | 归档内路径 | 字节 | 完整 sha256 | 说明 |
|---|---|---:|---|---|
| 新增 | cad/paths_a.py | 4466 | `4e96457faf58000bfb2ab3daf9b20301b38a63526f031007570c6e918d2e087a` | 新增标准库便携路径解析器（`RWC_CAD_BASE` → `../cad-base` → `../h1d/cad`；支持 `RWC_H1A_CAD_BASE`/`RWC_H1_BOM`/`RWC_H1_V2`/`DECI_SRC`） |
| 新增 | cad/smoke_cad.py | 10222 | `399da364d3369c9ab25ec7f4de7fcf9753dcff084d61d5d141db7fe9b222706c` | 新增便携路径与冒烟检查脚本（全量临时目录编译、无副作用导入、可选 `--require-full` 复跑 `calc_a`/`bom_a`、`cad-base/` SHA-256 零改动校验） |
| 更新 | cad/asm_a.py | 10017 | `fbc5bf4afc8726a63ea6fa337fd1a587f1369ea32f343dc5fba7e6ad7ad6410f` | 改用 `paths_a` 定位底座目录与 `v2.json`；内置 40/8 项 `v2` 回退表并在 `v2.json` 存在时断言一致（原 `698f8cac…`） |
| 更新 | cad/bom_a.py | 53646 | `8f1d397c0dac6e198a9bbf5d2a8a744d467d5429d313aabec9e8f8e980c484d0` | 改用 `paths_a`；新增 `W06b`（`J6` `+5 V`）、`W07b`（`J7` 急停前 `VBAT` + `ESTOP_SENSE`）、`W09b`（`J8` 确认键 + RGB 灯环）三根线束（单价均为估算，`+¥5.5`）（原 `35d68507…`） |
| 更新 | cad/bridge_a.py | 5285 | `87ab4a5c909af99e1199c792159be1190e2ceda7d67e958c6c74af8e1de58578` | 改用 `paths_a.cad_base_dir` 替换硬编码底座路径（原 `931053db…`） |
| 更新 | cad/calc_a.py | 54362 | `7d7987d0cef28eac1ee0c85ac95adf377bfd27c0fa1b236df1cc2aa9cb3ab124` | 改用 `paths_a`；重算躯干典型/持续/峰值散热（`η=0.90/0.85` 与半堵灵敏度）、`5°`/`10°` 坡道急停自由滑行（临界 `2.29°`）及 `15.8 mm` vs `20 mm` 门槛校核（原 `63722d88…`） |
| 更新 | cad/check_a.py | 4386 | `5edb26ffdebd5dff581351ce4097371a5af3644305aa032be1bd37f54b85f12a` | 改用 `paths_a.cad_base_dir` 替换硬编码底座路径（原 `d6d5dbbd…`） |
| 更新 | cad/check_deci.py | 3531 | `8e176569417c6651ccd648102da9e0cfada6fc2c98a0b412031be221def474d2` | 改用 `paths_a.a_parts_dir` 替换硬编码正式网格路径（原 `4154e240…`） |
| 更新 | cad/check_head.py | 2468 | `cb07eb9da2812362173795485a89b24f2e0565489bd04b94fac87d2511d211dd` | 改用 `paths_a.cad_base_dir` 与脚本绝对基准路径替换相对路径（原 `ab6023d7…`） |
| 更新 | cad/deci_a.py | 1680 | `e205d958cd0b4353cc1a10a64ae8f1bff2b27df4e87571f9a836a2968406125c` | 改用 `paths_a.a_parts_dir` 替换硬编码正式网格路径（原 `eb12424d…`） |
| 更新 | cad/draw_a.py | 62900 | `8415e8c17faad2b3f3fe493d7b01cef1e75503bf7fc91fbccc89873de4f590da` | 改用 `paths_a.cad_base_dir`；更新 `00-000` 总装图参数表最低离地（`过坎 ≤ 15.8，不越 20`）与散热温升区间（原 `529cbc1b…`） |
| 更新 | cad/dxf_a.py | 11944 | `10dc74a3cac50328d03b2173fdebf3f4477e5f804f53366e4a4f11941cc8b0f5` | 改用 `paths_a.cad_base_dir` 替换硬编码底座路径（原 `5678f4d3…`） |
| 更新 | cad/ex_a.py | 9879 | `3cd1a662df87d5d06a4960438b40ef4e20a8c7edd2c1715d9ae8c2c55f2e890a` | 改用 `paths_a.cad_base_dir` 替换硬编码底座路径（原 `a4afbe00…`） |
| 更新 | cad/ex_fh.py | 11656 | `c137cb9b5c9f71664a28399242bc14ba87f43530003a65d614305a45c5bcd1ab` | 改用 `paths_a.cad_base_dir` 替换硬编码底座路径（原 `6b40074c…`） |
| 更新 | cad/orient_a.py | 8733 | `3306bd1b5589442c8118a4fa61e0a0f71905fea38a41f7c91d0f5f731ebc1339` | 改用 `paths_a.a_build_roots` 合并 `build/*_parts.json`（原 `30b1a1d5…`） |
| 更新 | cad/pose_a.py | 900 | `f5b807577822be9411cc5fffc42e225e9dfe15f2fb31aacc791260f6f859c713` | 改用 `paths_a.cad_base_dir` 替换硬编码底座路径（原 `76c70172…`） |
| 更新 | cad/render_a.py | 6309 | `42dc9e6d4813b016e5ea1c3f9fa573be55e681909a6b1c0f124b9d43eda14360` | 改用 `paths_a.cad_base_dir` 替换硬编码底座路径（原 `76aa7410…`） |
| 更新 | cad/render_ex.py | 6936 | `cf5aacc9973695070fb79fbab80f9f38ec929b198801fdb2fc6a1bb044d8cfa5` | 改用 `paths_a.cad_base_dir` 替换硬编码底座路径（原 `155966bf…`） |
| 更新 | cad/sect_a.py | 17301 | `17e4db23b92fc7ac5a6014076a8e67ef038e90a4bb666ecd342f15dded3e847e` | 改用 `paths_a` 替换硬编码底座与正式网格路径（原 `757dd1a0…`） |
| 更新 | README.md | 13479 | `2cb37f0c2d948c851944328b480a3dff715c6bd1d6307772371dd5a90978420c` | 同步 `hardware/humanoid-a/README.md`（BOM/线束、G1 无源识别板、散热/坡道/20 mm 门槛与便携脚本冒烟说明）（原 `e6e934b1…`） |

## 2026-12-18 归档更新明细（选配 K1 打印校准套件与线束位号同步）

相对上版 `2026-12-18` 归档（160 条目，`7c4202c5…`），以下 **12 个文件**（**4 项新增 + 8 项更新**）已打入本 `2026-12-18` 归档（共 `161260624` 字节，sha256 为 `d4f494accc8ed0deffa592b0ba0a7d006ed12dd365390c8fea42477e0a898fb6`）；其余 152 个条目不变，既有 STL/DXF 零改动，归档总条目数为 **164**（159 个文件条目 + 5 个目录条目）：

| 变更 | 归档内路径 | 字节 | 完整 sha256 | 说明 |
|---|---|---:|---|---|
| 新增 | print/RWC-H1A-04-501_k1_bearing_gauge_x1.stl | 1592884 | `334dd605251e7b3ecf724af08b5c3dc648db2de1c028ef86c642f2c15ba0696d` | 选配 K1 `6806-2RS` 轴承配合规（PETG 骨白，5 阶轴颈 + 3 阶座孔，0 支撑，`6.36 g` / `28m 46s`） |
| 新增 | print/RWC-H1A-04-502_k1_hole_coupon_x1.stl | 751884 | `d3360ada4a6382641769233d220a8a41fad5420814c7ef56173c5f0021e7d879` | 选配 K1 热熔螺母与底孔试片（PETG 骨白，8 孔全通 `Φ1.60–4.00`，浅刻 1–8，0 支撑，`3.92 g` / `30m 14s`） |
| 新增 | print/RWC-H1A-04-503_k1_ft1_test_x1.stl | 69084 | `f5341d8f8c53168394d5c04d75f12f7b8b67d76fd42ff64f9961cf18069a8563` | 选配 K1 `RWC-FT1` 测试座（PETG 骨白，`−y` 朝下，配 `04-011` r2 与 `J1`，含 `Φ4` 拉力孔，0 支撑，`4.99 g` / `28m 9s`） |
| 新增 | cad/calib_a.py | 22078 | `0e7881c45fd86dc4b7fcf47465a303bdd17ae5fc3d8852ae22c20a4c18f3afc8` | 新增 `K1` 校准套件 `build123d` 建模、干净 80 字节 STL 头写入与纯 NumPy 射线/B-Rep 校验脚本（复用 `paths_a`） |
| 更新 | cad/bom_a.py | 54337 | `2d51e5e7a48931dd5050538e7c24d32dcdf2503a5dc4975825e97edc2dd9201e` | 同步 `W06b → 电源板 J8`、`W07b → 电源板 J9`；新增 `K1 打印校准套件` 选配条目（主 BOM 维持 `¥9,471` 不变）（原 `8f1d397c…`） |
| 更新 | cad/codes_a.py | 9530 | `bdde3dbe7fac7359bda1e2e30bdbad364e9c2eff5b76d68fb4433f4f10c98323` | 登记 `RWC-H1A-04-501/502/503` 图号、名称与备注（原 `cfda3a60…`） |
| 更新 | cad/draw_a.py | 78439 | `a3454babbedfc39fcda9d1be01c22a7213d246a9f8f867b96cda74846c93bda3` | 新增图 `RWC-H1A-04-500`（K1 打印校准套件 A3 工程图）（原 `8415e8c1…`） |
| 更新 | cad/ex_fh.py | 13059 | `fb382c39bf1f96ff65e79737d06c0b15eb4e6630c7b57fa476845881169785d5` | 新增 `x_k1_iso`（3 件打印朝向轴测）与 `x_k1_mate`（与硬指 r2 / J1 配合）图纸视图场景（原 `c137cb9b…`） |
| 更新 | cad/hands_a.py | 60349 | `91edb1961cb77deeea0146c20630108542a511821854bf610e861beb3356233c` | 登记 `k1_bearing_gauge`/`k1_hole_coupon`/`k1_ft1_test`（懒加载 `calib_a`）并支持 `ang_tol` 参数（原 `75962ea3…`） |
| 更新 | cad/orient_a.py | 9053 | `9c18dafedb5b1fd276bb0f877ebe7af9871d25d8a8c3bd7fa4a784139aabb877` | 新增 `K1` 3 件朝向覆盖（保持轴对齐），支持按参数子集增量合并 `orient.json`（原 `3306bd1b…`） |
| 更新 | cad/slice_a.sh | 3203 | `126eb8614ce6d21c196a6e3238c0ebc53f39a2ace6286a13e683ae55affb6009` | 将 `k1_hole_coupon` 归入 3 圈 15% 填充规则（`04-501`/`04-503` 保持 4 圈 30%）（原 `7a294579…`） |
| 更新 | README.md | 14430 | `2bd7c9154daa587538625bce0120327ae6f9bef1629263994c7114ddd9a863ff` | 同步 `hardware/humanoid-a/README.md`（19 张工程图、选配 `K1`、`electronics/` 11 板索引与 `W06b/W07b` 位号）（原 `2cb37f0c…`） |

## 2026-12-18 归档更新明细（附带卡扣校核脚本与 README 同步）

相对上版 `2026-12-18` 归档（164 条目，`d4f494ac…`），以下 **2 个文件**（**1 项新增 + 1 项更新**）已打入本 `2026-12-18` 归档（共 `161269029` 字节，sha256 为 `b8319ef4565b377a6ffc53438c6e6ebd970562e6c15013859ae9593c075b22ac`）；其余 163 个条目不变，既有 STL/DXF 零改动，归档总条目数为 **165**（160 个文件条目 + 5 个目录条目）：

| 变更 | 归档内路径 | 字节 | 完整 sha256 | 说明 |
|---|---|---:|---|---|
| 新增 | cad/snap_calc.py | 24118 | `a6496d387d94342fa34f6dd18b8a84bab77f2efbc202032c801b5ed1d1c64a3f` | 硬指尖 `04-011` r2 精确 P-Δ 耦合卡扣校核脚本（与计算书第 16.10 节一致，需 `numpy`，零硬编码路径，可独立运行） |
| 更新 | README.md | 15393 | `f2ad53a775f3ec09781d04127de3701dd09ae044c84e216ba1508cb697da53f3` | 同步 `hardware/humanoid-a/README.md`（6 张重渲染效果图、`electronics/` 6/11 项 / 5 工程与 `cad/snap_calc.py` 165 条目说明）（原 `2bd7c915…`） |

## 2026-12-18 归档更新明细（选配 W-SHIM 全向轮宽垫片组与 M1 抬升维护支架）

相对上版 `2026-12-18` 归档（165 条目，`b8319ef4…`），以下 **13 个文件**（**7 项新增 + 6 项更新**）已打入本 `2026-12-18` 归档（共 `161881330` 字节，sha256 为 `8167db2a5f87eb8a211672912ac67d5da059e53fae59eaae67d89f5ce7a7e2af`）；其余 159 个条目不变（含 `cad/slice_a.sh` 权限 `0o100755`），既有 STL/DXF 零改动，归档总条目数为 **172**（167 个文件条目 + 5 个目录条目）：

| 变更 | 归档内路径 | 字节 | 完整 sha256 | 说明 |
|---|---|---:|---|---|
| 新增 | print/RWC-H1A-05-201_wshim_w16_x4.stl | 464784 | `8e73115e353ceedd8a953eb9dd79f3948c3ca5a4812255d0323520aaf2ae952f` | 选配 W-SHIM 垫片（适配 16 mm 轮，t11.0，配 M3×40，单选 ×4，0 支撑，`7.52 g` / `52m 38s`/片） |
| 新增 | print/RWC-H1A-05-202_wshim_w20_x4.stl | 465584 | `bd9ea6f101a750a7004ed60f5780af4b40ccb03bf6dbca6c5f1ee3479f7a28f4` | 选配 W-SHIM 垫片（适配 20 mm 轮，t9.0，配 M3×40，单选 ×4，0 支撑，`6.32 g` / `44m 29s`/片） |
| 新增 | print/RWC-H1A-05-203_wshim_w25_x4.stl | 466384 | `098a7b752d095889e29bb13ba3054386f39197b47042c30cbdf83ca0187839e1` | 选配 W-SHIM 垫片（适配 25 mm 轮，t6.5，配 M3×40，单选 ×4，0 支撑，`4.74 g` / `33m 47s`/片） |
| 新增 | print/RWC-H1A-05-204_wshim_w30_x4.stl | 465584 | `4b980c7303123c69a8333be86b8ccbaeb35d4640d28947113edccde9d9fad5c5` | 选配 W-SHIM 垫片（适配 30 mm 轮，t4.0，配 M3×45，单选 ×4，0 支撑，`3.30 g` / `24m 16s`/片） |
| 新增 | print/RWC-H1A-05-205_wshim_w35_x4.stl | 466384 | `f3cc23c9b05c2e0a6f5905d91df4c13125679c2975d35613d0bfeb35a12b5a61` | 选配 W-SHIM 垫片（适配 35 mm 轮，t1.5，配 M3×45，单选 ×4，0 支撑，`1.47 g` / `12m 16s`/片） |
| 新增 | print/RWC-H1A-05-301_m1_stand_riser_x4.stl | 24484 | `450812e8e9cbc94b7ae1b58337501cf3423bc62ffde4c2b949687a12f38c3506` | 选配 M1 抬升维护支架（`74×56×60.5 mm`，×4，悬空 32/27 mm，0 支撑，`46.13 g` / `4h 9m 18s`/件） |
| 新增 | cad/base_kits_a.py | 34727 | `55267b51a3e31afbba019fcb1277e487e98f094dc7946fe2adbdcf35d7b6e885` | 新增 W-SHIM 与 M1 `build123d` 建模、Workbench 视图导出与射线/SDF/±2° 摆动/静载倾覆校验脚本（复用 `paths_a`） |
| 更新 | cad/base_a.py | 43347 | `20fb039a5611d03cbcc960c6274eeb8bc43d74fa2fa5e72a4ee5c8202bedeb9c` | 懒加载登记 `wshim_w16..w35` 与 `m1_stand_riser` 选配件（原 `a49daccf…`） |
| 更新 | cad/bom_a.py | 56417 | `363ee4fba11b0a44e37aefec5a3afc45c24b8571e45206c47cf2c61f464edbc6` | 新增 `W-SHIM`（单选上限 `¥2.3`）与 `M1`（`¥13.8`）选配条目，主 BOM 维持 `¥9,471` 不变（原 `2d51e5e7…`） |
| 更新 | cad/codes_a.py | 10295 | `054d2e5fdf86501c43f059405f2cdfc5c40200ee278513aada684da3cac1eebd` | 登记 `RWC-H1A-05-201..205` 与 `RWC-H1A-05-301` 图号、名称与备注（原 `bdde3dbe…`） |
| 更新 | cad/draw_a.py | 101143 | `3c500e7c5b69e5300c9380291dc9422ce5593dacc562b0c46f067f5b52b0df83` | 新增图 `RWC-H1A-05-200`（W-SHIM）与 `RWC-H1A-05-300`（M1）A3 工程图（原 `a3454bab…`） |
| 更新 | cad/orient_a.py | 9299 | `351611c6dd38ee303dd8242b57c0fc7b6cb388bdeec681f4e9fe97aee6c08c72` | 新增 `wshim_*` 与 `m1_stand_riser` 朝向覆盖并保持轴对齐（原 `9c18dafe…`） |
| 更新 | README.md | 16980 | `1b5701a499e3eae235f406f7e960d5a06a0f46aa700dcc8266561d86a5b80c19` | 同步 `hardware/humanoid-a/README.md`（21 张工程图、`11/11` 电路板草案、W-SHIM/M1 与 172 条目说明）（原 `f2ad53a7…`） |
