# 阶段二｜应用负载筛选与验证

[项目总览](../README.md) · [实验报告](DESIGN.md) · [逐步复现](REPRODUCE.md) · [结果索引](results/README.md)

**快速复测**　[导入阶段二镜像并运行](REPRODUCE.md)。[离线归档](bolt-zext-zstd-image.tar.gz)只包含 Zstd 复测需要的 BOLT、压缩宿主、ISO 输入、运行脚本、依赖与许可，OFF 和 ON 在运行时生成，动态计数和 Duktape 的原生操作见同一份指南。

本阶段通过两个应用组件观察同一项优化，各自使用独立的 ELF 和输入，均调用上级目录的 BOLT。

| 案例 | 问题 | 复测入口 |
|---|---|---|
| Duktape 解释器 | 自然生成的冗余指令是否位于热路径？换任务后耗时是否一致？ | [run.py](run.py)，使用冻结的训练 profile |
| Zstd 压缩 | 代码缩短多少？执行指令减少是否稳定？计时变化能否与噪声区分？ | [zstd_case.py](zstd_case.py)，不加载 profile |

[压缩宿主](workload/codecs/codec.c)通过系统库的标准 API 处理输入。`workload/codecs/` 中的 original 静态链接四种压缩库，iso_3166-2.json 是验证输入。[压缩结果](results/codecs/)保留初筛、两种改写范围、单函数计数和尺寸记录，压缩库许可见 [licenses](licenses/)。

## Duktape 输入与证据

| 文件 | 用途 |
|---|---|
| [run.py](run.py) | 校验输入哈希、生成 OFF/ON、检查删除数、与 Python 参考结果比较，完成亲和性设置、预热及配对计时；PAD 额外校验冻结布局和替换字节|
| [workload/js_host.c](workload/js_host.c)、`workload/original` | 宿主源码及链接 Duktape 2.7.0 的 ELF；宿主从标准输入读取 JS，调用返回的函数并输出结果 |
| `workload/train.fdata` | BOLT 插桩版本执行三次 ISO 639-3 语言统计生成；两项测试使用其他输入，复测无须重新训练 |
| [checksum.js](workload/checksum.js) | uuid 14.0.0 的 SHA-1 代码，适配变量声明、幂运算、模块导出和类型数组构造，内嵌 GPL-3 文本字节；Python 另外核对原文与摘要 |
| [iso.js](workload/iso.js) | Underscore.js 1.13.4 和 ISO 3166-2 数据，按行政区划类型计数并排序，Python Counter 独立校验 |
| [timings.json](results/records/timings.json) | 四组正式测量，各保留 20 对秒数、顺序、输入输出哈希和统计量；PAD 组已将早期脚本的 on 键统一改为 pad |
| [screen.json](results/records/screen.json)、[校验计数](results/records/checksum-trace.json)、[分组计数](results/records/iso-trace.json) | 11 个候选构建的删除数及两项任务的短程 Callgrind 指令计数摘要 |
| [OFF](results/records/off.disasm)、[ON](results/records/on.disasm)、[改写日志](results/records/on.log)、[perf](results/records/perf/) | 热点函数反汇编、BOLT 统计与 CPU 0 上额外三对用户态硬件计数 |
| [licenses](licenses/)、[Duktape 许可](results/LICENSE-Duktape.txt) | JS 库、数据、测试文本及解释器的来源和许可 |

