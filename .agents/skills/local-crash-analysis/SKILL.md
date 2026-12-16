---
name: local-crash-analysis
description: >-
  Unity 本地崩溃分析。针对 PC 崩溃或 Editor 崩溃，离线解析 Windows 转储（含附件中的 event.dmp 或本地 crash.dmp）。
  检查异常、模块与线程堆栈，可结合匹配的 PDB 符号和 Player.log 核对现场。
argument-hint: <crash_folder_path|file.dmp> [--output -]
user-invocable: true
allowed-tools: Bash, Read
---

# Unity 本地崩溃分析（离线）

先复用同一事件已核实的堆栈。脚本读取本地 DMP 文件，不能直接读取压缩包成员。若仅允许内存读取或需要核对寄存器、调用者和内存槽，说明缺口，在授权范围内补查。

## 现场与因果依据

PC 事件可从[Slardar](../bytedance-slardar/SKILL.md)或已授权的工单附件取得原件。移动端按 [GPM](../gpm-crash-analysis/SKILL.md) 支持的平台查询。跨平台标识不能直接套用。核对同一事件的架构、模块、PDB GUID/Age 和故障偏移。符号折叠时用调用者或运行时节点区分同地址回调。

区分首次异常、后续检测和次生退出。生命周期异常可结合[事故版本源码](../unity-source-research/SKILL.md)核对初始化、销毁和仍在执行的调用方。对照异常上下文、线程采集范围及实际被改写的字段。残留地址不能证明对象仍有效，转储未覆盖的内存不能当作零值，栈中残留的参数不能单独证明历史调用链。卡死可参考[线程依赖分析](../unity-hang-analysis/SKILL.md)，GPU 挂起可参考[设备与提交时间线](../unity-gpu-hang-diagnosis/SKILL.md)。

## Skill 目录结构

```
skills/local-crash-analysis/
├── SKILL.md                 # 本文件
├── scripts/
│   └── analyze_crash.py     # 主分析脚本（minidump + pefile + Windows dbghelp.dll）
└── requirements.txt         # pip 依赖
```

## 输入文件说明

| 文件 | 必须 | 说明 |
|------|------|------|
| `*.dmp` | 必须 | 显式指定文件，或传目录查找根目录及一级子目录的 `crash.dmp` |
| `Player.log` | 可选 | Unity 运行日志，含 Lua 调用栈和最后日志 |
| `UnityPlayer`、`GameAssembly` 的 DLL 和 PDB | 可选 | 按模块提供同构建文件，核实 GUID 和 Age。缺符号时保留模块名和 RVA |
| `global-metadata.dat` | 可选 | 仅检查文件头 |

显式指定 DMP 时只在同目录自动查找辅助文件。确认它们属于同一事件和构建。脚本按转储中的模块推测 Player 或 Editor，缺少依据时标为未知。

## 执行流程

### Step 1: 定位 Skill 目录

将 `SKILL_DIR` 设为本 `SKILL.md` 所在目录下 `scripts` 的绝对路径。下文 `python` 指 Python 3，Windows 默认版本过旧时改用 `py -3`。

### Step 2: 前置检查

```bash
# 检查脚本
test -f "$SKILL_DIR/analyze_crash.py" && echo "OK:scripts" || echo "MISSING:scripts"

# 检查 Python + 依赖
python --version 2>/dev/null && echo "OK:python" || echo "MISSING:python"
python -c "import minidump, pefile" 2>/dev/null && echo "OK:deps" || echo "MISSING:deps"
```

使用 Python 3。若缺少依赖且允许安装，在当前虚拟环境执行
```bash
python -m pip install -r "$SKILL_DIR/../requirements.txt"
```

### Step 3: 运行崩溃分析

```bash
# 指定附件中的转储，只打印报告
python "$SKILL_DIR/analyze_crash.py" "<path/to/event.dmp>" --output -

# 目录模式，默认打印报告并保存到该目录的 crash-report.txt
python "$SKILL_DIR/analyze_crash.py" "<crash_folder_path>"
```

### Step 4: 读取报告做深度分析

读取终端输出或已保存的报告。原始栈扫描得到的地址只作候选，需独立核实调用关系。
- `💥 异常信息` — 异常类型（ACCESS_VIOLATION / STACK_OVERFLOW 等）+ 崩溃地址
- `📚 崩溃线程堆栈` — 符号化调用栈（模块!函数名 + 偏移）
- `📄 Player.log 上下文` — 崩溃前最后 30 行日志
- `🔷 Lua 调用栈` — 最后捕获的 Lua 堆栈（如有）
- `⚠️ 关键错误` — 日志中的 ERROR/Exception 行

### Step 5: 崩溃根因分析

按以下框架分析报告内容：

#### 5.1 异常类型速查

| 异常码 | 类型 | 常见原因 |
|--------|------|----------|
| 0xC0000005 | ACCESS_VIOLATION | 野指针/空指针 + 偏移、UAF（Use-After-Free） |
| 0xC00000FD | STACK_OVERFLOW | 递归无终止条件、大型局部变量 |
| 0xC0000374 | HEAP_CORRUPTION | 写越界、double free |
| 0xE06D7363 | C++ EXCEPTION | 未捕获的 C++ 异常（`std::bad_alloc` 等） |
| 0x80000003 | BREAKPOINT | assert 失败、`__debugbreak()` |
| 0xC0000094 | DIVIDE_BY_ZERO | 除零 |

#### 5.2 堆栈解读

- 区分 **游戏帧**（`GameAssembly.dll`）和 **引擎帧**（`UnityPlayer.dll`）和 **系统帧**（`ntdll`/`kernel32`）
- 从最顶层的游戏帧追踪调用和状态写入，区分故障点与根因。
- IL2CPP 符号格式：`ClassName_MethodName_mXXXXX` → 对应 C# 类 `ClassName.MethodName`

#### 5.3 崩溃地址解读

- 低地址访问可能来自空指针加偏移，须核对指令与寄存器，不能单凭地址判定对象已释放。
- `0xCDCDCDCD...` → 未初始化内存（Debug 构建特有）
- 很大的值（如 `0xFFFFFFFFFFFFFFFF`）→ 野指针 / UAF
- 与某模块基址对齐 → 可能是虚表被覆写

#### 5.4 Lua 调用栈与 Player.log 关联

- 如果有 Lua 堆栈，优先确认崩溃发生的游戏逻辑上下文（哪个场景、哪个功能）
- Player.log 最后日志揭示崩溃前的游戏状态（场景加载、资源请求等）

#### 5.5 结论输出格式（参考 GPM 风格）

```
## 崩溃分析结论

**根因**   : 一句话总结（如：SkillComponent 空指针访问，对象在技能释放时已被销毁）
**崩溃点** : GameAssembly.dll!SkillComponent_OnHit_m12345 + 0x24
**调用链** : OnHit → ProcessDamage → GetTarget → [NULL 访问]
**Lua 上下文**: 最后 Lua 调用（场景/功能）
**修复建议**: 具体代码修改方向（如：在 OnHit 开头增加 entity 有效性检查）
**优先级** : P0-P3
```

## 常见问题

| 问题 | 原因 | 处理 |
|------|------|------|
| `堆栈提取失败` | minidump walker 不支持该 dmp 格式 | 脚本自动回退到原始栈扫描 |
| `PDB 符号为空` | PDB 版本与 DLL 不匹配 | 确认 PDB 来自同一构建 |
| `无法导入 minidump` | 依赖未安装 | 按前置检查核对 Python 环境和 requirements.txt |
| `Player.log 为空` | Editor 模式路径不同 | 手动指定 log 路径 `--log <path>` |
