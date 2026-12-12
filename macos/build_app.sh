#!/bin/bash
set -e

ROOT_DIR="$(cd "$(dirname "$0")/.." && pwd)"
MACOS_DIR="$ROOT_DIR/macos"
DIST_DIR="$ROOT_DIR/dist"
APP_DIR="$DIST_DIR/Tradt.app"
DMG_STAGE="$DIST_DIR/dmg_stage"
DMG_PATH="$DIST_DIR/Tradt-2.0.0-macOS.dmg"
ICONSET="$MACOS_DIR/Tradt.iconset"

echo "1/5 生成 Tradt 专属图标..."
rm -rf "$ICONSET" "$APP_DIR" "$DMG_STAGE" "$DMG_PATH"
mkdir -p "$DIST_DIR" "$APP_DIR/Contents/MacOS" "$APP_DIR/Contents/Resources/backend"

if [ -f "$MACOS_DIR/Tradt.icns" ]; then
  cp "$MACOS_DIR/Tradt.icns" "$APP_DIR/Contents/Resources/Tradt.icns"
else
  swiftc -O "$MACOS_DIR/make_icon.swift" -framework Cocoa -o "$MACOS_DIR/make_icon"
  "$MACOS_DIR/make_icon" "$ICONSET"
  python3 - "$ICONSET" "$APP_DIR/Contents/Resources/Tradt.icns" <<'PY'
import os, struct, sys
iconset, out_icns = sys.argv[1], sys.argv[2]
mapping = [
    (b"icp4", "icon_16x16.png"),
    (b"icp5", "icon_32x32.png"),
    (b"icp6", "icon_32x32@2x.png"),
    (b"ic07", "icon_128x128.png"),
    (b"ic08", "icon_256x256.png"),
    (b"ic09", "icon_512x512.png"),
    (b"ic10", "icon_512x512@2x.png"),
]
chunks = bytearray()
for tag, fname in mapping:
    with open(os.path.join(iconset, fname), "rb") as f:
        data = f.read()
    chunks += tag + struct.pack(">I", len(data) + 8) + data
with open(out_icns, "wb") as f:
    f.write(b"icns" + struct.pack(">I", len(chunks) + 8) + chunks)
PY
fi

echo "2/5 打包独立后端与离线前端资源..."
cp "$ROOT_DIR/server.py" "$ROOT_DIR/data_source.py" "$ROOT_DIR/strategy.py" \
   "$ROOT_DIR/storage.py" "$ROOT_DIR/notifier.py" "$ROOT_DIR/ai_analyst.py" \
   "$ROOT_DIR/hot_topics.py" "$APP_DIR/Contents/Resources/backend/"
cp -R "$ROOT_DIR/static" "$APP_DIR/Contents/Resources/backend/static"

echo "3/5 编译原生 Swift WKWebView 客户端..."
swiftc -O "$MACOS_DIR/TradtApp.swift" -framework Cocoa -framework WebKit -framework UserNotifications -o "$APP_DIR/Contents/MacOS/Tradt"
cp "$MACOS_DIR/Info.plist" "$APP_DIR/Contents/Info.plist"

echo "4/5 本地签名 Tradt.app..."
codesign --force --deep --sign - "$APP_DIR" 2>/dev/null || true

echo "5/5 制作可分发 DMG 安装镜像..."
mkdir -p "$DMG_STAGE"
cp -R "$APP_DIR" "$DMG_STAGE/Tradt.app"
ln -s /Applications "$DMG_STAGE/Applications"
hdiutil create -volname "Tradt 2.0" -srcfolder "$DMG_STAGE" -ov -format UDZO "$DMG_PATH" >/dev/null

rm -rf "$ICONSET" "$MACOS_DIR/make_icon" "$DMG_STAGE"
ls -lh "$DMG_PATH"
du -sh "$APP_DIR"
echo "独立分发版构建完成: $DMG_PATH"
