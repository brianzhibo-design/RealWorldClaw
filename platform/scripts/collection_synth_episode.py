#!/usr/bin/env python3
"""生成合成采集包（`rwc-episode/0.1`），可注入丢帧、时间戳乱序、同步偏移、重复包等缺陷。

在 platform/ 目录下运行：

    python scripts/collection_synth_episode.py /tmp/ep-clean --episode-id ep-clean \
        --task-id ctask_xxx --device-id CLAW1-0001 --operator-id op_xxx
    python scripts/collection_synth_episode.py /tmp/ep-drop --episode-id ep-drop ... --drop-video-frames 0.05
    python scripts/collection_synth_episode.py /tmp/ep-sync --episode-id ep-sync ... --sync-offset-ms 25
    python scripts/collection_synth_episode.py /tmp/ep-dup  --episode-id ep-dup  ... --copy-of /tmp/ep-clean

生成逻辑在 api/collection/synth.py；本脚本只是命令行入口。
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from cli.collection_cli import main  # noqa: E402

if __name__ == "__main__":
    sys.exit(main(["synth", *sys.argv[1:]]))
