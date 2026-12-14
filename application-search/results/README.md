# 阶段二结果索引

[复现指南](../REPRODUCE.md) · [分析报告](../DESIGN.md)

[初筛记录](records/screen.json)按构建统计静态删除数。[早期 JSON 实验](bolt-ssu5_6zu/summary.json)使用另一份 ELF，20 轮中位比值 0.99890，8 轮 ON 更快。

[四组正式记录](records/timings.json)各包含 20 对计时、执行顺序、输入和输出哈希。

| 键名 | 对照 | 中位数 | 分母更快 |
|---|---|---:|---:|
| checksum-cpu2 | OFF/ON | 1.01067 | 13/20 |
| checksum-cpu0 | OFF/ON | 1.03067 | 18/20 |
| pad-cpu0 | OFF/PAD | 1.00200 | 12/20 |
| iso-cpu2 | OFF/ON | 0.98713 | 3/20 |

[改写日志](records/on.log)、[OFF](records/off.disasm)和[ON](records/on.disasm)用于核对删除位置；[校验短测](records/checksum-trace.json)和[分组短测](records/iso-trace.json)记录动态次数。[硬件计数](records/perf/)来自 CPU 0 上独立运行的三对 perf 测量，新运行的摘要保存在当前目录下各自的子目录中。

## Zstd 与代码空间

[尺寸记录](codecs/sizes.json)给出函数地址、符号长度、.text 节大小和 ELF 字节数。[初筛](codecs/screen.json)中的 mode 0、1、2、3 分别代表 Zstd、XZ、Brotli、zlib。[单函数定位](codecs/individual.json)记录单次计数，另有以下四组正式实验。

| 处理范围 | 删除日志 | CPU 2 逐轮数据 | CPU 0 逐轮数据 |
|---|---|---|---|
| 多库 ELF | [72 处](codecs/all/on.log) | [24 轮](codecs/all/2.json) | [24 轮](codecs/all/0.json) |
| 两个 Zstd 热点 | [7 处](codecs/focus/on.log) | [24 轮](codecs/focus/2.json) | [24 轮](codecs/focus/0.json) |

同目录的 *-summary.json 是这些轮次的统计摘要。on 和 aa 分别是 OFF/ON 与 OFF/重复 OFF。四组共 96 轮，用户态指令数均下降，时间区间均跨过 1。[指标说明](../DESIGN.md) · [复测步骤](../REPRODUCE.md)
