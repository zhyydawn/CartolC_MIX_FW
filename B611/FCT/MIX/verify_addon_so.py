#!/usr/bin/env python2
# -*- coding: utf-8 -*-
"""
verify_addon_so.py
==================

对编译产出的 ``.so`` 做 ABI 自检，确保它们与设备上既有的 ``.so`` 完全同构。

检查项（全部来自对设备既有产物的实测反查）
------------------------------------------------
1. ELF 32-bit / ARM / EABI5
2. hard-float 浮点 ABI（e_flags & EF_ARM_ABI_FLOAT_HARD）
3. 导出 ``init<basename>`` 符号（py2 扩展模块的加载契约）
4. 不链接 libpython2.7（Python 符号运行时由解释器提供）
5. GLIBC 版本需求不高于既有产物的上限

用法
----
    python2 verify_addon_so.py <addon_dir> [--baseline <既有产物目录>]
"""

import os
import re
import struct
import sys

# py2 里 bytes 就是 str；py3 里两者不同。这里统一出「文本类型」与「字节类型」，
# 供下面的 _to_text 做正确的分支判断。
if sys.version_info[0] == 2:
    TEXT_TYPE = unicode          # noqa: F821  (py2 builtin)
    BYTES_TYPE = str
else:
    TEXT_TYPE = str
    BYTES_TYPE = bytes

# 设备既有产物的 ABI 基线（实测值）
BASELINE_ARCH = ("32-bit", "ARM")
BASELINE_HARD_FLOAT = True
BASELINE_MAX_GLIBC = (2, 4)      # 既有 17 个 .so 全部只需 GLIBC_2.4
FORBIDDEN_NEEDED = ("libpython2.7",)


def _to_text(msg):
    """把消息统一成 unicode 文本（py2）/ str 文本（py3）。

    三种输入都要覆盖：
      1. py2 的 str（= bytes，utf-8 编码的中文字面量）→ 需 .decode('utf-8')
      2. py2 的 unicode（如 u"静态(无动态依赖)"）→ 原样返回
      3. py3 的 str → 原样返回

    踩过的坑：早先用 `isinstance(msg, bytes)` 判断，在 py2 下
    unicode 对象既不是 bytes 也不是 str，落进了 `str(msg)` 分支，
    而 py2 的 str() 对含中文的 unicode 会按 ascii 编码 —— 于是
    UnicodeEncodeError 在这里再次抛出。
    """
    if isinstance(msg, BYTES_TYPE):
        return msg.decode("utf-8", "replace")
    if isinstance(msg, TEXT_TYPE):
        return msg
    # 其它类型（int / list / None 等）统一转成文本
    try:
        return TEXT_TYPE(msg)
    except UnicodeEncodeError:
        return TEXT_TYPE(msg, "replace")


def _reconfigure_stream(stream):
    """把标准输出/错误流切到 UTF-8，避免中文日志触发 UnicodeEncodeError。

    GitHub Actions 的 runner 上 python2.7 的 stdout 默认是 ASCII 编码，
    打印「静态(无动态依赖)」这类中文会直接抛
        UnicodeEncodeError: 'ascii' codec can't encode characters ...
    从而让校验步骤以 traceback 失败 —— 校验结果本身其实是好的。

    py3 的 stream 有 .reconfigure；py2 需要用 codecs 包装。
    返回包装后的流，调用方必须把它写回 sys.stdout / sys.stderr。
    """
    if hasattr(stream, "reconfigure"):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
            return stream
        except Exception:
            pass
    try:
        import codecs
        # 注意：包装后要保留原 stream 的引用，避免被 GC 关闭
        wrapper = codecs.getwriter("utf-8")(stream, "replace")
        stream._wb_wrapper = wrapper
        return wrapper
    except Exception:
        return stream


def log(msg):
    msg = _to_text(msg)
    try:
        sys.stdout.write(msg + "\n")
    except UnicodeEncodeError:
        # 兜底：编码确实不可用时，退化成 ascii 安全的写法
        sys.stdout.write(msg.encode("ascii", "replace") + "\n")
    sys.stdout.flush()


def fail(msg):
    msg = _to_text(msg)
    try:
        sys.stderr.write("[FAIL] %s\n" % msg)
    except UnicodeEncodeError:
        sys.stderr.write("[FAIL] %s\n" % msg.encode("ascii", "replace"))
    sys.stderr.flush()


def read_elf(path):
    """解析 ELF32 头与所需段。"""
    with open(path, "rb") as f:
        d = f.read()
    if d[:4] != b"\x7fELF":
        return None

    e_type, e_machine = struct.unpack_from("<HH", d, 0x10)
    e_flags, = struct.unpack_from("<I", d, 0x24)
    e_shoff, = struct.unpack_from("<I", d, 0x20)
    e_shentsize, e_shnum, e_shstrndx = struct.unpack_from("<HHH", d, 0x2E)

    secs = []
    for i in range(e_shnum):
        off = e_shoff + i * e_shentsize
        v = struct.unpack_from("<10I", d, off)
        secs.append(dict(name=v[0], offset=v[4], size=v[5],
                         link=v[6], entsize=v[9]))
    shstr = secs[e_shstrndx]

    def sec_name(n):
        s = shstr["offset"] + n
        e = d.index(b"\0", s)
        return d[s:e].decode()

    by_name = {}
    for s in secs:
        by_name[sec_name(s["name"])] = s

    out = dict(type=e_type, machine=e_machine, flags=e_flags,
               needed=[], init_syms=[], undefined=[])

    # .dynamic -> DT_NEEDED
    dyn = by_name.get(".dynamic")
    dynstr = by_name.get(".dynstr")
    if dyn and dynstr:
        def dstr(o):
            s = dynstr["offset"] + o
            e = d.index(b"\0", s)
            return d[s:e].decode()
        i = 0
        while True:
            tag, val = struct.unpack_from("<iI", d, dyn["offset"] + i * 8)
            if tag == 0:
                break
            if tag == 1:      # DT_NEEDED
                out["needed"].append(dstr(val))
            i += 1

    # .dynsym -> init<name> 与未定义符号
    dynsym = by_name.get(".dynsym")
    if dynsym and dynstr:
        def dstr(o):
            s = dynstr["offset"] + o
            e = d.index(b"\0", s)
            return d[s:e].decode()
        n = dynsym["size"] // dynsym["entsize"] if dynsym["entsize"] else 0
        for i in range(n):
            off = dynsym["offset"] + i * dynsym["entsize"]
            st_name, st_value, st_size, st_info, st_other, st_shndx = \
                struct.unpack_from("<IIIBBH", d, off)
            if not st_name:
                continue
            name = dstr(st_name)
            if st_shndx == 0:
                out["undefined"].append(name)
            elif (st_info & 0x0F) == 2 and name.startswith("init"):
                out["init_syms"].append(name)

    return out


def glibc_versions(path):
    """提取 .so 引用的 GLIBC_x.y 版本号。

    py2 的 re 对 bytes 模式可以隐式工作，py3 不行，所以这里显式用
    bytes 模式匹配，再解成 str —— 让脚本在 py2.7 和 py3 下都能跑。
    """
    with open(path, "rb") as f:
        d = f.read()
    found = re.findall(br"GLIBC_([0-9.]+)\x00", d)
    if not found:
        # 退化：某些工具链会在版本名后不跟 \0
        found = re.findall(br"GLIBC_([0-9.]+)", d)
    return set(m.decode("ascii") for m in found)


def vtuple(s):
    return tuple(int(x) for x in s.split("."))


def find_sos(root):
    out = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames.sort()
        for fn in sorted(filenames):
            if fn.endswith(".so"):
                out.append(os.path.join(dirpath, fn))
    return sorted(out)


def main(argv):
    # 最先做的事：把 stdout/stderr 切到 UTF-8。
    # 否则在 GitHub Actions（stdout 编码为 ascii）里打印中文会崩，
    # 让整次 ABI 校验以 traceback 收场。
    sys.stdout = _reconfigure_stream(sys.stdout)
    sys.stderr = _reconfigure_stream(sys.stderr)

    if len(argv) < 2:
        try:
            sys.stderr.write(_to_text(__doc__))
        except UnicodeEncodeError:
            sys.stderr.write(_to_text(__doc__).encode("ascii", "replace"))
        return 2

    addon_dir = os.path.abspath(argv[1])
    if not os.path.isdir(addon_dir):
        fail("目录不存在: %s" % addon_dir)
        return 1

    sos = find_sos(addon_dir)
    if not sos:
        fail("目录内没有 .so: %s" % addon_dir)
        return 1

    log("检查目录: %s" % addon_dir)
    log("产物数量: %d" % len(sos))
    log("")
    log("基线 (实测自设备既有产物):")
    log("  架构        : ELF 32-bit ARM EABI5")
    log("  浮点 ABI    : hard-float (EF_ARM_ABI_FLOAT_HARD)")
    log("  init 符号   : init<basename>")
    log("  libpython   : 不链接（运行时由解释器提供符号）")
    log("  GLIBC 上限  : <= %d.%d" % BASELINE_MAX_GLIBC)
    log("")
    log("-" * 78)

    problems = []
    for p in sos:
        rel = os.path.relpath(p, addon_dir)
        base = os.path.splitext(os.path.basename(p))[0]
        expect_init = "init" + base

        e = read_elf(p)
        if e is None:
            problems.append("%s: 不是 ELF 文件" % rel)
            log("  %-42s <<< 不是 ELF" % rel)
            continue

        issues = []

        # 1) 架构
        # ELFCLASS: e_ident[4] == 1 表示 32-bit（ET_DYN=3 是共享库类型，
        # 不是 64-bit 标志，容易看错）
        with open(p, "rb") as f:
            ei_class_raw = f.read(5)[4]
        # py2 里是 1 字节 str，py3 里是 int —— 统一成 int
        ei_class = ord(ei_class_raw) if not isinstance(ei_class_raw, int) \
            else ei_class_raw
        bits = "32-bit" if ei_class == 1 else "64-bit"
        if ei_class != 1:
            issues.append("ELF class=%d (期望 32-bit)" % ei_class)
        if e["machine"] != 40:
            issues.append("machine=%d (期望 ARM=40)" % e["machine"])

        # 2) 浮点 ABI
        hard = bool(e["flags"] & 0x400)
        if e["type"] == 3 and hard != BASELINE_HARD_FLOAT:
            issues.append("浮点 ABI=%s (期望 hard-float)" %
                          ("hard" if hard else "soft"))

        # 3) init 符号
        if e["type"] == 3:
            if expect_init not in e["init_syms"]:
                issues.append("未导出 %s (实际 %s)" %
                              (expect_init, ",".join(e["init_syms"]) or u"无"))

        # 4) 不得链接 libpython
        for nd in e["needed"]:
            for bad in FORBIDDEN_NEEDED:
                if bad in nd:
                    issues.append("不应链接 %s" % nd)

        # 5) GLIBC 需求
        gv = glibc_versions(p)
        if gv:
            top = max(gv, key=vtuple)
            if vtuple(top) > BASELINE_MAX_GLIBC:
                issues.append("GLIBC 需求 %s > %d.%d" %
                              (top, BASELINE_MAX_GLIBC[0], BASELINE_MAX_GLIBC[1]))

        if issues:
            problems.append("%s: %s" % (rel, "; ".join(issues)))
            log("  %-42s <<< %s" % (rel, "; ".join(issues)))
        else:
            # 注意 u"" 前缀：e["init_syms"] / e["needed"] 里的元素是
            # unicode（.decode() 的结果）。在 py2 里，unicode 与字节串
            # 混用做 % 格式化时，字节串会按 ascii 解码 —— 非 ASCII 的
            # 字节串（例如中文）会抛 UnicodeDecodeError。
            # 只有"无动态依赖"这一支会走到中文分支，所以之前一直没暴露。
            log("  %-42s OK   %s | init=%s | %s" % (
                rel,
                "%s %s" % (bits, "ARM"),
                ",".join(e["init_syms"]) or u"-",
                ",".join(e["needed"]) or u"静态(无动态依赖)"))

    log("-" * 78)
    log("")
    if problems:
        log("结果: %d/%d 个产物存在问题" % (len(problems), len(sos)))
        for p in problems:
            fail(p)
        return 1

    log("结果: %d/%d 个产物全部通过 ABI 校验" % (len(sos), len(sos)))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
