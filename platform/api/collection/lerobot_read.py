"""离线读 LeRobot 数据集目录（v2.0 / v2.1 / v3.0），只读元数据、parquet 和 mp4，**不运行数据集里带的任何代码**
（不 import 加载脚本、不 pickle）。依赖 numpy、pyarrow；解视频用 OpenCV（可选，没有就只做元数据与数值）。

两种布局：
- v2.x：`meta/episodes.jsonl` 每行一条（episode_index、tasks、length）；每条一个 parquet
  `data/chunk-XXX/episode_NNNNNN.parquet`，每条每路相机一个 mp4 `videos/chunk-XXX/<视频键>/episode_NNNNNN.mp4`；
- v3.0：`meta/episodes/chunk-XXX/file-YYY.parquet` 一行一条，带它所在的数据文件和每路视频的文件与起止时间；
  数据与视频都是很多条合并成一个大文件。

字段名取自 LeRobot 的发布版约定（info.json 的 `data_path`、`video_path` 模板、`features`）；**没有逐版本对照源码**，
读不到预期字段时抛 `LeRobotReadError` 并说明缺什么，不猜。
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

import numpy as np


class LeRobotReadError(RuntimeError):
    pass


@dataclass
class VideoRef:
    key: str  # 如 observation.images.laptop
    path: str  # 相对数据集根目录
    from_ts: float = 0.0  # 在文件里的起点（秒）；v2 恒为 0
    to_ts: Optional[float] = None  # 终点（秒）；v2 为 None（整个文件）


@dataclass
class EpisodeRef:
    index: int
    length: int
    tasks: list[str]
    data_path: str
    videos: dict[str, VideoRef] = field(default_factory=dict)


def _names(feature: dict) -> list[str]:
    names = feature.get("names")
    if isinstance(names, dict):  # 例如 {"motors": [...]}
        for v in names.values():
            if isinstance(v, list):
                return [str(x) for x in v]
        return []
    if isinstance(names, list):
        return [str(x) for x in names]
    return []


def _fmt(template: str, **kw) -> str:
    return template.format(**kw)


class LeRobotData:
    def __init__(self, root: str | Path) -> None:
        self.root = Path(root)
        info_path = self.root / "meta" / "info.json"
        if not info_path.is_file():
            raise LeRobotReadError(f"{info_path} 不存在")
        self.info = json.loads(info_path.read_text(encoding="utf-8"))
        self.version = str(self.info.get("codebase_version", ""))
        if not (self.version.startswith("v2") or self.version.startswith("v3")):
            raise LeRobotReadError(f"不支持的 codebase_version：{self.version!r}")
        self.v3 = self.version.startswith("v3")
        self.fps = float(self.info["fps"])
        self.robot_type = self.info.get("robot_type")
        feats = self.info.get("features", {})
        for need in ("observation.state", "action"):
            if need not in feats:
                raise LeRobotReadError(f"features 里没有 {need}")
        self.features = feats
        self.state_names = _names(feats["observation.state"])
        self.action_names = _names(feats["action"])
        self.state_dim = int((feats["observation.state"].get("shape") or [len(self.state_names)])[0])
        self.action_dim = int((feats["action"].get("shape") or [len(self.action_names)])[0])
        self.video_keys = [k for k, v in feats.items() if v.get("dtype") == "video"]
        self.episodes: list[EpisodeRef] = self._read_episodes()
        self._cache: dict[str, dict] = {}

    # ── 元数据 ──
    def _read_episodes(self) -> list[EpisodeRef]:
        if not self.v3:
            return self._read_episodes_v2()
        return self._read_episodes_v3()

    def _read_episodes_v2(self) -> list[EpisodeRef]:
        p = self.root / "meta" / "episodes.jsonl"
        if not p.is_file():
            raise LeRobotReadError("v2 数据集缺 meta/episodes.jsonl")
        chunks = int(self.info.get("chunks_size", 1000))
        dp, vp = self.info["data_path"], self.info.get("video_path")
        out = []
        for line in p.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            r = json.loads(line)
            i, chunk = int(r["episode_index"]), int(r["episode_index"]) // chunks
            vids = (
                {k: VideoRef(k, _fmt(vp, episode_chunk=chunk, video_key=k, episode_index=i)) for k in self.video_keys}
                if vp
                else {}
            )
            out.append(
                EpisodeRef(
                    i,
                    int(r["length"]),
                    list(r.get("tasks") or []),
                    _fmt(dp, episode_chunk=chunk, episode_index=i),
                    vids,
                )
            )
        return out

    def _read_episodes_v3(self) -> list[EpisodeRef]:
        import pyarrow.parquet as pq

        files = sorted((self.root / "meta" / "episodes").rglob("*.parquet"))
        if not files:
            raise LeRobotReadError("v3 数据集缺 meta/episodes/*.parquet")
        dp, vp = self.info["data_path"], self.info.get("video_path")
        out = []
        for f in files:
            t = pq.read_table(f)
            cols = t.column_names
            for need in ("episode_index", "length", "data/chunk_index", "data/file_index"):
                if need not in cols:
                    raise LeRobotReadError(f"{f.name} 缺列 {need}")
            rows = t.to_pylist()
            for r in rows:
                vids = {}
                for k in self.video_keys:
                    if f"videos/{k}/chunk_index" in r and vp:
                        vids[k] = VideoRef(
                            k,
                            _fmt(
                                vp,
                                video_key=k,
                                chunk_index=r[f"videos/{k}/chunk_index"],
                                file_index=r[f"videos/{k}/file_index"],
                            ),
                            float(r.get(f"videos/{k}/from_timestamp") or 0.0),
                            None if r.get(f"videos/{k}/to_timestamp") is None else float(r[f"videos/{k}/to_timestamp"]),
                        )
                tasks = r.get("tasks") or []
                out.append(
                    EpisodeRef(
                        int(r["episode_index"]),
                        int(r["length"]),
                        [str(x) for x in tasks],
                        _fmt(dp, chunk_index=r["data/chunk_index"], file_index=r["data/file_index"]),
                        vids,
                    )
                )
        out.sort(key=lambda e: e.index)
        return out

    # ── 数据 ──
    def _load_file(self, rel: str) -> dict:
        if rel in self._cache:
            return self._cache[rel]
        import pyarrow.parquet as pq

        path = self.root / rel
        if not path.is_file():
            raise LeRobotReadError(f"数据文件不存在：{rel}")
        t = pq.read_table(path, columns=["timestamp", "frame_index", "episode_index", "observation.state", "action"])
        out = {}
        for k in ("timestamp", "frame_index", "episode_index"):
            out[k] = t.column(k).to_numpy().astype(np.float64 if k == "timestamp" else np.int64)
        for k in ("observation.state", "action"):
            col = t.column(k).combine_chunks()
            n = len(col)
            vals = col.values.to_numpy(zero_copy_only=False).astype(np.float64) if n else np.zeros(0)
            out[k] = vals.reshape(n, -1) if n else np.zeros((0, 0))
        if len(self._cache) >= 2:  # v3 的大文件只留最近两个，免得内存涨
            self._cache.pop(next(iter(self._cache)))
        self._cache[rel] = out
        return out

    def arrays(self, ep: EpisodeRef) -> dict:
        f = self._load_file(ep.data_path)
        m = f["episode_index"] == ep.index
        if not m.any():
            raise LeRobotReadError(f"数据文件 {ep.data_path} 里没有第 {ep.index} 条")
        return {
            "timestamp": f["timestamp"][m],
            "frame_index": f["frame_index"][m],
            "state": f["observation.state"][m],
            "action": f["action"][m],
        }

    def video_path(self, ref: VideoRef) -> Path:
        return self.root / ref.path

    def has_video(self, ref: VideoRef) -> bool:
        return self.video_path(ref).is_file()


def read_video_frames(
    path: Path,
    start_s: float,
    end_s: Optional[float],
    step_frames: int = 1,
    max_frames: int = 100000,
    size: Optional[tuple] = None,
) -> tuple[list[float], list[np.ndarray]]:
    """用 OpenCV 解一段视频，返回 (每帧相对 `start_s` 的时间, BGR 帧)；OpenCV 不能解这个编码就抛 LeRobotReadError。"""
    try:
        import cv2
    except ImportError as exc:
        raise LeRobotReadError("没有 OpenCV，解不了视频") from exc
    cap = cv2.VideoCapture(str(path))
    if not cap.isOpened():
        raise LeRobotReadError(f"OpenCV 打不开 {path.name}（编码可能不支持）")
    fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
    first = int(round(start_s * fps))
    last = None if end_s is None else int(round(end_s * fps))
    if first:
        cap.set(cv2.CAP_PROP_POS_FRAMES, first)
    times, frames, i = [], [], first
    while len(frames) < max_frames:
        if last is not None and i >= last:
            break
        ok, fr = cap.read()
        if not ok:
            break
        if (i - first) % step_frames == 0:
            if size:
                fr = cv2.resize(fr, size, interpolation=cv2.INTER_AREA)
            times.append((i - first) / fps)
            frames.append(fr)
        i += 1
    cap.release()
    if not frames:
        raise LeRobotReadError(f"{path.name} 一帧都没解出来（编码可能不支持）")
    return times, frames
