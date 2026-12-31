#!/bin/sh
# Build a Mod .PAT with the upstream Z30 pipeline (tools/build_mod.py):
# arm-none-eabi-gcc three-base compile + relocation verification, then the
# upstream --check and this repo's independent mods/verify_pat.py.
#
# Host-side only: a built .PAT is NOT on-camera verified. The Z fc core does
# not load Mods yet (stage 2b, docs/porting-z30-rebase.md); do not put the
# output on a card expecting it to run.
#
# Usage:
#   mods/build_mod.sh [mod-name-or-dir] [output.pat]
#   mods/build_mod.sh menu_example            # default mod
#   mods/build_mod.sh mods/menu_example       # same, by directory
#
# Sources: a mod directory containing .c files in this repo wins; otherwise
# the source is taken from the upstream checkout ($WL_UPSTREAM, default the
# sibling ../wonder-lantern-z30), whose sdk/ headers, linker script and
# runtime entry the build uses. Nothing is vendored into this repo yet.
#
# Environment:
#   WL_UPSTREAM        upstream wonder-lantern-z30 checkout
#   ARM_NONE_EABI_BIN  arm-none-eabi bin dir (else PATH, else
#                      ~/workspace/toolchains/arm-gnu-toolchain-*/bin)
#   PYTHON             python with capstone (upstream build_mod.py needs it);
#                      else python3, else ~/workspace/toolchains/mod-build-venv
set -eu

MODS_DIR=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
REPO_DIR=$(dirname -- "$MODS_DIR")
MOD_ARG=${1:-menu_example}
MOD_NAME=$(basename -- "$MOD_ARG")

# --- locate upstream checkout -------------------------------------------------
UPSTREAM=${WL_UPSTREAM:-"$REPO_DIR/../wonder-lantern-z30"}
if [ ! -f "$UPSTREAM/tools/build_mod.py" ]; then
    echo "错误: 未找到上游 tools/build_mod.py（WL_UPSTREAM=$UPSTREAM）。" >&2
    echo "请把 wonder-lantern-z30 检出放在本仓库同级目录，或设置 WL_UPSTREAM。" >&2
    exit 1
fi
UPSTREAM=$(CDPATH= cd -- "$UPSTREAM" && pwd)

# --- locate mod sources -------------------------------------------------------
SOURCES=""
for dir in "$MOD_ARG" "$MODS_DIR/$MOD_NAME" "$UPSTREAM/mods/$MOD_NAME"; do
    if [ -d "$dir" ]; then
        for src in "$dir"/*.c; do
            [ -f "$src" ] && SOURCES="$SOURCES $src"
        done
        [ -n "$SOURCES" ] && break
    fi
done
if [ -z "$SOURCES" ]; then
    echo "错误: $MOD_NAME 没有 .c 源码（本仓库 mods/$MOD_NAME/ 与上游 mods/$MOD_NAME/ 均无）。" >&2
    exit 1
fi

# --- m900 guard ---------------------------------------------------------------
# Upstream m900.c hardcodes the Z30 property key 0x11A3; on Z fc C 1.81 the
# extended-M key is 0x10C1 (platform/profile.py prop.extended_m_key), so the
# upstream source builds a .PAT that links but never triggers on Z fc.
if [ "$MOD_NAME" = "m900" ] && [ "${WL_ALLOW_M900_UPSTREAM:-}" != "1" ]; then
    echo "错误: 上游 m900 硬编码 Z30 property key 0x11A3，Z fc 为 0x10C1，" >&2
    echo "直接构建的 .PAT 在 Z fc 上不会触发。先把 key 参数化（见 mods/README.md" >&2
    echo "「m900 评估」），确知后果时设 WL_ALLOW_M900_UPSTREAM=1 强行构建。" >&2
    exit 1
fi

# --- locate toolchain ---------------------------------------------------------
TC_BIN=${ARM_NONE_EABI_BIN:-}
if [ -z "$TC_BIN" ] && command -v arm-none-eabi-gcc >/dev/null 2>&1; then
    TC_BIN=$(dirname -- "$(command -v arm-none-eabi-gcc)")
fi
if [ -z "$TC_BIN" ]; then
    for dir in "$HOME"/workspace/toolchains/arm-gnu-toolchain-*-arm-none-eabi/bin; do
        [ -x "$dir/arm-none-eabi-gcc" ] && TC_BIN=$dir
    done
fi
if [ -z "$TC_BIN" ] || [ ! -x "$TC_BIN/arm-none-eabi-gcc" ]; then
    echo "错误: 未找到 arm-none-eabi-gcc。" >&2
    echo "从 Arm 官方下载 Arm GNU Toolchain (arm-none-eabi) tarball，校验" >&2
    echo ".sha256asc 后解压到 ~/workspace/toolchains/，或设置 ARM_NONE_EABI_BIN。" >&2
    exit 1
fi
echo "工具链: $("$TC_BIN/arm-none-eabi-gcc" --version | head -n 1) ($TC_BIN)"

# --- locate python with capstone ----------------------------------------------
PYTHON_BIN=${PYTHON:-}
if [ -z "$PYTHON_BIN" ]; then
    if python3 -c 'import capstone' >/dev/null 2>&1; then
        PYTHON_BIN=python3
    elif [ -x "$HOME/workspace/toolchains/mod-build-venv/bin/python" ]; then
        PYTHON_BIN=$HOME/workspace/toolchains/mod-build-venv/bin/python
    else
        echo "错误: python3 缺 capstone（上游 build_mod.py 需要，见 requirements.txt）。" >&2
        echo "在 ~/workspace/toolchains/ 建 venv 安装 capstone 后设 PYTHON，或装到 python3。" >&2
        exit 1
    fi
fi

# --- output name (8.3) ---------------------------------------------------------
case "$MOD_NAME" in
    menu_example) OUT_NAME=MENU_EXA.PAT ;;
    m900)         OUT_NAME=M900.PAT ;;
    *)            OUT_NAME=$(printf '%s' "$MOD_NAME" | tr '[:lower:]-' '[:upper:]_' | cut -c1-8).PAT ;;
esac
OUT=${2:-"$MODS_DIR/build/$OUT_NAME"}
mkdir -p "$(dirname -- "$OUT")"

# --- build + check -------------------------------------------------------------
# shellcheck disable=SC2086  # SOURCES is a deliberate word list of .c paths
"$PYTHON_BIN" "$UPSTREAM/tools/build_mod.py" --toolchain "$TC_BIN" $SOURCES --out "$OUT"
"$PYTHON_BIN" "$UPSTREAM/tools/build_mod.py" --check "$OUT"
"$PYTHON_BIN" "$MODS_DIR/verify_pat.py" "$OUT" --upstream "$UPSTREAM" --zfc "$REPO_DIR"
echo "产物: $OUT（mods/build/ 已 gitignore，不入仓；未经实机验证）"
