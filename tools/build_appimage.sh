#!/usr/bin/env bash
# Build the Linux AppImage: VerseLens-<version>-x86_64.AppImage in the repository root.
#
#   tools/build_appimage.sh
#
# Compiles main.py with Nuitka into a standalone folder, wraps it in an AppDir and packs
# it with appimagetool. The first run creates a build venv (needs uv); later runs reuse it.
#
# Settings (environment variables):
#   VENV          build venv           (default: ../verselens-desktop-venv313 beside the repo)
#   APPIMAGETOOL  appimagetool binary  (default: ./appimagetool-x86_64.AppImage)
#   BUILD_DIR     scratch build folder (default: ./build/appimage; wiped on every run)
#
# The venv uses uv's portable CPython rather than the distribution's Python: Fedora's
# Python modules and SQLite need a very new glibc, which would stop the AppImage running
# on older distributions. The result needs the glibc of the machine that compiles it
# (2.38 when built on Fedora 45).
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

VENV="${VENV:-$ROOT/../verselens-desktop-venv313}"
APPIMAGETOOL="${APPIMAGETOOL:-$ROOT/appimagetool-x86_64.AppImage}"
BUILD_DIR="${BUILD_DIR:-$ROOT/build/appimage}"
PYTHON_VERSION=3.13
PYSIDE_SPEC="PySide6==6.11.*"

die() { echo "build_appimage: $*" >&2; exit 1; }
step() { echo; echo "== $*"; }

# ----- version and description, from app.py -----
VERSION="$(sed -n 's/^APP_VERSION = "\([^"]*\)".*/\1/p' app.py)"
SUBTITLE="$(sed -n 's/^APP_SUBTITLE = "\([^"]*\)".*/\1/p' app.py)"
[ -n "$VERSION" ] || die "APP_VERSION not found in app.py"
SPEC_VERSION="$(sed -n 's/^version = //p' buildozer.spec)"
[ "$VERSION" = "$SPEC_VERSION" ] || die "app.py says $VERSION but buildozer.spec says $SPEC_VERSION"
OUTPUT="$ROOT/VerseLens-$VERSION-x86_64.AppImage"
[ -f "$APPIMAGETOOL" ] || die "appimagetool not found at $APPIMAGETOOL (download it from https://github.com/AppImage/appimagetool/releases or set APPIMAGETOOL)"

# ----- build venv -----
if [ ! -x "$VENV/bin/python" ]; then
    step "Creating build venv $VENV"
    command -v uv >/dev/null || die "uv is needed to create the build venv (https://docs.astral.sh/uv/)"
    uv python install "$PYTHON_VERSION"
    uv venv -p "$PYTHON_VERSION" --managed-python "$VENV"
    VIRTUAL_ENV="$VENV" uv pip install "$PYSIDE_SPEC" nuitka patchelf ordered-set zstandard
fi
PY="$VENV/bin/python"
export PATH="$VENV/bin:$PATH"   # Nuitka looks for patchelf on PATH
"$PY" -c "import PySide6, nuitka" 2>/dev/null || die "$VENV is missing PySide6 or Nuitka; delete it to recreate it"
echo "Python $("$PY" -c 'import sys; print(sys.version.split()[0])'), PySide6 $("$PY" -c 'import PySide6; print(PySide6.__version__)')"

# ----- tests -----
step "Running tests"
QT_QPA_PLATFORM=offscreen "$PY" -m unittest discover -s tests

# ----- compile -----
step "Compiling with Nuitka (takes several minutes)"
rm -rf "$BUILD_DIR"
mkdir -p "$BUILD_DIR"
"$PY" -m nuitka --standalone --assume-yes-for-downloads --enable-plugin=pyside6 \
    --include-qt-plugins=sensible,multimedia,platforminputcontexts,xcbglintegrations,egldeviceintegrations,wayland-shell-integration,wayland-decoration-client,wayland-graphics-integration-client \
    --noinclude-qt-translations \
    --include-data-dir=data=data --include-data-dir=assets=assets \
    --output-dir="$BUILD_DIR" --output-filename=VerseLens \
    --quiet main.py
DIST="$BUILD_DIR/main.dist"
[ -x "$DIST/VerseLens" ] || die "Nuitka did not produce $DIST/VerseLens"

# ----- AppDir -----
step "Assembling the AppDir"
APPDIR="$BUILD_DIR/VerseLens.AppDir"
mkdir -p "$APPDIR/usr/bin" "$APPDIR/usr/share/icons/hicolor/256x256/apps"
cp -a "$DIST/." "$APPDIR/usr/bin/"
cat > "$APPDIR/AppRun" <<'EOF'
#!/bin/bash

HERE="$(dirname "$(readlink -f "$0")")"
exec "$HERE/usr/bin/VerseLens" "$@"
EOF
chmod +x "$APPDIR/AppRun"
cat > "$APPDIR/VerseLens.desktop" <<EOF
[Desktop Entry]
Type=Application
Name=VerseLens
Comment=$SUBTITLE
Exec=VerseLens
Icon=verselens
Terminal=false
Categories=Education;Utility;
StartupWMClass=VerseLens
EOF
QT_QPA_PLATFORM=offscreen "$PY" - "$ROOT/assets/verselens_icon.png" "$APPDIR/verselens.png" <<'EOF'
import sys
from PySide6.QtCore import Qt
from PySide6.QtGui import QImage
img = QImage(sys.argv[1]).scaled(256, 256, Qt.KeepAspectRatio, Qt.SmoothTransformation)
if img.isNull() or not img.save(sys.argv[2]):
    sys.exit(f"could not make the 256 px icon from {sys.argv[1]}")
EOF
cp "$APPDIR/verselens.png" "$APPDIR/usr/share/icons/hicolor/256x256/apps/verselens.png"
ln -sf verselens.png "$APPDIR/.DirIcon"

# ----- pack -----
step "Packing $OUTPUT"
cp "$APPIMAGETOOL" "$BUILD_DIR/appimagetool"
chmod +x "$BUILD_DIR/appimagetool"
rm -f "$OUTPUT"
ARCH=x86_64 APPIMAGE_EXTRACT_AND_RUN=1 "$BUILD_DIR/appimagetool" --no-appstream "$APPDIR" "$OUTPUT" >"$BUILD_DIR/appimagetool.log" 2>&1 \
    || { tail -20 "$BUILD_DIR/appimagetool.log" >&2; die "appimagetool failed"; }

# ----- checks -----
step "Checking"
GLIBC="$(find "$APPDIR" -type f \( -name '*.so*' -o -name VerseLens \) -exec objdump -T {} + 2>/dev/null \
    | grep -oE 'GLIBC_[0-9.]+' | sort -uV | tail -1)"
echo "Needs ${GLIBC/_/ } or newer"
SMOKE_HOME="$(mktemp -d)"
set +e
HOME="$SMOKE_HOME" XDG_DATA_HOME="$SMOKE_HOME/data" XDG_CACHE_HOME="$SMOKE_HOME/cache" QT_QPA_PLATFORM=offscreen \
    timeout 12 "$OUTPUT" >"$BUILD_DIR/smoke.log" 2>&1
status=$?
set -e
created="$(find "$SMOKE_HOME" -name annotations.db | wc -l)"
rm -rf "$SMOKE_HOME"
if [ "$status" -ne 124 ] || [ "$created" -ne 1 ]; then
    tail -20 "$BUILD_DIR/smoke.log" >&2
    die "the AppImage did not start cleanly (exit $status; see $BUILD_DIR/smoke.log)"
fi
echo "Starts and runs headless"
echo
echo "Built $(basename "$OUTPUT") ($(du -h "$OUTPUT" | cut -f1))"
sha256sum "$OUTPUT" | sed "s|$ROOT/||"
