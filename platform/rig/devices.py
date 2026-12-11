"""相机、力传感器、视频写出的接口，以及依赖外部包的真实实现（延迟导入，没装就在实例化时报错）。

真实实现 `OpenCVCamera`、`OpenCVVideoSink`、`Nau7802Sensor` **都没有在实物上跑过**；NAU7802 的读数通路在 `force.py`。
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Optional, Protocol

import numpy as np

from api.collection.mp4probe import write_stub_mp4


@dataclass
class Frame:
    camera: str
    index: int
    t_ns: int                          # 帧到达主机时、从同一个时钟读到的时间（含未知的曝光与传输延迟）
    image: Optional[np.ndarray] = None  # 灰度或 HxWx3；录制时写进视频，测同步时用来读屏幕时钟


class Camera(Protocol):
    name: str
    fps: int
    width: int
    height: int

    def start(self) -> None: ...

    def poll(self, now_ns: int) -> list[Frame]:
        """返回自上次调用以来到达的帧（按时间升序）。"""

    def stop(self) -> None: ...


@dataclass
class ForceSample:
    t_ns: int
    raw: int
    force_n: float


class ForceSensor(Protocol):
    def start(self) -> None: ...

    def poll(self, now_ns: int) -> list[ForceSample]: ...

    def stop(self) -> None: ...


class VideoSink(Protocol):
    def write(self, frame: Frame) -> None: ...

    def close(self) -> int:
        """收尾并返回写入的帧数。"""


class StubMp4Sink:
    """只写容器结构的占位视频（帧数、分辨率、帧率能被 probe_mp4 读出，画面不可解码）。模拟与测试用。"""

    def __init__(self, path: Path, width: int, height: int, fps: int, seed: int = 0) -> None:
        self.path, self.width, self.height, self.fps, self.seed = Path(path), width, height, fps, seed
        self.count = 0

    def write(self, frame: Frame) -> None:
        self.count += 1

    def close(self) -> int:
        write_stub_mp4(self.path, width=self.width, height=self.height, fps=self.fps, frame_count=self.count,
                       seed=self.seed)
        return self.count


class OpenCVVideoSink:                         # pragma: no cover - 需要 opencv，未实测
    def __init__(self, path: Path, width: int, height: int, fps: int) -> None:
        try:
            import cv2   # type: ignore[import-not-found]
        except ImportError as exc:
            raise RuntimeError("opencv 没有安装；写真实视频需要先安装 opencv-python(-headless)") from exc
        self._cv2 = cv2
        self._writer = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"mp4v"), fps, (width, height))
        self.count = 0

    def write(self, frame: Frame) -> None:
        if frame.image is not None:
            self._writer.write(frame.image)
        self.count += 1

    def close(self) -> int:
        self._writer.release()
        return self.count


class OpenCVCamera:                            # pragma: no cover - 需要 opencv 与相机，未实测
    """后台线程读相机，帧到达时立刻打时间戳；`poll` 取走已到达的帧。"""

    def __init__(self, config, clock) -> None:
        try:
            import cv2   # type: ignore[import-not-found]
        except ImportError as exc:
            raise RuntimeError("opencv 没有安装；读真实相机需要先安装 opencv-python(-headless)") from exc
        import threading
        self._cv2, self._clock, self._threading = cv2, clock, threading
        self.name, self.fps, self.width, self.height = config.name, config.fps, config.width, config.height
        self._device = config.device
        self._fourcc = getattr(config, "fourcc", "")
        self.exposure = getattr(config, "exposure", None)
        self._frames: list[Frame] = []
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._thread = None
        self._index = 0

    def start(self) -> None:
        cap = self._cv2.VideoCapture(self._device)
        cap.set(self._cv2.CAP_PROP_FRAME_WIDTH, self.width)
        cap.set(self._cv2.CAP_PROP_FRAME_HEIGHT, self.height)
        cap.set(self._cv2.CAP_PROP_FPS, self.fps)
        if self._fourcc:
            cap.set(self._cv2.CAP_PROP_FOURCC, self._cv2.VideoWriter_fourcc(*self._fourcc))
        if self.exposure is not None:                   # 固定曝光（测同步时用）；单位和取值范围由设备决定，未实测
            cap.set(self._cv2.CAP_PROP_AUTO_EXPOSURE, 0.25)
            cap.set(self._cv2.CAP_PROP_EXPOSURE, self.exposure)
        self._cap = cap

        def loop() -> None:
            while not self._stop.is_set():
                ok, image = cap.read()
                t = self._clock.now_ns()
                if not ok:
                    continue
                with self._lock:
                    self._frames.append(Frame(self.name, self._index, t, image))
                    self._index += 1

        self._thread = self._threading.Thread(target=loop, daemon=True)
        self._thread.start()

    def poll(self, now_ns: int) -> list[Frame]:
        with self._lock:
            out, self._frames = self._frames, []
        return out

    def stop(self) -> None:
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=2)
        self._cap.release()
