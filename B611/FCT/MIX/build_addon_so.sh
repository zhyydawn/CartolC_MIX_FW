#!/bin/bash
# ---------------------------------------------------------------------------
# build_addon_so.sh
#
# 把 origin/addon 目录下的所有 .py 编译成 Ubuntu (ARM32 armhf / Python 2.7) 可用的 .so
#
# 目标 ABI 基线（由 origin/addon/driver/module 下既有 .so 实测得出）：
#     ELF 32-bit LSB, ARM, EABI5, hard-float
#     NEEDED: libdl.so.2 libm.so.6 libc.so.6 ld-linux-armhf.so.3
#     导出 init<basename>，走 py2 标准扩展模块加载路径
#
# 用法：
#   ./build_addon_so.sh                      # 自动识别环境
#   ./build_addon_so.sh --cross              # 强制交叉编译
#   ./build_addon_so.sh --native             # 强制本机编译 (需在 Ubuntu ARM 上)
#   ./build_addon_so.sh --emit-c-only        # 只生成 .c，拿到 Ubuntu 上再编
#   ./build_addon_so.sh --force              # 覆盖已存在的 .so
#   ./build_addon_so.sh --verify             # 编译后做 ABI 自检
#
# 环境要求：
#   Ubuntu 原生 : python2.7 + python2.7-dev + gcc
#   交叉编译    : python2.7 (本机, 仅用于生成字节码) + arm-linux-gnueabihf-gcc
#                  + **armhf 的** python2.7-dev 头文件
#
# 重要：交叉编译必须用 armhf 的 Python.h。CPython 2.7 的 pyconfig.h 里
#       SIZEOF_VOID_P 决定 PyObject 结构体布局（armhf=4, amd64=8），
#       用错架构的头文件编译能通过，但 .so 加载到设备上会崩溃。
#       GitHub Actions workflow 已自动处理这一点。
# ---------------------------------------------------------------------------
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ADDON_DIR="${SCRIPT_DIR}/origin/addon"
PY_SCRIPT="${SCRIPT_DIR}/build_addon_so.py"

RED='\033[0;31m'; GREEN='\033[0;32m'; YELLOW='\033[1;33m'; NC='\033[0m'
log_info()  { echo -e "${GREEN}[INFO]${NC}  $*"; }
log_warn()  { echo -e "${YELLOW}[WARN]${NC}  $*"; }
log_error() { echo -e "${RED}[ERROR]${NC} $*"; }

MODE="auto"
EXTRA_ARGS=()
DO_VERIFY=0

while [[ $# -gt 0 ]]; do
    case "$1" in
        --cross)       MODE="cross"; shift ;;
        --native)      MODE="native"; shift ;;
        --emit-c-only) EXTRA_ARGS+=("--emit-c-only"); MODE="emit"; shift ;;
        --force)       EXTRA_ARGS+=("--force"); shift ;;
        --verify)      DO_VERIFY=1; shift ;;
        --addon-dir)   ADDON_DIR="$2"; shift 2 ;;
        -h|--help)     sed -n '2,32p' "$0"; exit 0 ;;
        *)             EXTRA_ARGS+=("$1"); shift ;;
    esac
done

if [[ ! -d "$ADDON_DIR" ]]; then
    log_error "addon 目录不存在: $ADDON_DIR"
    exit 1
fi

SEP="--------------------------------------------------------------"

# ---------------------------------------------------------------------------
# 1. 定位 Python 2.7
# ---------------------------------------------------------------------------
find_py27() {
    local c
    for c in python2.7 python2 python; do
        if command -v "$c" >/dev/null 2>&1; then
            if "$c" -c 'import sys; sys.exit(0 if sys.version_info[:2]==(2,7) else 1)' 2>/dev/null; then
                command -v "$c"
                return 0
            fi
        fi
    done
    return 1
}

PY27="$(find_py27 || true)"
if [[ -z "$PY27" ]]; then
    log_error "未找到 Python 2.7。marshal 字节码格式与 2.7 强绑定，必须用 2.7 生成。"
    log_error "Ubuntu 上安装: sudo apt-get install python2.7 python2.7-dev"
    exit 1
fi
log_info "Python 2.7 : $PY27 ($("$PY27" -V 2>&1))"

# ---------------------------------------------------------------------------
# 2. 选择编译器
# ---------------------------------------------------------------------------
CROSS_CC="arm-linux-gnueabihf-gcc"

detect_arch() {
    local a
    a="$(uname -m)"
    case "$a" in
        arm*|armv7l) echo "arm" ;;
        aarch64)      echo "aarch64" ;;
        x86_64)       echo "x86_64" ;;
        *)            echo "$a" ;;
    esac
}

HOST_ARCH="$(detect_arch)"

if [[ "$MODE" == "emit" ]]; then
    CC="gcc"
    log_info "模式      : 只生成 C 源码"
elif [[ "$MODE" == "cross" ]]; then
    CC="$CROSS_CC"
    log_info "模式      : 交叉编译 ($CC)"
elif [[ "$MODE" == "native" ]]; then
    CC="gcc"
    log_info "模式      : 本机编译 ($CC)"
else
    if [[ "$HOST_ARCH" == "arm" ]]; then
        CC="gcc"
        log_info "模式      : 本机编译（检测到 ARM 主机）"
    elif command -v "$CROSS_CC" >/dev/null 2>&1; then
        CC="$CROSS_CC"
        log_info "模式      : 交叉编译（检测到 $CROSS_CC）"
    else
        CC="gcc"
        log_warn "未找到 $CROSS_CC，改用本机 gcc。"
        log_warn "若本机不是 ARM32，产出的 .so 无法在设备上加载！"
        log_warn "正确做法：在 Ubuntu ARM 目标机上跑本脚本，或安装交叉工具链"
        log_warn "  sudo apt-get install gcc-arm-linux-gnueabihf"
    fi
fi

# ---------------------------------------------------------------------------
# 3. 交叉编译时需要目标机的 Python 头文件
# ---------------------------------------------------------------------------
if [[ "$MODE" == "cross" ]]; then
    # 交叉编译时必须用 **armhf 的** Python 头文件。
    # pyconfig.h 里的 SIZEOF_VOID_P / SIZEOF_LONG 决定 PyObject 结构体布局：
    # armhf = 4，amd64 = 8。用错架构的头文件，编译能通过，但 .so 加载到
    # 设备上会因结构体大小不匹配而崩溃，且没有编译期报错。
    CROSS_INC=""
    for cand in \
        "/opt/py2armhf/include/python2.7" \
        "/usr/arm-linux-gnueabihf/include/python2.7" \
        "/usr/arm-linux-gnueabi/include/python2.7" \
        "/usr/include/python2.7" \
        ; do
        if [[ -f "${cand}/Python.h" ]]; then
            CROSS_INC="$cand"
            break
        fi
    done
    if [[ -n "$CROSS_INC" ]]; then
        log_info "目标头文件: $CROSS_INC"
        # 校验 pyconfig.h 确实是 armhf 版
        if grep -qE '^#define SIZEOF_VOID_P 4$' "${CROSS_INC}/pyconfig.h" 2>/dev/null; then
            log_info "          (pyconfig.h: armhf, SIZEOF_VOID_P=4 ✓)"
        else
            log_warn "该 pyconfig.h 的 SIZEOF_VOID_P 不是 4 —— 可能不是 armhf 版本！"
            log_warn "用错架构的头文件会导致 .so 在设备上加载即崩。"
        fi
        EXTRA_ARGS+=("--include-dir" "$CROSS_INC")
    else
        log_warn "未找到目标架构的 python2.7 头文件。"
        log_warn "若编译报 Python.h 缺失，请提供 armhf 的 python2.7-dev 头文件，"
        log_warn "或改用 --emit-c-only 在目标机上编译。"
    fi
    # 目标 ABI: ARM 32-bit EABI5 hard-float（与设备既有 .so 一致）
    EXTRA_ARGS+=("--target-arch" "arm")
    EXTRA_ARGS+=("--expect-arch" "ARM")
fi

# ---------------------------------------------------------------------------
# 4. 执行 Python 构建脚本
# ---------------------------------------------------------------------------
echo ""
log_info "addon 目录 : $ADDON_DIR"
log_info "$SEP"

set +e
"$PY27" "$PY_SCRIPT" --addon-dir "$ADDON_DIR" --cc "$CC" "${EXTRA_ARGS[@]+"${EXTRA_ARGS[@]}"}"
rc=$?
set -e

echo ""
log_info "$SEP"
if [[ $rc -eq 0 ]]; then
    log_info "构建完成"
else
    log_error "构建失败 (退出码 $rc)"
fi

# ---------------------------------------------------------------------------
# 5. 产物清单
# ---------------------------------------------------------------------------
echo ""
log_info "产物清单:"
find "$ADDON_DIR" -name "*.so" | sort | while read -r f; do
    printf "    %-52s %s\n" "${f#"$ADDON_DIR"/}" "$(file -b "$f" 2>/dev/null | cut -d, -f1-2)"
done

# ---------------------------------------------------------------------------
# 6. ABI 自检（可选）
# ---------------------------------------------------------------------------
if [[ "$DO_VERIFY" -eq 1 && "$MODE" != "emit" ]]; then
    echo ""
    log_info "$SEP"
    VERIFY_SCRIPT="${SCRIPT_DIR}/verify_addon_so.py"
    if [[ -f "$VERIFY_SCRIPT" ]]; then
        "$PY27" "$VERIFY_SCRIPT" "$ADDON_DIR" || exit 1
    else
        log_warn "找不到 verify_addon_so.py，跳过 ABI 自检"
    fi
fi

exit $rc
