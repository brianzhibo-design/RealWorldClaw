#!/usr/bin/env python3
"""Prepare privately paired Node-1, Nova and Prism factory images. Never touches serial devices."""

import argparse
import csv
from dataclasses import dataclass
import hashlib
import io
import json
import os
from pathlib import Path
import secrets
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
MODELS = ("node1", "nova", "prism")
LAYOUT = {
    "nvs": (1, 2, 0x9000, 0x6000),
    "phy_init": (1, 1, 0xF000, 0x1000),
    "factory": (0, 0, 0x10000, 0x400000),
    "pair": (1, 2, 0x410000, 0x6000),
}
PAIR_START, PAIR_SIZE = LAYOUT["pair"][2:]
IMAGE_SIZE = PAIR_START + PAIR_SIZE
CONFIG = {"flash_mode": "dio", "flash_size": "16MB", "flash_freq": "40m"}


def require(ok, message):
    if not ok:
        raise ValueError(message)


def use_idf():
    """Allow a regular Python launcher as well as an activated ESP-IDF shell."""
    if not os.environ.get("IDF_PATH"):
        env = ROOT / ".work/env.sh"
        require(env.is_file(), "请先加载 ESP-IDF 5.5.2 的 export.sh 或提供 .work/env.sh")
        cmd = (
            'source "$1" >/dev/null || exit 1; shift; '
            'test -n "$IDF_PATH" || exit 1; exec "$IDF_PYTHON_ENV_PATH/bin/python" "$@"'
        )
        result = subprocess.run(
            ["/bin/bash", "-c", cmd, "factory", str(env), str(Path(__file__).resolve()), *sys.argv[1:]]
        )
        raise SystemExit(result.returncode)
    sys.path.insert(0, str(Path(os.environ["IDF_PATH"]) / "components/partition_table"))
    from gen_esp32part import PartitionTable
    from esp_idf_nvs_partition_gen.nvs_partition_gen import NVS, Page

    return PartitionTable, NVS, Page


def digest(data):
    return hashlib.sha256(data).hexdigest()


@dataclass(frozen=True)
class Build:
    model: str
    pieces: tuple


def load_build(model, folder, table_parser):
    """Accept only the two unsigned, unencrypted ESP32-S3 factory configurations."""
    args = json.loads((folder / "flasher_args.json").read_text(encoding="utf8"))
    require(args["extra_esptool_args"]["chip"] == "esp32s3", f"{model} 芯片型号不匹配")
    require(args["flash_settings"] == CONFIG, f"{model} Flash 参数不匹配")
    pieces = []
    roles = (("bootloader", 0), ("partition-table", 0x8000), ("app", 0x10000))
    files = args["flash_files"]
    require(len(files) == len(roles), f"{model} 存在额外待烧录区域")
    for role, offset in roles:
        spec = args[role]
        require(str(spec.get("encrypted")).lower() == "false", "不接受加密或未知格式镜像")
        path = (folder / spec["file"]).resolve()
        require(path.is_relative_to(folder.resolve()), "构建产物路径超出 build 目录")
        require(
            int(spec["offset"], 0) == offset and files[hex(offset)] == spec["file"],
            f"{model} {role} 地址或文件名不一致",
        )
        data = path.read_bytes()
        require(data, f"{model} {role} 是空文件")
        if role == "partition-table":
            require(len(data) <= 4096, "分区表过大")
            table = table_parser.from_binary(data)
            table.verify()
            actual = {p.name: (p.type, p.subtype, p.offset, p.size) for p in table}
            require(
                len(table) == len(LAYOUT) and actual == LAYOUT and all(not p.encrypted for p in table),
                f"{model} 分区布局不匹配",
            )
            require(table.to_binary() == data, f"{model} 分区表完整性检查失败")
        else:
            require(
                len(data) > 112
                and data[0] == 0xE9
                and data[2:4] == b"\x02\x40"
                and int.from_bytes(data[12:14], "little") == 9,
                f"{model} {role} 镜像头无效",
            )
            require(
                data[23] == 1 and hashlib.sha256(data[:-32]).digest() == data[-32:], f"{model} {role} 内置 SHA256 无效"
            )
            if role == "app":
                project = data[80:112].split(b"\0", 1)[0]
                require(
                    data[32:36] == b"\x32\x54\xcd\xab" and project == f"rwc_{model}".encode(),
                    f"{model} APP 项目名不符，可能混入另一个型号",
                )
        pieces.append((offset, data))
    end = 0
    for offset, data in pieces:
        require(end <= offset, f"{model} 镜像区域重叠")
        end = offset + len(data)
    require(end <= PAIR_START, f"{model} APP 超出 factory 分区")
    return Build(model, tuple(pieces))


def make_pair(nvs, page, used_ssids, used_passwords):
    """Use IDF's NVS writer in memory. No credentials in files, args or stdout."""
    ssid = "RWC-" + secrets.token_hex(8).upper()
    password = secrets.token_urlsafe(30)
    require(9 <= len(ssid) + 1 <= 32 and 21 <= len(password) + 1 <= 64, "配对参数长度异常")
    for value, seen in ((ssid, used_ssids), (password, used_passwords)):
        tag = digest(value.encode())
        require(tag not in seen, "批内发现重复配对值，已中止")
        seen.add(tag)
    stream = io.BytesIO()
    # In IDF's writable NVS format the library appends one reserved erase page.
    with nvs(stream, PAIR_SIZE - page.PAGE_PARAMS["max_size"], page.VERSION2) as part:
        part.write_namespace("rwc")
        part.write_entry("ssid", ssid, "string")
        part.write_entry("key", password, "string")
    data = stream.getvalue()
    require(
        len(data) == PAIR_SIZE
        and data.count(ssid.encode() + b"\0") == 1
        and data.count(password.encode() + b"\0") == 1,
        "配对 NVS 构建失败",
    )
    return data


def write_image(path, build, pair):
    sections = (*build.pieces, (PAIR_START, pair))
    image = bytearray(b"\xff") * IMAGE_SIZE
    for offset, blob in sections:
        image[offset : offset + len(blob)] = blob
    with path.open("xb") as out:
        out.write(image)
    # Re-open the actual file. Comparing against the assembled buffer alone would
    # miss wrong offsets, overlapping data, or accidental header rewriting.
    flashed = path.read_bytes()
    require(len(flashed) == IMAGE_SIZE, "合并镜像长度异常")
    cursor = 0
    for offset, blob in sections:
        require(flashed.count(b"\xff", cursor, offset) == offset - cursor, "填充区域不是擦除态")
        require(flashed[offset : offset + len(blob)] == blob, f"{build.model} 在 0x{offset:x} 的烧录数据和源文件不一致")
        cursor = offset + len(blob)
    require(cursor == IMAGE_SIZE, "末尾地址异常")
    return digest(flashed)


def package(builds, count, out, nvs, page):
    require(tuple(b.model for b in builds) == MODELS, "每个型号各需一份固件")
    require(1 <= count <= 9999, "套数须为 1 到 9999")
    require(not os.path.lexists(out), "输出目录已经存在，请指定全新的目录")
    out.mkdir(mode=0o700, parents=True, exist_ok=False)
    try:
        batch = secrets.token_hex(4).upper()
        ids, keys = set(), set()
        checksums = []
        manifest = out / "pairs.csv"
        with manifest.open("x", encoding="utf8", newline="") as f:
            rows = csv.writer(f)
            rows.writerow(
                [
                    "pair_id",
                    *(m + suffix for m in MODELS for suffix in ("_file", "_sha256")),
                    "flash_offset",
                    "bytes_per_image",
                    *(m + "_inventory" for m in MODELS),
                ]
            )
            for i in range(1, count + 1):
                label = f"RWC-{batch}-{i:03d}"
                folder = out / label
                folder.mkdir(mode=0o700)
                pair = make_pair(nvs, page, ids, keys)
                row = [label]
                for build in builds:
                    path = folder / f"{label}-{build.model}.bin"
                    sha = write_image(path, build, pair)
                    rel = path.relative_to(out).as_posix()
                    row.extend([rel, sha])
                    checksums.append(f"{sha}  {rel}\n")
                rows.writerow([*row, "0x0", IMAGE_SIZE, *([""] * len(MODELS))])
        checksums.append(f"{digest(manifest.read_bytes())}  pairs.csv\n")
        (out / "SHA256SUMS").write_text("".join(checksums), encoding="ascii")
    except BaseException:
        # Only remove the private directory created by this invocation.
        shutil.rmtree(out)
        raise


def main():
    args = argparse.ArgumentParser(description="为 Node-1、Nova 和 Prism 生成生产专用的配对烧录包")
    args.add_argument("--count", type=int, required=True, help="生产套数")
    args.add_argument("--out", type=Path, required=True, help="尚不存在的专用输出目录")
    opt = args.parse_args()
    require(1 <= opt.count <= 9999, "套数须为 1 到 9999")
    os.umask(0o077)
    table, nvs, page = use_idf()
    builds = [load_build(m, ROOT / m / "firmware/build", table) for m in MODELS]
    package(builds, opt.count, opt.out, nvs, page)
    print(f"已生成并逐段回读验证 {opt.count} 套配对固件。仅限生产使用，不得公开镜像。")


if __name__ == "__main__":
    try:
        main()
    except (OSError, KeyError, ValueError, ImportError) as exc:
        sys.exit(f"打包未完成。{exc}")
    except Exception as exc:
        # Never print an NVS exception that might contain private input data.
        sys.exit(f"打包未完成。请核查 ESP-IDF 版本和构建产物（{type(exc).__name__}）")
