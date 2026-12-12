#!/bin/bash
set -e
exec ustreamer \
  --device=/dev/v4l/by-id/usb-MACROSILICON_USB2_Video_20260129-video-index0 \
  --host=127.0.0.1 \
  --port=8080 \
  --resolution=1920x1080 \
  --format=MJPEG \
  --encoder=HW \
  --desired-fps=30
