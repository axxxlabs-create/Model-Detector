"""Install official OpenCV Zoo weights with pinned length and SHA-256 checks."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import tempfile
import urllib.request


ASSETS = {
    "yunet": {
        "setting": "yunet_path", "directory": "face_detection_yunet",
        "file": "face_detection_yunet_2023mar.onnx", "size": 232589,
        "sha256": "8f2383e4dd3cfbb4553ea8718107fc0423210dc964f9f4280604804ed2552fa4",
        "license": "MIT",
    },
    "sface": {
        "setting": "sface_path", "directory": "face_recognition_sface",
        "file": "face_recognition_sface_2021dec.onnx", "size": 38696353,
        "sha256": "0ba9fbfa01b5270c96627c4ef784da859931e02f04419c829e83484087c34e79",
        "license": "Apache-2.0",
    },
    "yolox": {
        "setting": "object_model_path", "directory": "object_detection_yolox",
        "file": "object_detection_yolox_2022nov.onnx", "size": 35858002,
        "sha256": "c5c2d13e59ae883e6af3b45daea64af4833a4951c92d116ec270d9ddbe998063",
        "license": "Apache-2.0",
    },
}


def asset_urls(asset):
    path = f"models/{asset['directory']}/{asset['file']}"
    return [
        f"https://media.githubusercontent.com/media/opencv/opencv_zoo/main/{path}",
        f"https://huggingface.co/opencv/opencv_zoo/resolve/main/{path}",
    ]


def verify_asset(path, asset):
    path = Path(path)
    if not path.is_file():
        return False, "missing"
    if path.stat().st_size != asset["size"]:
        return False, f"Expected {asset['size']} bytes; found {path.stat().st_size}"
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    if digest.hexdigest() != asset["sha256"]:
        return False, "SHA-256 mismatch"
    return True, "size and SHA-256 verified"


def download_asset(target, asset, opener=None):
    """Write only verified bytes; a failed transfer preserves any previous file."""
    target = Path(target)
    target.parent.mkdir(parents=True, exist_ok=True)
    existing, _ = verify_asset(target, asset)
    if existing:
        return target
    opener = opener or urllib.request.urlopen
    failures = []
    for url in asset_urls(asset):
        temporary = None
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "ImageDetector/1.0 model installer"})
            with opener(req, timeout=30) as response:
                with tempfile.NamedTemporaryFile(prefix=".weights-", suffix=".part", dir=target.parent,
                                                 delete=False) as output:
                    temporary = Path(output.name)
                    total = 0
                    while True:
                        block = response.read(1024 * 1024)
                        if not block:
                            break
                        total += len(block)
                        if total > asset["size"]:
                            raise ValueError("Download is larger than the pinned model size")
                        output.write(block)
                    output.flush()
                    os.fsync(output.fileno())
            valid, reason = verify_asset(temporary, asset)
            if not valid:
                raise ValueError(reason)
            os.replace(temporary, target)
            return target
        except Exception as exc:
            failures.append(f"{url}: {type(exc).__name__}: {exc}")
        finally:
            if temporary is not None:
                temporary.unlink(missing_ok=True)
    raise RuntimeError("Model download failed: " + "; ".join(failures))


def install(store, names=None):
    reports = []
    for name in names or ASSETS:
        asset = ASSETS[name]
        target = store.root / "models" / asset["file"]
        download_asset(target, asset)
        store.set_setting(asset["setting"], str(target.resolve()))
        reports.append({"name": name, "path": str(target.resolve()), "verified": True,
                        "sha256": asset["sha256"], "bytes": asset["size"]})
        store.log("INFO", f"Installed verified {name} model ({asset['size']} bytes)")
    return reports


def check(store, names=None):
    reports = []
    for name in names or ASSETS:
        asset = ASSETS[name]
        target = Path(store.setting(asset["setting"]) or store.root / "models" / asset["file"]).expanduser()
        valid, reason = verify_asset(target, asset)
        reports.append({"name": name, "path": str(target), "verified": valid, "reason": reason})
    return reports


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("install", "check"))
    parser.add_argument("--data-dir", default=os.environ.get("IMAGEDETECTOR_DATA_DIR", "~/.local/share/image-detector"))
    parser.add_argument("--models", nargs="+", choices=tuple(ASSETS), default=list(ASSETS))
    args = parser.parse_args(argv)
    from .db import Store
    from .recognition import Analyzer
    store = Store(Path(args.data_dir).expanduser())
    try:
        reports = install(store, args.models) if args.action == "install" else check(store, args.models)
        result = {"models": reports, "capabilities": Analyzer(store).capabilities()}
        print(json.dumps(result, indent=2))
        return 0 if all(report["verified"] for report in reports) else 1
    except Exception as exc:
        print(json.dumps({"error": f"{type(exc).__name__}: {exc}"}, indent=2))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
