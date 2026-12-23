#!/bin/bash
# =============================================================================
# MIX addon 打包脚本
#
# 目录约定:
#   origin/addon/   —— 原始文件
#                      · .py 源码
#                      · 厂商原厂 .so（无源码的必需二进制，如 rt_mix_board.so）
#                      · 不含本项目自建的 .so（那是构建产物）
#   build/addon/    —— 打包产物，供设备部署
#                      · origin 的全部内容
#                      · + dist/ 里自建的 .so
#                      · - 所有 .pyc / __pycache__
#                      · - 已被同名 .so 取代的 .py
#
# 为什么打包时要删 .py:
#   这些 .py 已被编译进同名 .so。运行时 Python 2 的导入表里 .so 排在
#   .py 之前，同名情况下 .so 会被优先加载，.py 永远不会被执行。
#   留着它只会造成"源码与产物不同步"的误解 —— 设备上跑的是 .so，
#   改了 .py 不重新打包就不会生效。
#
# 例外（必须保留 .py）:
#   · __init__.py      —— 删掉会破坏 Python 2 的包结构，模块无法 import
#   · 没有同名 .so 的 .py —— 纯 Python 模块，没有二进制产物，删了功能就缺了
#
# 用法:
#   ./package_addon.sh            # 完整打包
#   ./package_addon.sh --dry-run  # 只显示将要执行的删除操作
#   ./package_addon.sh --clean    # 只清空 build/
#   ./package_addon.sh --verify   # 打包后跑 ABI 校验
# =============================================================================
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/../../.." && pwd)"

ORIGIN_ADDON="$SCRIPT_DIR/origin/addon"
BUILD_ROOT="$SCRIPT_DIR/build"
BUILD_ADDON="$BUILD_ROOT/addon"
DIST_DIR="$REPO_ROOT/dist"

RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
CYAN='\033[0;36m'
NC='\033[0m'

log_info()  { echo -e "${GREEN}[INFO]${NC}  $*"; }
log_warn()  { echo -e "${YELLOW}[WARN]${NC}  $*"; }
log_error() { echo -e "${RED}[ERROR]${NC} $*"; }
log_step()  { echo -e "${CYAN}[STEP]${NC}  $*"; }

DRY_RUN=0
CLEAN_ONLY=0
DO_VERIFY=0

for arg in "$@"; do
    case "$arg" in
        --dry-run) DRY_RUN=1 ;;
        --clean)   CLEAN_ONLY=1 ;;
        --verify)  DO_VERIFY=1 ;;
        -h|--help)
            sed -n '2,32p' "$0" | sed 's/^# \{0,1\}//'
            exit 0 ;;
        *)
            log_error "未知参数: $arg"
            exit 1 ;;
    esac
done

# ---------------------------------------------------------------------------
# 前置检查
# ---------------------------------------------------------------------------
if [ ! -d "$ORIGIN_ADDON" ]; then
    log_error "找不到原始目录: $ORIGIN_ADDON"
    log_error "请先把原始文件放到 origin/addon/ 下"
    exit 1
fi

log_step "原始目录: $ORIGIN_ADDON"
log_step "输出目录: $BUILD_ADDON"
log_step "自建产物: $DIST_DIR"

# ---------------------------------------------------------------------------
# 清理 build/
# ---------------------------------------------------------------------------
if [ -d "$BUILD_ROOT" ]; then
    if [ "$DRY_RUN" = "1" ]; then
        log_info "[dry-run] 跳过清空 $BUILD_ROOT"
    else
        log_step "清空 $BUILD_ROOT"
        rm -rf "$BUILD_ROOT"
    fi
fi

if [ "$CLEAN_ONLY" = "1" ]; then
    log_info "仅清理模式，结束"
    exit 0
fi

# ---------------------------------------------------------------------------
# 1) 复制 origin -> build
# ---------------------------------------------------------------------------
if [ "$DRY_RUN" = "1" ]; then
    log_info "[dry-run] cp -a $ORIGIN_ADDON $BUILD_ADDON"
else
    mkdir -p "$BUILD_ROOT"
    log_step "复制原始文件到 build/"
    cp -a "$ORIGIN_ADDON" "$BUILD_ADDON"
fi

# ---------------------------------------------------------------------------
# 2) 放入自建的 .so（来自 GitHub Actions 回传的 dist/）
#
# dist/ 里文件名就是模块名，需要按 origin 里的相对路径放回去。
# ---------------------------------------------------------------------------
log_step "引入 dist/ 中自建的 .so"

so_added=0
if [ -d "$DIST_DIR" ]; then
    while IFS= read -r so; do
        name="$(basename "$so" .so)"

        # 在 origin 里找同名 .py 的位置，以确定 .so 该放哪
        target="$(find "$ORIGIN_ADDON" -name "$name.py" -type f -exec dirname {} \; | head -1)"
        if [ -z "$target" ]; then
            # 没有同名 .py —— 说明这个 .so 没有源码，跳过
            continue
        fi

        rel_dir="${target#$ORIGIN_ADDON/}"
        dest_dir="$BUILD_ADDON/$rel_dir"
        dest="$dest_dir/$name.so"

        if [ "$DRY_RUN" = "1" ]; then
            echo "  [dry-run] cp $so -> ${dest#$BUILD_ROOT/}"
        else
            mkdir -p "$dest_dir"
            cp -f "$so" "$dest"
        fi
        so_added=$((so_added + 1))
    done <<EOF
$(find "$DIST_DIR" -name '*.so' -type f 2>/dev/null | sort)
EOF
else
    log_warn "找不到 dist/ 目录，跳过引入自建 .so"
    log_warn "若 build/ 缺少模块，请先 git pull 取回 Actions 回传的产物"
fi

# ---------------------------------------------------------------------------
# 3) 清理字节码缓存与构建中间产物
#
# 需要清掉的三类：
#   .pyc / .pyo / __pycache__  —— Python 字节码缓存
#   *.c                        —— build_addon_so.py --keep-c 生成的 C 源码
#                                  （排查用，不该进部署包）
#   *.so.bak                   —— --force 覆盖前的备份
#                                  （CI 编译时产生，同样不该进部署包）
# ---------------------------------------------------------------------------
log_step "删除字节码缓存与构建中间产物 (.pyc / __pycache__ / *.c / *.so.bak)"

if [ "$DRY_RUN" = "1" ]; then
    find "$BUILD_ADDON" \( -name '*.pyc' -o -name '*.pyo' -o -name '__pycache__' \
                          -o -name '*.c' -o -name '*.so.bak' \) \
        2>/dev/null | sed "s|^$BUILD_ADDON|  [dry-run] rm |" || true
else
    find "$BUILD_ADDON" \( -name '*.pyc' -o -name '*.pyo' \) -delete
    find "$BUILD_ADDON" -type d -name '__pycache__' -prune -exec rm -rf {} + 2>/dev/null || true
    find "$BUILD_ADDON" \( -name '*.c' -o -name '*.so.bak' \) -delete
fi

# ---------------------------------------------------------------------------
# 4) 删除"已编译成 .so"的 .py
# ---------------------------------------------------------------------------
log_step "删除已编译成 .so 的 .py 源文件"

deleted_py=0
kept_py=0

while IFS= read -r pyfile; do
    [ -z "$pyfile" ] && continue

    base="$(basename "$pyfile")"
    name="${base%.py}"

    # __init__.py 永远保留 —— 删掉会破坏 Python 2 的包结构
    if [ "$name" = "__init__" ]; then
        kept_py=$((kept_py + 1))
        continue
    fi

    dir="$(dirname "$pyfile")"
    if [ -f "$dir/$name.so" ]; then
        rel="${pyfile#$BUILD_ADDON/}"
        if [ "$DRY_RUN" = "1" ]; then
            echo "  [dry-run] rm $rel   (已有 $name.so)"
        else
            rm -f "$pyfile"
        fi
        deleted_py=$((deleted_py + 1))
    else
        kept_py=$((kept_py + 1))
    fi
done <<EOF
$(find "$BUILD_ADDON" -name '*.py' -type f 2>/dev/null | sort)
EOF

# ---------------------------------------------------------------------------
# 5) 清理 macOS 垃圾
# ---------------------------------------------------------------------------
if [ "$DRY_RUN" != "1" ]; then
    find "$BUILD_ADDON" -name '.DS_Store' -delete 2>/dev/null || true
fi

# ---------------------------------------------------------------------------
# 汇总
# ---------------------------------------------------------------------------
echo
log_info "========================================"
if [ "$DRY_RUN" = "1" ]; then
    log_info "dry-run 完成（未实际修改文件）"
    log_info "将引入 $so_added 个 .so，删除 $deleted_py 个 .py，保留 $kept_py 个 .py"
else
    log_info "打包完成: $BUILD_ADDON"
    log_info "引入 .so : $so_added 个（来自 dist/）"
    log_info "删除 .py : $deleted_py 个"
    log_info "保留 .py : $kept_py 个（含 __init__.py 与无 .so 对应的纯 Python 模块）"
    echo
    log_info "--- build/addon 内容 ---"
    find "$BUILD_ADDON" -type f | sed "s|^$BUILD_ADDON/|  |" | sort
fi
log_info "========================================"

# ---------------------------------------------------------------------------
# 6) ABI 校验
# ---------------------------------------------------------------------------
if [ "$DO_VERIFY" = "1" ] && [ "$DRY_RUN" != "1" ]; then
    echo
    log_step "ABI 校验"
    if [ -f "$SCRIPT_DIR/verify_addon_so.py" ]; then
        python3 "$SCRIPT_DIR/verify_addon_so.py" "$BUILD_ADDON" || exit 1
    else
        log_warn "找不到 verify_addon_so.py，跳过校验"
    fi
fi
