# 阶段一实验报告｜冗余零扩展消除与合成负载

## 1. 项目背景与研究问题

本项目研究如何在已经编译、链接的 x86-64 程序中，利用物理寄存器的数据流事实，安全删除仍然存在的冗余零扩展指令。实现依托 LLVM BOLT，而不是修改源程序的计算逻辑，也不是仅在汇编文件中手工删除指令后比较性能。

BOLT 是链接后的优化工具：它读取 ELF、重定位信息和可选的 profile信息，恢复函数及基本块，在修改指令或布局后重新生成可执行文件。因此，“链接后”并不意味着代码地址是固定的。只要某条指令被删除，重新输出时后续指令、分支位置和函数布局都可能变化。这一特点既提供了潜在的优化空间，也要求性能实验区分指令改变可能受到的布局影响。

本研究围绕三个问题展开：

1. 一条看起来像自拷贝的 32 位 MOV，什么时候真的可以删除？
2. 能否在 BOLT 恢复的物理寄存器控制流图上，形成保守、可验证的删除条件？
3. 观察到加速后，如何确认代码确实发生了目标转换，并排查“仅由地址变化产生收益”的解释？

本报告采用固定基线：

```text
LLVM commit: 93c2450c8d49f4f76b6851dbe1b48154b2706392
版本：LLVM 24.0.0git
候选源码：bolt/lib/Passes/BinaryPasses.cpp
针对性测试：bolt/test/X86/redundant-zext.s
```

## 2. 指令语义：为什么不能直接删除自拷贝

### 2.1 32 位写入具有额外语义

在 x86-64 上，对通用寄存器低 32 位的写入会将对应 64 位寄存器的高 32 位清零。例如：

```asm
# 假设 RAX 原来是 0x1234567800000001
movl %eax, %eax
# RAX 变为 0x0000000000000001
```

所以，源寄存器和目的寄存器同名，不代表这条指令没有作用。若下游以 64 位方式使用 RAX，随意删除可能直接改变程序结果。

可以删除的典型情形是：

```asm
addl $1, %eax       # 写 EAX，同时使 RAX 高 32 位为零
movl %eax, %eax     # 此时再次清零没有新增作用
```

第二条指令不再改变任何寄存器值，也不访问内存、不修改条件标志，删除它仍可以保持这一位置前后的程序可观察状态。

反例则包括：

```asm
movq %rdi, %rax     # 64 位来源，高位未知
movb $2, %al        # 只写低 8 位，不能证明高 32 位为零
movl %eax, %eax     # 仍承担清零作用，应保留
```

### 2.2 为什么要分析所有路径

一个基本块可能由多个前驱到达。如果左侧路径执行了 `movl`，右侧路径只执行了 `movq`，在合流点不能因为左侧证明成立就删除自拷贝。只有**每条到达路径**都能证明高位为零时，事实才可以保留。

本项目不使用 profile 热度、采样结果、某一次实际输入，作为安全删除的证明。它们只能帮助确定优化和测试的重点，不能代替指令语义与控制流条件。

## 3. 优化设计

### 3.1 目标和适用范围

新增选项：

```text
--eliminate-redundant-zext=false   默认关闭
--eliminate-redundant-zext=true    启用
```

实现接入 BOLT 已有的 `ShortenInstructions` 阶段。关闭选项时不运行新增分析；开启后，先做冗余零扩展删除，再继续已有的指令缩短逻辑。因此，还要求外层 `shorten-instructions` 阶段处于启用状态。

本原型重点处理：高频循环中存在重复 32 位自拷贝、其高位事实能被保守分析证明的情形。没有目标指令、目标处高位未知，或事实被不支持的指令打断时，预期不做删除。机会很冷时，即使删除成功，也未必能观察到整体加速。

### 3.2 数据流事实与合流

对每个物理 64 位通用寄存器记录一个事实：

> `Known[R] = true` 表示能够保证当前位置寄存器 R 的高 32 位为零。

实现使用 `BitVector` 存放事实，并为基本块维护 `In` 和 `Out`。入口、异常 landing pad 以及不能建立来源保证的地方，从“全部未知”开始；其他基本块对所有前驱的 `Out` 求交集。

```text
入口或 landing pad：In = 空集
普通合流块：       In = 各前驱 Out 的交集
逐条扫描指令：     State = Transfer(State, Inst)
块出口：           Out = State
反复传播，直到 Out 不再变化
```

初始状态全部未知，循环中通过迭代积累可证明的事实。这样的策略可能漏掉合法机会，但不会用“尚未证明”代替“已经证明”，符合保守分析原则。分析完成并收敛后才开始删除，避免边推测边改写。

### 3.3 保守的指令处理规则

| 类别 | 处理方式 | 例子或原因 |
| --- | --- | --- |
| 白名单中的无条件 32 位写入 | 对应完整 64 位寄存器建立高位为零事实 | `MOV32rr/ri/rm`、若干 `MOVZX32`、`LEA32r`、32 位 ADD/SUB/AND/OR/XOR、INC/DEC/NEG/NOT 的已列明形式 |
| 明确不写通用寄存器的比较、测试、直接分支 | 保留已有事实 | 白名单中的 CMP、TEST、JCC、JMP，不是所有比较或分支 opcode 都自动支持 |
| CFI、NOP | 保留事实 | 不改变本分析关心的寄存器状态 |
| 其他指令 | 清空全部事实 | 包括未建模的部分写、调用、64 位写入，以及移位等，优先确保保守性。 |

建立事实还要求指令描述中只有一个显式定义、目的操作数是 4 字节寄存器，并能映射到完整 8 字节别名。当前白名单是有限的 opcode 名称集合，不是完整的 x86 语义解释器。

移位特意不作为建立事实的依据。例如变量移位在有效移位计数为零时可能不发生写入，不能套用“看到 32 位目的操作数就必然清零”的简化规则。条件移动也未纳入当前建立事实的白名单。

### 3.4 最终删除条件

只有同时满足以下条件才删除：

- 指令为 `MOV32rr`，源、目的为相同的物理寄存器；
- 操作数是 32 位寄存器，对应完整 64 位寄存器已有高位为零事实；
- 指令没有独立标签，也没有固定大小标注，避免破坏需要保留的位置约束；
- 函数满足本原型的可分析范围，且数据流分析已收敛。

代码中的核心判断如下，完整实现以 [补丁](../optimization.patch) 为准：

```cpp
if (BC.MIB->getRegSize(Reg) == 4 &&
    State.test(BC.MIB->getAliasSized(Reg, 8))) {
  I = BB.eraseInstruction(I);
  ++Removed;
  continue;
}
```

它前面还有 opcode、操作数相等、标签和大小检查，不能脱离这些条件单独使用。

### 3.5 正确性论证与资源边界

论证分为两步。首先，白名单传递函数只在无条件 32 位写入后建立事实，保留类指令不会破坏事实，未知情况清空事实，合流采用交集，因此任何保留下来的事实都要求所有已建模路径满足条件。其次，在高位已经为零时，32 位自拷贝既不改变低位，也不改变高位、标志或内存，因此删除保持状态。

这是一项基于所建模指令语义的设计论证，加上测试证据，不是对整个 x86 指令集和所有 ELF 的形式化验证。

为控制分析成本，非 simple、被忽略、多入口函数直接跳过；基本块超过 4096 或指令超过 32768 的函数跳过；传播超过 100 轮仍未收敛则不改写。开启选项后即使不删除，也可能产生分析时间开销，当前结果未量化大规模二进制上的工具运行时成本。

## 4. 具体实现与已有优化的关系

### 4.1 代码阅读定位

补丁应用到固定提交后，可按以下位置阅读；行号针对本次候选源码，后续修改可能变化。

| 位置 | 内容 |
| --- | --- |
| `BinaryPasses.cpp` 第 136 行 | 选项定义，默认关闭。 |
| `definesZeroUpper32`，第 1188 行 | 建立高位为零事实的 opcode 白名单。 |
| `preservesZeroUpper32`，第 1202 行 | 不破坏已有事实的指令白名单。 |
| `transferZeroUpper32`，第 1214 行 | 指令传递、寄存器别名检查和未知情况清空。 |
| `eliminateRedundantZExt`，第 1241 行 | 函数过滤、CFG 迭代、收敛后删除。 |
| `ShortenInstructions::runOnFunctions`，第 1344 行 | 与已有阶段集成及删除数量统计。 |
| [redundant-zext.s](../tests/redundant-zext.s) | 单测输入、OFF/ON 反汇编检查与执行路径。 |

补丁没有引入前期的 CMOV 修复或跳转表改动。独立 worktree 的目的，是让性能和功能结果能够对应到这一项候选实现，而非若干优化叠加。

### 4.2 本项目的改进范围

冗余扩展消除本身不是新的编译原理，LLVM 编译器内已有相关处理。BOLT 中也有已有自拷贝识别与局部清理逻辑，但不能据此无条件删除具有清高位语义的 32 位自拷贝。

本项目的贡献为：**在固定 BOLT 基线上，通过跨基本块的物理寄存器高位事实，补充对一类可证明冗余的 32 位自拷贝的链接后消除，并提供明确开关与验证方法。** 本实验分析使用机器指令和物理寄存器，不依赖源语言类型、源码可得性或重新编译业务程序。但实现中编译器已经消除了很多同类指令，因此寻找高动态覆盖率的真实负载并不容易，这也是需要同时安排压力测试与真实组件测试的原因。

## 5. 实验环境与独立构建

### 5.1 环境记录

| 项目 | 本次配置 |
| --- | --- |
| 宿主 | 共享服务器 solegpu1，Intel Xeon Gold 6326，x86-64 |
| 宿主系统 | Ubuntu 24.04.2，Linux 6.8.0-78-generic |
| 正式计时 CPU | 逻辑 CPU 2 |
| LLVM 配置 | Release，assertions 开启，X86，clang/lld/bolt，tests 开启，BOLT runtime 开启 |
| 构建工具 | CMake 3.31.10，Ninja；编译器 `/usr/bin/clang`、`clang++` |
| 候选 BOLT SHA-256 | `89c143530977a3bcef3eff5b5a020fda2d5e09a2665444c3bea03c18cff1f9c1` |
| Docker 镜像 | `bolt-zext-candidate:93c2450`，实际镜像身份见 README 与 MANIFEST |


### 5.2 源码重建方法

已有交付镜像可直接运行；需要审查或重新构建源码时，在包含完整 LLVM 仓库的环境中执行。以下以原实验目录为例，`git worktree add` 仅用于创建新的实验工作树，不应覆盖已存在的目录：

```bash
cd /home/jxli/project01

git -C llvm-project worktree add --detach llvm-zext-review \
  93c2450c8d49f4f76b6851dbe1b48154b2706392

git -C llvm-zext-review apply --check \
  /home/jxli/project01/deliverables/zext-project/optimization.patch
git -C llvm-zext-review apply \
  /home/jxli/project01/deliverables/zext-project/optimization.patch

.venv-build/bin/cmake -S llvm-zext-review/llvm -B build-zext-review -G Ninja \
  -DCMAKE_BUILD_TYPE=Release \
  -DCMAKE_C_COMPILER=/usr/bin/clang \
  -DCMAKE_CXX_COMPILER=/usr/bin/clang++ \
  -DCMAKE_MAKE_PROGRAM="$PWD/.venv-build/bin/ninja" \
  -DLLVM_ENABLE_PROJECTS='clang;lld;bolt' \
  -DLLVM_TARGETS_TO_BUILD=X86 \
  -DLLVM_ENABLE_ASSERTIONS=ON \
  -DLLVM_INCLUDE_TESTS=ON \
  -DBOLT_ENABLE_RUNTIME=ON \
  -DLLVM_PARALLEL_LINK_JOBS=2

.venv-build/bin/ninja -C build-zext-review -j 16 \
  llvm-bolt clang ld.lld llvm-mc llvm-objdump FileCheck bolt-test-depends

build-zext-review/bin/llvm-lit -v \
  llvm-zext-review/bolt/test/X86/redundant-zext.s
```

`-S/-B` 指源码和构建目录；`Release` 用于优化构建；assertions 保留内部断言；`X86` 限定目标；`-j 16` 是构建并发数，应按可用内存调整；链接并发为 2 以限制内存占用。`llvm-lit` 是配置过程中生成的脚本，不应作为 Ninja 构建目标。测试依赖由 `bolt-test-depends` 准备。


### 5.3 Docker 能控制什么

容器冻结了用户态依赖、候选 BOLT、输入 ELF、profile 和脚本。每轮 OFF/ON 共用这些条件，计时工作量一致，执行顺序平衡，并固定 CPU 亲和性。

容器不能冻结宿主微架构、内核、CPU 调频、SMT 竞争和其他用户任务。CPU 亲和性也不等于独占。因而可保证的是明确、可核查的同机配对设计与文件身份，不是“完全没有环境噪声”。正式容器比值范围仍较宽，原始数据必须保留。操作命令及参数逐项说明见 [复现指南](REPRODUCE.md)。

## 6. 正确性与回归验证

### 6.1 针对性测试

单测同时使用静态检查和动态执行。静态检查确认指定函数中目标指令消失或保留；动态执行调用这些函数，检查 64 位结果与条件标志，失败则以非零状态退出。

| 测试函数/情形 | 预期 | 验证重点 |
| --- | --- | --- |
| `positive` | 删除 | 先前 32 位写入建立事实；跨 CMP 保持；删除不能破坏后续 SETE 使用的条件标志。 |
| `merge_good` | 删除 | 两条前驱路径都写入 32 位值，合流后事实成立。 |
| `merge_bad` | 保留 | 一条路径高位未知，交集不能给出删除保证。 |
| `unknown` | 保留 | 64 位输入可能带非零高位。 |
| `partial` | 保留 | 修改低 8 位不能证明高 32 位为零。 |
| `callee_result` | 保留 | 调用返回值不能根据 ABI 想当然地视为零高位。 |
| `variable_shift` | 保留 | 移位计数为零/非零分别执行，防止不正确的无条件写入假设。 |

候选测试的实际结果见 [针对性 lit 日志](results/records/test-zext-clean-candidate.log)。合成实验还比较循环次数 `1、3、1000、1000000000` 的原始/OFF/ON 输出。驱动使用模 2³² 的参考计算，大工作量不会因错误地使用 64 位累加而掩盖溢出语义。

### 6.2 完整测试集与环境问题

第一次测试发现 820 项，得到：

```text
Total Discovered Tests: 820
  Excluded         :   1
  Unsupported      : 281
  Passed           : 537
  Expectedly Failed:   1
```

记录见 [首次测试日志](results/records/test-bolt-zext-clean.log)、[排除环境冲突后的日志](results/records/test-bolt-zext-clean-excluding-setup-race.log) 和 [隔离测试产物](results/records/setup-race-isolated/)。

## 7. 性能实验设计

### 7.1 为什么先使用合成负载

为了独立验证机制，汇编内核设置八个互相独立的 32 位累加器，每轮分别加 1 到 8，并在每个 ADD 后放置一条对应的 32 位自拷贝。这样既能确认高位事实成立，也能使目标指令具有足够高的动态占比。

```asm
addl $1, %eax
movl %eax, %eax
addl $2, %edx
movl %edx, %edx
# 其余六组结构相同
```

循环结束后把八个结果按 64 位求和。参考值为：

```text
expected(n) = Σ(i=1..8) uint32_t(n × i)
```

当 `n=1000000000` 时，期望输出是 `18820130816`。完整源码见 [kernel.S](workload/kernel.S) 和 [driver.c](workload/driver.c)。这些指令是为机制测试显式设置的，不代表普通优化编译后的业务代码会有相同密度。

### 7.2 公平对照与测量口径

OFF/ON 共用相同 BOLT 二进制、原始输入与 profile，关闭 ICP，并保持其他选项一致。OFF 不是原始程序，而是“关闭新增优化后经过 BOLT 处理”的程序，避免把 BOLT 自身其他改写的收益误计为本项目收益。

每次正式执行使用相同工作量。计时前先校验输出，再分别预热两次；每轮串行执行两个版本，平衡先后顺序，保留逐轮墙钟耗时。计时包含进程启动等开销，因此正式负载选取约秒级执行时间。

每轮定义：`S = T_OFF / T_ON`。报告取所有轮次 S 的中位数。大于 1 为 ON 更快；对应的代表性时间降幅为 `1 - 1/S`。不同对照的中位数不能机械相乘，也不能把百分比直接相加作因果分解。

### 7.3 OFF/PAD/ON 布局控制

仅比较 OFF 和 ON 无法排除布局影响：ON 删除 20 字节后，后续 ADD、循环分支和尾部指令地址都会变化。为此，从 OFF 的 ELF 直接构造 PAD：

1. 反汇编定位八条自拷贝，要求其长度只能是实际观察到的 2 或 3 字节；
2. 根据 ELF `PT_LOAD` 段把虚拟地址映射到文件偏移，核对待改写字节；
3. 四条 2 字节指令替换为 `66 90`，四条 3 字节指令替换为 `0f 1f 00`；
4. 不重新链接或运行 BOLT 布局，其他文件字节保持不变；
5. 检查 OFF/PAD 指令地址和长度映射相同，并比较多个工作量下输出；
6. 采用三组版本全部六种顺序，24 轮中每种顺序出现 4 次。

因此，OFF/PAD 控制了地址位置，观察的是同位置 MOV 与 NOP 的差别，NOP 仍可能被取指、解码，只不过会削减这种布局上的影响。脚本快照见 [layout_control.py](results/records/methods/layout_control.py)，布局核对与地址列表见 [原始摘要](results/records/layout-control-cme6s3m7/summary.json)。

## 8. 实验结果与证据链

### 8.1 静态改写与正式合成测试

干净构建的 BOLT 日志报告删除 8 条已证明冗余的自拷贝。真实反汇编节选如下：

```asm
# OFF，循环入口 0x800017
800017: 83 c0 01    addl $0x1, %eax
80001a: 89 c0       movl %eax, %eax
80001c: 83 c2 02    addl $0x2, %edx
80001f: 89 d2       movl %edx, %edx

# ON，入口仍是 0x800017，但后续位置已变化
800017: 83 c0 01    addl $0x1, %eax
80001a: 83 c2 02    addl $0x2, %edx
80001d: 83 c6 03    addl $0x3, %esi
```

这些是 [OFF 原始反汇编](results/records/bolt-1b4lbx4d/off.disasm) 与 [ON 原始反汇编](results/records/bolt-1b4lbx4d/on.disasm) 的节选，完整循环由 18 条、53 字节降至 10 条、33 字节，循环条件分支位置从 `0x80004a` 变为 `0x800036`。

| 实验 | 轮数 | 中位比值 | 更快轮数 | 解释 |
| --- | --- | --- | --- | --- |
| 干净构建 OFF/ON | 20 | **1.89055** | ON 20/20 | 对应约 47.11% 的代表性用时减少，表明压力场景中优化具有明显效果 |
| OFF/PAD | 24 | **1.17662** | PAD 23/24 | 地址与长度相同时仍有收益，削弱了地址布局变化的影响 |
| OFF/ON，同一三组实验 | 24 | **1.89191** | ON 24/24 | 完整删除的收益与独立 20 轮实验接近 |
| PAD/ON | 24 | **1.61032** | ON 24/24 | 移除 NOP 并使代码紧凑后仍有额外总收益，但不是纯布局测量 |

第一组配对比值范围约为 1.61328–2.37098，显示共享主机存在波动，结论以全部轮次而非最好一次支撑。数据见 [20 轮摘要](results/records/bolt-1b4lbx4d/summary.json) 和 [24 轮布局摘要](results/records/layout-control-cme6s3m7/summary.json)。

### 8.2 动态指令数辅助分析

在早期探索构建中，`perf stat -r 5` 得到以下全进程计数：

| 指标 | OFF | ON |
| --- | ---: | ---: |
| cycles | 4,495,911,588 | 2,365,725,681 |
| instructions | 18,013,815,469 | 10,008,675,124 |
| branches | 1,002,291,939 | 1,001,466,726 |
| branch-misses | 30,658 | 23,151 |

instructions 约减少 80.05 亿，接近“每轮删除 8 条、执行 10 亿轮”的 80 亿预期，支持实际动态工作量下降。branch-misses 的绝对量很小，不能据此解释主要加速，cycles 下降不能直接归结为单个硬件机制。

这组来自早期探索构建，原始记录与计算见 [早期实验目录](results/records/bolt-9rx71z1g/) 和 [perf-analysis.json](results/records/bolt-9rx71z1g/perf-analysis.json)。干净构建随后独立复现了总加速和同布局结果。

### 8.3 容器复测

冻结镜像正式执行 20 轮，每次 10 亿次循环，CPU 2，得到：

```text
MEDIAN_OFF_OVER_ON = 1.8662487296850996
ON 更快：20 / 20 轮
配对比值范围：1.1434786976446354 ～ 2.0708140229231002
```

这复现了同类明显收益，但并不与原生 1.89055 数值完全一致，4 轮、100 万次循环的短测试仅用于运行链路检查，不参与正式性能汇总。

正式结果见 [容器摘要](results/container-results-run1/summary.json)，环境见 [environment.json](results/records/container-run/environment.json)。Docker 镜像内执行的是原始/OFF/ON 输出一致性检查和 OFF/ON 计时，没有把 PAD 加入容器测量。

## 9. 结论与下一阶段

每次迭代中，八次加法已经把对应物理寄存器的高位清零。删除后，循环从 18 条指令缩短到 10 条，原生和容器的配对中位加速比分别为 1.89055× 与 1.86625×。等长对照仍观察到 1.17662×，说明地址完全相同时替换这些 MOV 也能改变性能。三项比值来自不同对照，不能相加分解。

这个循环刻意提高了候选密度。自然生成的程序可能很少执行这样的指令。为检验这一限制，[阶段二](../application-search/DESIGN.md)继续考察真实解释器中候选的动态执行频率和任务耗时。
