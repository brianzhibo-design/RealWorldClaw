"""采集包的本地校验与上传（客户端一侧的流程）。CLI 和端到端测试共用这一份。

`http` 是任何 httpx 风格的客户端（httpx.Client 或 FastAPI 的 TestClient），
其 base_url 指到 `/api/v1`，并已带上 Authorization 头。
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Callable, Optional

from . import episode_format as fmt
from . import qc as qc_rules


class UploadError(RuntimeError):
    def __init__(self, message: str, *, status_code: Optional[int] = None, detail=None):
        super().__init__(message)
        self.status_code = status_code
        self.detail = detail


def validate_package(package_dir: str | Path) -> dict:
    """离线校验：清单、文件齐全、校验和，以及一遍不含平台上下文的质检预检。

    预检不查重复、不核对任务和设备归属（这些只有服务端知道），所以“预检通过”不等于“服务端通过”。
    """
    try:
        episode = fmt.load_episode(package_dir, verify_checksums=True)
    except fmt.FormatError as exc:
        return {"ok": False, "errors": [str(exc)], "format_issues": [], "qc_preview": None}
    report = qc_rules.run_qc(episode)
    issues = [i.to_dict() for i in episode.issues]
    return {
        "ok": not issues,
        "errors": [],
        "episode_id": episode.manifest.episode_id,
        "format_issues": issues,
        "qc_preview": {
            "verdict": report["verdict"], "failed_checks": report["failed_checks"],
            "warned_checks": report["warned_checks"], "measured_duration_s": report["measured_duration_s"],
            "messages": {c["id"]: c["message"] for c in report["checks"] if c["status"] in ("fail", "warn")},
        },
    }


def _checked(response, action: str):
    if response.status_code >= 400:
        try:
            detail = response.json().get("detail")
        except Exception:
            detail = response.text
        raise UploadError(f"{action} failed: HTTP {response.status_code}: {detail}",
                          status_code=response.status_code, detail=detail)
    return response.json()


def upload_package(http, assignment_id: str, package_dir: str | Path, *, prefix: str = "/collection",
                   on_progress: Optional[Callable[[str], None]] = None) -> dict:
    """上传并定稿一个采集包，返回服务端的质检结果。已收到的文件不会重传。"""
    root = Path(package_dir)
    manifest_path = root / fmt.MANIFEST_NAME
    if not manifest_path.is_file():
        raise UploadError("manifest.json not found in package directory")
    manifest_raw = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest = fmt.parse_manifest(manifest_raw)
    missing_locally = [name for name in manifest.files if not (root / name).is_file()]
    if missing_locally:
        raise UploadError(f"files listed in manifest are missing locally: {missing_locally}")

    created = _checked(http.post(f"{prefix}/episodes", json={"assignment_id": assignment_id, "manifest": manifest_raw}),
                       "register episode")
    episode_pk = created["id"]
    for entry in created["expected_files"]:
        if entry["received"]:
            continue
        name = entry["filename"]
        if on_progress:
            on_progress(name)
        with (root / name).open("rb") as f:
            _checked(http.put(f"{prefix}/episodes/{episode_pk}/files/{name}", content=f,
                              headers={"Content-Type": "application/octet-stream"}), f"upload {name}")
    return _checked(http.post(f"{prefix}/episodes/{episode_pk}/finalize"), "finalize episode")
