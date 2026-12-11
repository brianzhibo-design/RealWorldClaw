#!/bin/bash
# RWC-H1 切片估算：stl/*.stl（打印朝向）-> print-estimates.csv。0.4 喷嘴，0.2 层高，PETG 1.27 g/cm3（TPU 1.21）。
# net_g = 不加支撑的零件净重；print_g = 加 45° 自动支撑后的耗材；print_time = 单件打印时间（PrusaSlicer 估算，普通模式）。
# 受力件（骨架、接口、关节、轮系）4 圈 30% 填充；外壳 3 圈 15%；TPU 轮胎 3 圈 25%，握持套/指垫 2 圈 15%。
PS="${PRUSA_SLICER:-/Applications/PrusaSlicer.app/Contents/MacOS/PrusaSlicer}"
cd "$(dirname "$0")"; mkdir -p build/gcode
one() {
  f="$1"; n=$(basename "$f" .stl); d=1.27; per=3; fill=15%; mat=PETG
  case $n in
    bridge|waist_base|socket_*|plug_*|socket_cap|shoulder_yoke|shoulder_case|upper_arm|forearm|wrist|wrist_flange|neck_yoke|neck_base|head_frame|front_beam|rear_beam|wheel_pod|wheel_hub|carriage_*|pinion_g|finger_*|fingertip_a|btn_*|mag_posts) per=4; fill=30%;;
    tire) d=1.21; per=3; fill=25%; mat=TPU;;
    grip_sleeve|pad_*) d=1.21; per=2; fill=15%; mat=TPU;;
  esac
  OPT="--layer-height 0.2 --first-layer-height 0.2 --perimeters $per --top-solid-layers 5 --bottom-solid-layers 4 --fill-density $fill --fill-pattern gyroid --nozzle-diameter 0.4 --filament-diameter 1.75 --filament-density $d --bed-shape 0x0,256x0,256x256,0x256 --max-print-height 256 --temperature 240 --bed-temperature 80"
  "$PS" --export-gcode $OPT --output "build/gcode/$n.net.gcode" "$f" > "build/gcode/$n.log" 2>&1 || { echo "$n,$mat,SLICE_FAILED,,,"; return; }
  net=$(grep -m1 "; filament used \[g\]" "build/gcode/$n.net.gcode" | sed 's/.*= //')
  SUP="--support-material --support-material-auto --support-material-threshold 45"; case $mat in TPU) SUP="";; esac
  "$PS" --export-gcode $OPT $SUP --output "build/gcode/$n.gcode" "$f" >> "build/gcode/$n.log" 2>&1
  g=$(grep -m1 "; filament used \[g\]" "build/gcode/$n.gcode" | sed 's/.*= //')
  c=$(grep -m1 "; filament used \[cm3\]" "build/gcode/$n.gcode" | sed 's/.*= //')
  t=$(grep -m1 "estimated printing time (normal mode)" "build/gcode/$n.gcode" | sed 's/.*= //')
  echo "$n,$mat,$net,$g,$c,$t"; rm -f build/gcode/$n*.gcode
}
export -f one; export PS
echo "part,material,net_g,print_g,print_cm3,print_time" > print-estimates.csv
ls stl/*.stl | xargs -P 8 -I{} bash -c 'one "$@"' _ {} | sort >> print-estimates.csv
cat print-estimates.csv
