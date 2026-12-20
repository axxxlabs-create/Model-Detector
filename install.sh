#!/usr/bin/env bash
# Installs locally; all user data remains outside this release directory.
set -euo pipefail
APP_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
cd "$APP_DIR"
WITH_RECOGNITION=1
SETUP_PASSWORD=1
for argument in "$@"; do
  case "$argument" in
    --minimal) WITH_RECOGNITION=0 ;;
    --with-recognition) WITH_RECOGNITION=1 ;;
    --no-setup) SETUP_PASSWORD=0 ;;
    --help)
      printf '%s\n' 'Usage: bash install.sh [--minimal|--with-recognition] [--no-setup]' \
        'Default: install the server, resource monitoring, recognition runtime and verified model weights.' \
        'Data: $IMAGEDETECTOR_DATA_DIR or ~/.local/share/image-detector. No existing catalog is deleted.'
      exit 0 ;;
    *) printf 'Unknown option: %s\n' "$argument" >&2; exit 2 ;;
  esac
done
if [[ -n "${TERMUX_VERSION:-}" || "${PREFIX:-}" == /data/data/com.termux/files/usr ]]; then
  printf '%s\n' 'Installing Termux native Python packages...'
  pkg install -y python python-pillow python-numpy python-psutil
  if (( WITH_RECOGNITION )); then
    pkg install -y x11-repo
    pkg install -y opencv opencv-python
  fi
  # Reuse package-manager builds; do not compile numpy, Pillow or OpenCV with pip.
  python -m venv --without-pip --system-site-packages "$APP_DIR/.venv"
else
  if command -v apt-get >/dev/null 2>&1; then
    if [[ "$(id -u)" == 0 ]]; then
      APT=(apt-get)
    elif command -v sudo >/dev/null 2>&1; then
      APT=(sudo apt-get)
    else
      printf '%s\n' 'Install python3, python3-venv and ca-certificates using your administrator account, then rerun.' >&2
      exit 1
    fi
    "${APT[@]}" update
    "${APT[@]}" install -y python3 python3-venv ca-certificates
  fi
  python3 -m venv "$APP_DIR/.venv"
  "$APP_DIR/.venv/bin/python" -m pip install -r requirements.txt
  if (( WITH_RECOGNITION )); then
    "$APP_DIR/.venv/bin/python" -m pip install -r requirements-recognition.txt
  fi
fi
APP_PYTHON="$APP_DIR/.venv/bin/python"
"$APP_PYTHON" -c 'import sys,sqlite3; from PIL import Image; import psutil; assert sys.version_info >= (3,10), "Python 3.10 or newer required"; print("Core imports passed; SQLite", sqlite3.sqlite_version)'
if (( WITH_RECOGNITION )); then
  "$APP_PYTHON" -c 'import numpy,cv2; assert hasattr(cv2,"FaceDetectorYN") and hasattr(cv2,"FaceRecognizerSF"), "OpenCV face APIs unavailable"; print("OpenCV",cv2.__version__)'
  "$APP_PYTHON" -m imagedetector.model_assets install
  "$APP_PYTHON" -m imagedetector.model_assets check
fi
if (( SETUP_PASSWORD )); then
  if ! "$APP_PYTHON" -c 'from imagedetector.db import Store; from imagedetector.cli import default_data_dir; raise SystemExit(0 if Store(default_data_dir()).setting("auth_password") else 1)'; then
    bash image-detector.sh setup
  fi
fi
chmod +x "$APP_DIR/image-detector.sh" "$APP_DIR/install.sh"
bash image-detector.sh doctor
printf '\n%s\n' 'Installation complete. Start with: bash image-detector.sh start' 'Open http://127.0.0.1:8787'
