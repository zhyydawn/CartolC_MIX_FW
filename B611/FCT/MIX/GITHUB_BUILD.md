# 用 GitHub Actions 编译 addon 的 ARM32 .so

把 `addon/` 下的 Python 源文件编译成设备上可用的 Ubuntu ARM32 `.so`。

## 目标 ABI（实测自设备上既有的 17 个产物）

| 项 | 值 |
|---|---|
| 架构 | ELF 32-bit LSB, ARM, EABI5 |
| 浮点 ABI | hard-float（`EF_ARM_ABI_FLOAT_HARD`） |
| 动态链接器 | `ld-linux-armhf.so.3` |
| 依赖 | `libdl.so.2` `libm.so.6` `libc.so.6`（**不链接 libpython2.7**） |
| GLIBC 需求 | ≤ 2.4 |
| Python | 2.7，导出 `init<basename>` |

## 用法

### 1. 把仓库推上 GitHub

```bash
cd /Users/yingyuan/Desktop/B610_611
git init
git add .github B611/FCT/MIX
git commit -m "add addon ARM32 .so build workflow"
git remote add origin git@github.com:<你的账号>/<仓库名>.git
git push -u origin main
```

> 只推 `.github/` 和 `B611/FCT/MIX/` 即可 —— workflow 只用到这两个目录。

### 2. 触发编译

- **手动**：GitHub 页面 → Actions → `Build addon .so` → `Run workflow`
  - 可勾选 `force` 覆盖已存在的 `.so`
- **自动**：改动 `B611/FCT/MIX/addon/**/*.py` 时自动触发

### 3. 取产物

编译完成后在 workflow run 页面下载 artifact：`addon-arm32-py27-so`

解压后得到的 `.so` 直接放回 `B611/FCT/MIX/addon/` 对应位置，
再走原有的 `package_deb.sh` 打包流程。

## 工作原理

`.py` → `.so` 走的是**和设备上既有产物完全同构**的机制
（不是 Cython）：

```
.py ──python2.7 compile──▶ code object ──marshal──▶ 字节数组
                                                    │
                            内嵌进 C 扩展 ◀─────────┘
                                    │
                     gcc -shared -fPIC  ▼
                            .so  导出 init<basename>
```

运行时：`PyMarshal_ReadObjectFromString` 还原字节码 →
`_Py_PackageContext` 取导入时的全限定名 → `PyImport_ExecCodeModuleEx` 执行。

因为 py2 的导入表里 `.so` 排在 `.py`/`.pyc` 之前，
同名 `.so` 会自动优先于 `.py` 被加载，`mix.addon.*` 的导入路径与
py2 隐式相对导入（`from ads1115 import ADS1115`）全部保持不变。

## workflow 里的两个关键点

### ① armhf 的 Python 头文件必须手工拼装

CPython 2.7 的 `pyconfig.h` 里 `SIZEOF_VOID_P` / `SIZEOF_LONG`
决定 `PyObject` 等结构体的布局：

| 架构 | SIZEOF_VOID_P | SIZEOF_LONG |
|---|---|---|
| armhf | 4 | 4 |
| amd64 | 8 | 8 |

`pyconfig.h` 本身是 multiarch wrapper，按 `__ARM_EABI__` 自动路由。
如果直接用 amd64 的头文件去交叉编译，**编译能通过，但 `.so` 加载到设备上
会因结构体大小不匹配而崩溃，且没有任何编译期报错**。

所以 workflow 里取两套头文件拼装：

- 通用头文件（`Python.h` 等）← amd64 的 `python2.7-dev`
- `pyconfig.h` ← armhf 的 `libpython2.7-dev`

并用 `grep '^#define SIZEOF_VOID_P 4$'` 硬断言，防止以后回归。

### ② 新产物不引入新的 GLIBC 依赖

生成的 C 只引用 3 个符号：

```
PyMarshal_ReadObjectFromString
PyImport_ExecCodeModuleEx
_Py_PackageContext
```

**不引用任何 libc 函数**（字节码是静态数组，size 是编译期常量）。
所以用 jammy 的 glibc 2.35 工具链编译，产物对 glibc 的版本需求依然接近零，
不会因为工具链新而无法在老设备上加载。

## 本地编译（不用 GitHub）

### Ubuntu ARM 目标机（最简单）

```bash
sudo apt-get install python2.7 python2.7-dev gcc
./build_addon_so.sh --verify
```

### x86_64 Linux 交叉编译

```bash
sudo apt-get install gcc-12-arm-linux-gnueabihf python2.7
# 还需要 armhf 的 python2.7-dev 头文件（见 workflow 的 Fetch 步骤）
./build_addon_so.sh --cross --verify
```

### macOS

macOS 无法产出 ARM32 产物（Apple 的链接器不支持 ELF 目标）。
可以用本机做**语义级验证**，或走 GitHub Actions 出真产物：

```bash
./build_addon_so.sh --emit-c-only   # 只生成 .c，拿到 Ubuntu 上编译
```

## 文件说明

| 文件 | 作用 |
|---|---|
| `.github/workflows/build-addon-so.yml` | GitHub Actions workflow |
| `B611/FCT/MIX/build_addon_so.py` | 核心构建器（Python 2.7 运行） |
| `B611/FCT/MIX/build_addon_so.sh` | 包装脚本（环境探测 / 交叉编译 / 产物清单） |
| `B611/FCT/MIX/verify_addon_so.py` | 纯 Python 的 ELF ABI 自检（不依赖交叉 binutils） |

## 安全设计

- 默认**不覆盖**已存在的 `.so`（addon 内已有 17 个 ARM 产物，误覆盖会毁掉可用版本）
- 编译先落临时文件，成功后才替换目标
- 覆盖前自动备份到 `--backup-dir`
- `--expect-arch` 校验架构；`--target-arch arm` 时额外校验浮点 ABI 与 `init` 符号
- `verify_addon_so.py` 做完整 ABI 校验：架构 / 浮点 ABI / init 符号 / libpython / GLIBC
