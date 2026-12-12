#!/bin/bash
cd "$(dirname "$0")"
echo "正在启动 A股右侧趋势看盘终端..."
open "http://127.0.0.1:8765" &
python3 server.py
