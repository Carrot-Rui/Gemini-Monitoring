"""Download and verify the Blender image sequences, or restore from local ZIPs."""
import argparse
import hashlib
import json
import shutil
import time
from pathlib import Path
from urllib.request import urlopen
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parent
URL = "https://github.com/Carrot-Rui/Gemini-Monitoring/releases/download/v1.0.0/"
MEDIA = ROOT / "02_成品" / "素材"


def matches(path, item):
    if not path.is_file() or path.stat().st_size != item["bytes"]:
        return False
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest() == item["sha256"]


def get_zip(path, item, offline):
    if matches(path, item):
        return
    if offline or path.exists():
        raise ValueError(f"{path} 不存在或校验失败。请检查文件，损坏的 ZIP 请先移走。")
    temp = path.with_suffix(".zip.part")
    for attempt in range(4):
        try:
            with urlopen(URL + path.name, timeout=120) as response, temp.open("wb") as f:
                shutil.copyfileobj(response, f, 1024 * 1024)
            if not matches(temp, item):
                raise ValueError("SHA-256 不匹配")
            temp.replace(path)
            return
        except (OSError, ValueError):
            if attempt == 3:
                raise
            time.sleep(2 ** (attempt + 1))


def extract(path, item):
    with ZipFile(path) as archive:
        entries = archive.infolist()
        if len(entries) != item["count"]:
            raise ValueError(path)
        for entry in entries:
            target = ROOT / entry.filename
            if not target.resolve().is_relative_to(MEDIA.resolve()) or entry.is_dir():
                raise ValueError(entry.filename)
            if target.exists():
                with archive.open(entry) as src, target.open("rb") as old:
                    if src.read() != old.read():
                        raise FileExistsError(f"保留已有改动，请先移走冲突文件 {target}")
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            tmp = target.with_suffix(target.suffix + ".part")
            with archive.open(entry) as src, tmp.open("wb") as dst:
                shutil.copyfileobj(src, dst)
            tmp.replace(target)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--offline", action="store_true", help="只读取本地分包")
    parser.add_argument("--folder", type=Path, default=ROOT / "downloads")
    args = parser.parse_args()
    parts = json.loads((ROOT / "assets.json").read_text("utf-8"))
    args.folder.mkdir(parents=True, exist_ok=True)
    for i, item in enumerate(parts, 1):
        path = args.folder / item["name"]
        print(f'[{i}/{len(parts)}] {path.name}', flush=True)
        get_zip(path, item, args.offline)
        extract(path, item)
    print("素材就绪，共", sum(p["count"] for p in parts), "个文件。")


if __name__ == "__main__":
    main()
