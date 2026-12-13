#!/bin/bash
set -e

ROOT_DIR="$(cd "$(dirname "$0")/.." && pwd)"
MACOS_DIR="$ROOT_DIR/macos"
DIST_DIR="$ROOT_DIR/dist"
ARCH_MODE="${1:-all}" # arm64 | x86_64 | all

build_variant() {
  local ARCH="$1"
  local TARGET="$2"
  local DMG_NAME="$3"
  local VOL_NAME="$4"

  local APP_DIR="$DIST_DIR/Tradt-${ARCH}.app"
  local DMG_STAGE="$DIST_DIR/dmg_stage_${ARCH}"
  local DMG_PATH="$DIST_DIR/$DMG_NAME"

  echo ">>> [$ARCH] 准备应用目录..."
  rm -rf "$APP_DIR" "$DMG_STAGE" "$DMG_PATH"
  mkdir -p "$DIST_DIR" "$APP_DIR/Contents/MacOS" "$APP_DIR/Contents/Resources/backend"

  cp "$MACOS_DIR/Tradt.icns" "$APP_DIR/Contents/Resources/Tradt.icns"
  cp "$ROOT_DIR/server.py" "$ROOT_DIR/data_source.py" "$ROOT_DIR/strategy.py" \
     "$ROOT_DIR/storage.py" "$ROOT_DIR/notifier.py" "$ROOT_DIR/ai_analyst.py" \
     "$ROOT_DIR/hot_topics.py" "$APP_DIR/Contents/Resources/backend/"
  cp -R "$ROOT_DIR/static" "$APP_DIR/Contents/Resources/backend/static"

  echo ">>> [$ARCH] 编译原生 Swift WKWebView 客户端 ($TARGET)..."
  swiftc -O -target "$TARGET" "$MACOS_DIR/TradtApp.swift" \
    -framework Cocoa -framework WebKit -framework UserNotifications \
    -o "$APP_DIR/Contents/MacOS/Tradt"
  cp "$MACOS_DIR/Info.plist" "$APP_DIR/Contents/Info.plist"

  echo ">>> [$ARCH] 本地签名 Tradt.app..."
  codesign --force --deep --sign - "$APP_DIR" 2>/dev/null || true

  echo ">>> [$ARCH] 制作 DMG 安装镜像 ($DMG_NAME)..."
  mkdir -p "$DMG_STAGE"
  cp -R "$APP_DIR" "$DMG_STAGE/Tradt.app"
  ln -s /Applications "$DMG_STAGE/Applications"
  hdiutil create -volname "$VOL_NAME" -srcfolder "$DMG_STAGE" -ov -format UDZO "$DMG_PATH" >/dev/null

  if [ "$ARCH" = "arm64" ]; then
    rm -rf "$DIST_DIR/Tradt.app"
    cp -R "$APP_DIR" "$DIST_DIR/Tradt.app"
  fi
  rm -rf "$APP_DIR" "$DMG_STAGE"
  file "$DIST_DIR/Tradt.app/Contents/MacOS/Tradt" 2>/dev/null || true
  ls -lh "$DMG_PATH"
}

if [ "$ARCH_MODE" = "arm64" ] || [ "$ARCH_MODE" = "all" ]; then
  build_variant "arm64" "arm64-apple-macos12.0" "Tradt-2.0.0-macOS.dmg" "Tradt 2.0 (Apple Silicon)"
fi

if [ "$ARCH_MODE" = "x86_64" ] || [ "$ARCH_MODE" = "all" ]; then
  build_variant "x86_64" "x86_64-apple-macos12.0" "Tradt-2.0.0-macOS-Intel.dmg" "Tradt 2.0 (Intel)"
fi

echo "构建完成！产物列表："
ls -lh "$DIST_DIR"/Tradt-2.0.0-macOS*.dmg
