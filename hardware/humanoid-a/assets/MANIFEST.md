# RWC-H1A 发布附件清单

附件：`RWC-H1A-print-and-cad.zip`（对应 GitHub 发布 `design-drafts-2026-12-h1a`），`2026-12-17` 归档共 `159399543` 字节，sha256 为 `067d9199fe2292ac9f6902d8871af2290648d7a8902ecc4cff38d7ddc302562f`（与下表及文末 9 项更新文件逐字节一致，总条目数 152；GitHub Release 附件上传与标签对齐在发布时执行）。

> **重要打印数量提示（P1 夹爪 `04-0xx`）**：`print/` 下 `RWC-H1A-04-001` 至 `RWC-H1A-04-021`（P1 夹爪及硬/软指尖）文件名末尾的 `_x1` / `_x2` 表示**单只手（per-hand）**数量；制作**完整双臂整机需全部打印 ×2**（即 `04-001/002/003/004/006/007` 各 ×2，`04-005/011/012` 各 ×4，与 `bom/print-plan.csv` 整机数量一致）。选配 `V1`（`04-101/102`）与 `T1`（`04-201/202`）同样为单只手数量。

- `print/`：A 版打印件 STL（文件名带图号和数量，已摆好打印朝向；`04-0xx` 为单只手数量，见上方提示）；`print/H1-base/`：沿用 H1 底座的打印件（插头已打通走线腔）。
- `dxf/`：PC 裁切件展开、锁板切割文件。
- `cad/`、`cad-base/`：生成脚本。
- **2026-12-17 更新（P1 装配修复 + 硬指尖 r2）**：`RWC-H1A-04-001`（`p1_body`）两端增光轴轴向止位凸台（`−x` 盲孔 + `+x` `M2×12 PT` 挡钉 `A57`）；`04-003/004`（滑块 A/B）`A52i` 热熔螺母底孔改 `Φ3.15`；`04-011`（`tip_hard` r2）臂宽 `8.0 mm`、背后让位槽 `1.0 mm`（`R0.50` 切点 `z = 109.5`）、钩深 `0.70`、退出角 `57.99°` 并削平底面满宽贴床（`1.35 × 8.00 mm`）。见 README 已知问题与计算书第 16.10 节；**未打样，首件需实测**。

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
| print/H1-base/shoulder_yoke.stl | 715384 | 72c6c86009888e15… |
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
| print/RWC-H1A-02-004_head_frame_a_x1.stl | 1215084 | b02eebe8956c200b… |
| print/RWC-H1A-02-011_head_front_f1_x1.stl | 9000084 | aec51fbbaf7f0fef… |
| print/RWC-H1A-02-021_head_front_f2_x1.stl | 9999884 | b8f62c8e877dde85… |
| print/RWC-H1A-02-022_eyelid_u_f2_x1.stl | 1500084 | 972932595a8f955e… |
| print/RWC-H1A-02-023_eyelid_l_f2_x1.stl | 1500084 | 721f6d8c1a44ac0b… |
| print/RWC-H1A-02-031_head_front_f3_x1.stl | 9000084 | 02d24e2694d9347f… |
| print/RWC-H1A-03-001_ball_a_x2.stl | 3414084 | e7f68e87f7bacceb… |
| print/RWC-H1A-03-002_ball_b_x2.stl | 3375084 | 63d25407a1accecd… |
| print/RWC-H1A-03-003_upper_arm_a_x2.stl | 2737584 | 7d1d79aefe7d5ea9… |
| print/RWC-H1A-03-004_upper_arm_b_x2.stl | 2781084 | 051da09ac794f891… |
| print/RWC-H1A-03-005_forearm_body_x2.stl | 3732084 | 008cb0b3280aa066… |
| print/RWC-H1A-03-006_forearm_lid_x2.stl | 2266584 | 951c964da15432b4… |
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
| print/RWC-H1A-05-012_pod_x4.stl | 8749984 | 472379836d21a19e… |
| print/RWC-H1A-05-013_pod_cover_x4.stl | 787584 | 77bdf4238c6e947a… |
| print/RWC-H1A-05-014_brg_ring_x4.stl | 750084 | 3d9975b964b32ba1… |
| print/RWC-H1A-05-015_ring_bar_x4.stl | 1909584 | 1c91d06156cec821… |
| print/RWC-H1A-05-017_wheel_adapter_x4.stl | 750084 | ec5e3d8856de0419… |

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
