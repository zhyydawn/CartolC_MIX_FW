# addon .so 构建与部署流程手册

> 适用项目：B610_611 / B611/FCT/MIX
> 目标平台：Ubuntu **16.04 · ARMv7 (armv7l) · glibc 2.23 · Python 2.7.12**
> 目标产物：`addon/**.so`（ELF32 ARM EABI5 hard-float，py2 标准扩展模块）

### 目录结构

```
B611/FCT/MIX/
├── origin/addon/          ← 原始文件（改这里）
│                            .py 源码 + 厂商原厂 .so
│   ├── __init__.py
│   ├── config/hw_profile.json
│   ├── driver/module/      16 个厂商 .so + rt_capdetect.py / uel003001.py
│   └── test_function/      MixDevice.py + i2cdetect + io_map.json
│
├── build/addon/           ← 打包产物（部署这个）
│                            origin 的内容 + dist/ 里的自建 .so
│                            - 已编译成 .so 的 .py
│                            - 所有 .pyc / __pycache__
│
├── package_addon.sh       ← 打包脚本：origin + dist/ → build/
├── build_addon_so.py      ← 核心构建器（.py → .so）
├── verify_addon_so.py     ← ABI 自检
└── WORKFLOW.md            ← 本文件
```

**为什么要删掉 `build/` 里的 `.py`**：
这些 `.py` 已被编译进同名 `.so`。运行时 Python 2 的导入表里 `.so` 排在
`.py` 之前，同名情况下 `.so` 优先被加载，`.py` 永远不会被执行。
留着它只会造成"源码与产物不同步"的误解 —— 设备上跑的是 `.so`，
改了 `origin/` 里的 `.py` 不重新打包就不会生效。

**两个必须保留 `.py` 的例外**：

| 文件 | 原因 |
|---|---|
| `__init__.py` | 删掉会破坏 Python 2 的包结构，模块无法 import |
| 无同名 `.so` 的 `.py` | 纯 Python 模块，没有二进制产物，删了功能就缺了 |

---

## 0. 三十秒速览

```
改 .py  →  git push  →  GitHub Actions 自动交叉编译
                              ↓
                     日志+产物 commit 回仓库
                              ↓
                  git pull  →  scp 到设备  →  导入验证
```

一条命令都不用记：**改完 `.py` 推上去，剩下的 `git pull` 就有结果。**

---

## 1. 环境与前提

| 组件 | 位置 | 状态 |
|---|---|---|
| 本地工作区 | `/Users/yingyuan/Desktop/B610_611` | git 仓库，`main` 分支 |
| 远程仓库 | `git@github.com:zhyydawn/CartolC_MIX_FW.git` | 已连接，SSH 免密 |
| 构建脚本 | `B611/FCT/MIX/build_addon_so.py` / `.sh` | Python 2.7 运行 |
| ABI 校验器 | `B611/FCT/MIX/verify_addon_so.py` | 纯 Python，py2/py3 均可 |
| Workflow | `.github/workflows/build-addon-so.yml` | `ubuntu-22.04` + armhf 交叉工具链 |
| 目标设备 | `root@ubuntu-arm`（Ubuntu 16.04 / armv7l） | **无 gcc**，需 scp 部署 |

> **设备没有 C 编译器**（`which gcc` → rc=1）。
> Python 横幅里的 `[GCC 5.4.0 20160609]` 是**解释器自身的编译版本**，不代表设备装了 gcc。
> 所以编译必须在 GitHub Actions 上做，产物再 scp 过去。

---

## 2. 日常流程（改代码 → 上设备）

### 步骤 1 · 改 `.py`

在 `B611/FCT/MIX/origin/addon/` 下直接改，例如：

```
B611/FCT/MIX/origin/addon/
├── __init__.py
├── driver/module/
│   ├── __init__.py
│   ├── uel003001.py          ← 会编译成 uel003001.so
│   └── rt_capdetect.py      ← 会编译成 rt_capdetect.so
└── test_function/
    ├── __init__.py
    └── MixDevice.py         ← 会编译成 MixDevice.so
```

规则：

- **只改 `.py`**。`.so` 是产物，不要手改。
- `__init__.py` **永远保持 `.py`**，不要变成 `.so`（会破坏包结构）。
- `origin/addon/` 里**不放自建的 `.so`** —— 那些是产物，统一放 `dist/`。
  本地编译时脚本会把新 `.so` 写在 `.py` 旁边，记得用
  `git rm --cached` 把它从版本控制里摘掉，别提交进 `origin/`。
- 本地直接跑构建脚本时，已经存在同名 `.so` 的模块**默认不会被覆盖**
  （保护既有可用产物），确实要重编时加 `--force`（见 §4）。
  **push 触发的 CI 不受此限制**，会强制重编。

### 步骤 2 · 推送，触发自动编译

```bash
cd /Users/yingyuan/Desktop/B610_611
git add B611/FCT/MIX/origin/addon
git commit -m "fix(mix): 修正 starlordEnable 的 channel 与 index"
git push origin main
```

push 后 GitHub Actions 自动触发。路径过滤规则（见 `.github/workflows/build-addon-so.yml`
的 `on.push.paths`）：

| 改动路径 | 是否触发 |
|---|---|
| `origin/addon/**/*.py` | ✅ 触发（重新编译成 `.so`） |
| `origin/addon/**/*.json` | ✅ 触发（配置不进二进制，但 `build/addon/` 需重新打包才同步） |
| `build_addon_so.py` / `build_addon_so.sh` | ✅ 触发 |
| `verify_addon_so.py` / `package_addon.sh` | ✅ 触发 |
| `.github/workflows/build-addon-so.yml` | ✅ 触发 |
| `origin/addon/**` 下的 `.so` / `.c` | ❌ 不触发（避免 CI 回传产物时自触发循环） |
| `build/`、`dist/`、`build-logs/` | ❌ 不触发（都是产物目录） |

> **push 触发时 CI 会强制加 `--force`**，即全部 `.py` 重编一遍，不是增量。
> 手动触发（`workflow_dispatch`）默认**不加** `--force`，已有的 `.so` 会被跳过，
> 需要重编时要在输入框把 `force` 勾上。

### 步骤 3 · 等编译（2~4 分钟）

Actions 会依次做：

1. 装交叉工具链 + Python 2.7
2. 工具链自检（编一个探针程序验证 sysroot 完整）
3. 拉 **armhf** 的 Python 2.7 头文件（含 `pyconfig.h`）+ `libcrypt-dev`
4. `origin/addon/**/*.py` → marshal 字节码 → 交叉编译 → `.so`
5. ABI 校验（架构 / 浮点 / init 符号 / libpython / GLIBC）
6. 跑 `package_addon.sh` 生成 `build/addon/` 打包目录
7. **把日志、产物、打包目录 commit 回仓库**

> 第 6 步在 CI 里也执行，所以**远程仓库的 `build/addon/` 本身就是可部署的**。
> 本地再跑一次 `package_addon.sh` 是为了用本机的 `dist/` 覆盖它 —— 两者
> 应当完全一致，可以直接对比。

### 步骤 4 · 取产物

```bash
cd /Users/yingyuan/Desktop/B610_611
git pull
```

取回内容：

| 路径 | 内容 |
|---|---|
| `build/addon/` | **打包好的部署目录**（19 个 `.so` + 4 个 `__init__.py`，无 `.pyc`） |
| `dist/MixDevice.so` | 新编译的 MixDevice 扩展 |
| `dist/uel003001.so` | 新编译的 uel003001 扩展 |
| `dist/rt_capdetect.so` | 新编译的 rt_capdetect 扩展 |
| `dist/MixDevice.c` | 生成的 C 源码（排查用） |
| `build-logs/compile.log` | 完整编译日志 |
| `build-logs/fetch.log` | 头文件获取日志 |
| `build-logs/verify.log` | ABI 校验报告 |
| `build-logs/elf-info.txt` | 全部 `.so` 的架构/依赖/GLIBC 需求 |

> **为什么走 git 而不是下载 artifact？**
> GitHub 的 job 日志接口对非管理员账号返回 403，未认证 REST 配额只有 60 次/小时，
> 两条路都不适合自动化诊断。commit 回仓库后，任何能 clone 的人都能直接拿到日志和产物。

### 步骤 5 · 打包并部署到设备

CI 跑完后先在本地打包（把 `origin/` + `dist/` 合成 `build/`）：

```bash
cd B611/FCT/MIX
./package_addon.sh --verify      # 打包 + ABI 自检
```

`package_addon.sh` 做四件事：

| 步骤 | 动作 |
|---|---|
| 1 | `origin/addon/` → `build/addon/` 整体复制 |
| 2 | 从 `dist/` 取自建的 `.so` 放进对应位置 |
| 3 | 删除所有 `.pyc` / `__pycache__` |
| 4 | 删除已被同名 `.so` 取代的 `.py`（`__init__.py` 保留） |

然后整个 `build/addon/` 传到设备：

```bash
cd B611/FCT/MIX
scp -r build/addon root@<设备IP>:/mix/
```

> `build/addon/` 里已经没有 `.py` 和 `.pyc`（除了必须保留的 `__init__.py`
> 和纯 Python 模块），传到设备后覆盖 `/mix/addon/` 即可。
> 设备上的旧 `.pyc` 建议先清掉，避免和 `.so` 版本不一致造成混淆：

```bash
# 设备上执行
find /mix/addon -name '*.pyc' -delete
find /mix/addon -name '__pycache__' -type d -exec rm -rf {} +
```

### 步骤 6 · 设备端验证

```bash
# 设备上执行
cd /mix
file addon/test_function/MixDevice.so
# 期望：ELF 32-bit LSB shared object, ARM, EABI5 version 1 (SYSV)

python2.7 -c "
import sys; sys.path.insert(0,'/mix')
from addon.test_function import MixDevice
print('导入成功:', MixDevice.__name__)"
```

通过后按原有 `package_deb.sh` 流程打包即可。

---

## 3. 手动触发 / 强制重编

GitHub 页面 → Actions → `Build addon .so` → `Run workflow`：

| 输入 | 作用 |
|---|---|
| `force` | 勾选后覆盖已存在的 `.so`（**慎用**，会替换掉既有可用产物） |

强制重编某个模块的本地等价命令：

```bash
python2.7 build_addon_so.py \
    --addon-dir B611/FCT/MIX/origin/addon \
    --cc arm-linux-gnueabihf-gcc \
    --target-arch arm --expect-arch ARM \
    --include-dir <armhf头文件目录> \
    --force --backup-dir ./_so_backup \
    --keep-c --verify
```

---

## 4. 备选路线（不用 GitHub）

| 场景 | 命令 |
|---|---|
| 设备能装 gcc（ABI 天然 100% 匹配，**最推荐**） | `apt-get update && apt-get install -y gcc` 后 `python2.7 build_addon_so.py --addon-dir /mix/origin/addon --cc gcc` |
| x86_64 Linux 交叉编译 | `sudo apt-get install gcc-12-arm-linux-gnueabihf python2.7` 后 `./build_addon_so.sh --cross --verify` |
| 只生成 C，拿到别处编 | `./build_addon_so.sh --emit-c-only` |
| macOS 本机 | Apple 链接器不支持 ELF 目标，**产不出 ARM .so**，只能做语义级验证 |

Ubuntu ARM 目标机（最简单，设备本机就是 ARM）：

```bash
sudo apt-get install python2.7 python2.7-dev gcc
./build_addon_so.sh --verify
```

设备原生编译的前提是能连 apt 源。产线设备常无外网，所以默认走 GitHub。

---

## 5. 排障速查

| 症状 | 根因 | 处理 |
|---|---|---|
| `PY2ARMHF_INC: unbound variable` | `GITHUB_ENV` 里写了不含 `=` 的裸行 → runner 抛异常、**整个文件变量全丢** | 只写 `KEY=VALUE` 形式的行 |
| `'-mfloat-abi=hard': selected architecture lacks an FPU` | 单独给 `-march` 会重置 FPU 选择 | 必须 `-march=armv7-a -mfpu=vfpv3-d16 -mfloat-abi=hard` |
| `fatal error: stdio.h: No such file or directory` | 交叉 libc 没装（交叉 gcc 只 *recommends* 它们） | 显式装 `libc6-dev-armhf-cross` + `linux-libc-dev-armhf-cross` |
| `fatal error: crypt.h: No such file or directory` | `Python.h` 无条件 include `<crypt.h>`，交叉工具链不带 | 补 armhf 的 `libcrypt-dev` |
| 编译过了但设备加载就崩（无任何编译期报错） | 用了 amd64 的 `pyconfig.h`（`SIZEOF_VOID_P=8`） | 必须用 armhf 的 `pyconfig.h`，并断言 `SIZEOF_VOID_P == 4` |
| `UnicodeDecodeError: 'ascii' codec` in verify | py2 下 unicode 与字节串混用做 `%` 格式化 | 中文字面量加 `u""` 前缀 |
| Actions 页面看不到日志 | job 日志接口要管理员权限 | 看仓库里的 `build-logs/`（已自动回传） |
| `git pull` 后没有新产物 | `.gitignore` 是白名单模式，`dist/` `build-logs/` 被忽略 | 加 `!/dist/` `!/build-logs/`（放在 `*.c` 规则**之后**） |
| `git add` 提示 "ignored by one of your .gitignore files" | 同上，新增源文件被白名单挡掉 | 在 `.gitignore` 里为该路径加 `!` 放行行，或 `git add -f` |
| 改了 `.py` 推送后设备行为没变 | push 触发时没带 `--force`，构建脚本跳过了已存在的 `.so` | workflow 已改为 push 时强制 `--force` |
| 改了 `.py` 推送后 `.so` 没更新 | 编译目标目录指向了旧的 `addon/` | 编译目标是 `origin/addon/`，产物在 `dist/` |
| `build/` 里出现 `.c` 文件 | `build_addon_so.py --keep-c` 的产物没被清掉 | `package_addon.sh` 已加 `*.c` 清理 |
| `build/` 里出现 `.so.bak` | `--force` 覆盖前的备份留在原地 | `package_addon.sh` 已加 `*.so.bak` 清理 |
| 设备上模块行为与源码不符 | 设备 `/mix/addon/` 里还留着旧的 `.py` / `.pyc` | 部署 `build/addon/` 后清掉设备上的 `.pyc` |

---

## 6. 产物 ABI 基线（供比对）

设备上既有 17 个 `.so` 实测基线：

| 项 | 值 |
|---|---|
| 架构 | ELF 32-bit LSB, ARM, EABI5 |
| 浮点 ABI | hard-float（`EF_ARM_ABI_FLOAT_HARD`） |
| CPU 属性 | `.ARM.attributes` → `Tag_CPU_arch = "7-A"` |
| 动态链接器 | `ld-linux-armhf.so.3` |
| 依赖 | `libdl.so.2` `libm.so.6` `libc.so.6`（**不链接 libpython2.7**） |
| GLIBC 需求 | ≤ 2.4（设备 glibc 为 2.23） |
| 导出符号 | `init<basename>` |

**新编译的产物实测更好**：`MixDevice.so` / `uel003001.so` 的 `.dynamic` 里
**连一条 `DT_NEEDED` 都没有**，GLIBC 版本需求为空 —— 因为生成的 C 只引用
`PyMarshal_ReadObjectFromString` / `PyImport_ExecCodeModuleEx` / `_Py_PackageContext`
三个 Python 符号，不碰任何 libc 函数。

---

## 7. 机制说明：`.py` → `.so` 不是 Cython

和设备上既有产物**完全同构**的机制：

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
`mix.addon.*` 的导入路径与 py2 隐式相对导入（`from ads1115 import ADS1115`）
全部保持不变。

### 7.1 armhf 的 Python 头文件必须手工拼装

CPython 2.7 的 `pyconfig.h` 里 `SIZEOF_VOID_P` / `SIZEOF_LONG` 决定
`PyObject` 等结构体的布局：

| 架构 | SIZEOF_VOID_P | SIZEOF_LONG |
|---|---|---|
| armhf | 4 | 4 |
| amd64 | 8 | 8 |

`pyconfig.h` 本身是 multiarch wrapper，按 `__ARM_EABI__` 自动路由。
如果直接用 amd64 的头文件去交叉编译，**编译能通过，但 `.so` 加载到设备上
会因结构体大小不匹配而崩溃，且没有任何编译期报错**。

所以 workflow 里取**一个** armhf 包就够了 —— `libpython2.7-dev` 本身就同时提供
通用头文件和 armhf 的 `pyconfig.h`：

- `/usr/include/python2.7/*.h` ← armhf 的 `libpython2.7-dev`（92 个通用头文件）
- `pyconfig.h` ← armhf 的 `libpython2.7-dev`（`arm-linux-gnueabihf/` 下的真实版本）

并用 `grep '^#define SIZEOF_VOID_P 4$'` 硬断言，防止以后回归。

另外 `Python.h` 会无条件 `#include <crypt.h>`，而 `crypt.h` 由 `libcrypt-dev`
提供，**交叉工具链不自带**，必须单独补 armhf 版本
（`struct crypt_data` 含指针，32/64 位布局不同）。

### 7.2 交叉 libc 必须显式安装

`gcc-arm-linux-gnueabihf` 只是 *recommends*（不是 depends）
`libc6-dev-armhf-cross` 和 `linux-libc-dev-armhf-cross`。
如果装的时候带了 `--no-install-recommends`，交叉 libc 头文件就缺失，
编译会报 `fatal error: stdio.h: No such file or directory`。
所以 workflow 里显式列出这两个包，并加了一步工具链自检
（先编一个探针程序验证 sysroot 完整）。

### 7.3 编译目标参数要带 `-mfpu`

单独指定 `-march=armv7-a` 会把 FPU 选择重置为「无」，于是
`-mfloat-abi=hard` 被 cc1 拒绝：

```
cc1: error: '-mfloat-abi=hard': selected architecture lacks an FPU
```

设备上既有 17 个 `.so` 的 `.ARM.attributes` 里 `Tag_CPU_arch = "7-A"`，
Ubuntu armhf 的默认 FPU 是 `vfpv3-d16`，所以目标是：

```
-march=armv7-a -mfpu=vfpv3-d16 -mfloat-abi=hard
```

### 7.4 `GITHUB_ENV` 只能写 `KEY=VALUE`

runner 解析 `GITHUB_ENV` 时，遇到**不含 `=`** 的行会抛异常，
结果是整个文件的变量**全部丢失**，下一步报
`PY2ARMHF_INC: unbound variable`。因为头文件步骤带
`continue-on-error`，这个异常会被静默吞掉，非常难查。
写 `GITHUB_ENV` 时不要多写裸路径行。

---

## 8. 相关文件

| 文件 | 作用 |
|---|---|
| `.github/workflows/build-addon-so.yml` | GitHub Actions workflow（交叉编译 + 日志回传） |
| `B611/FCT/MIX/build_addon_so.py` | 核心构建器（Python 2.7 运行） |
| `B611/FCT/MIX/build_addon_so.sh` | 包装脚本（环境探测 / 交叉编译 / 产物清单） |
| `B611/FCT/MIX/verify_addon_so.py` | 纯 Python 的 ELF ABI 自检（不依赖交叉 binutils） |
| `B611/FCT/MIX/package_addon.sh` | 打包脚本：`origin/` + `dist/` → `build/`（删 `.py`/`.pyc`） |
| `B611/FCT/MIX/WORKFLOW.md` | 本文件：流程手册 + 构建原理 + 踩坑详解 |

### 构建脚本的安全设计

- 默认**不覆盖**已存在的 `.so`（`origin/addon/` 内已有 16 个厂商 ARM 产物，误覆盖会毁掉可用版本）
  —— 但 push 触发 CI 时会强制 `--force`，确保产物与源码同步
- 编译先落临时文件，成功后才替换目标
- 覆盖前自动备份到 `--backup-dir`
- `--expect-arch` 校验架构；`--target-arch arm` 时额外校验浮点 ABI 与 `init` 符号
- `verify_addon_so.py` 做完整 ABI 校验：架构 / 浮点 ABI / init 符号 / libpython / GLIBC
