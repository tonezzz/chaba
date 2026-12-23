#!/bin/bash
set -e
cd "$(dirname "$0")"

VENV="$HOME/.cache/ultralytics-yolo-venv"
if [ ! -d "$VENV" ]; then
    python3 -m venv --system-site-packages "$VENV"
fi

"$VENV/bin/pip" install --upgrade pip

# CPU-only torch/torchvision from the fast PyTorch wheel index
"$VENV/bin/pip" install --extra-index-url https://download.pytorch.org/whl/cpu torch==2.14.0+cpu torchvision

# Install ultralytics without pulling opencv-python/matplotlib from slow PyPI;
# opencv comes from the -headless wheel below instead of system apt.
"$VENV/bin/pip" install --no-deps ultralytics
# tiny profiling helper used by ultralytics utils
"$VENV/bin/pip" install --no-deps ultralytics-thop
# ws client for POINTER_SINK=ws://... (publish into gesture-relay as a
# controller); harmless when the pointer is off
"$VENV/bin/pip" install websockets==16.1.1
# headless opencv — server.py only needs imdecode/imencode; the -headless
# wheel avoids the GUI libs. idc02 has no apt python3-cv2, so pip is the
# only source there.
"$VENV/bin/pip" install opencv-python-headless

exec "$VENV/bin/python" -u server.py
