# 实验结果索引

本目录将随包记录按论证顺序组织，原始数据保留在相应链接中。各组逐轮记录才是计时依据；构建验证 JSON 用于核对工具身份、统计和命令，不应当作额外独立实验。

## 1. 正式结果

| 记录 | 设置 | 结果 | 数据入口 |
| --- | --- | --- | --- |
| 候选 lit | 汇编正反例；原始/OFF/ON 执行与 FileCheck | PASS | [针对性测试日志](records/test-zext-clean-candidate.log) |
| BOLT 首次测试集 | 820 项发现 | `setup-race` 因默认 profile 路径权限冲突失败 | [原始失败日志](records/test-bolt-zext-clean.log) |
| 排除环境冲突后的测试集 | 819 项选中 | 537 PASS、281 UNSUPPORTED、1 XFAIL，无意外失败 | [测试日志](records/test-bolt-zext-clean-excluding-setup-race.log) |
| 隔离 setup-race | 用户目录独立可写 profile 路径 | 执行成功、profile 非空 | [产物目录](records/setup-race-isolated/) |
| 干净构建合成 OFF/ON | CPU 2；20 轮；每次 10 亿循环；两种顺序各 10 次 | 中位 1.8905503，ON 更快 20/20 | [计时](records/bolt-1b4lbx4d/summary.json)、[身份与统计核对](records/bolt-1b4lbx4d/clean-build-validation.json)、[命令](records/bolt-1b4lbx4d/manifest.json) |
| 同布局三组对照 | CPU 2；24 轮；每次 10 亿循环；六种顺序各 4 次 | OFF/PAD 1.1766226；OFF/ON 1.8919055；PAD/ON 1.6103207 | [逐轮数据及 NOP 地址](records/layout-control-cme6s3m7/summary.json)、[核对摘要](records/layout-control-cme6s3m7/clean-build-validation.json) |
| Docker 短测试 | CPU 2；4 轮；每次 100 万循环 | 运行与输出校验通过，中位 1.4939274；仅作链路检查 | [摘要](results-container-smoke/summary.json) |
| Docker 正式复测 | CPU 2；20 轮；每次 10 亿循环 | 中位 1.8662487，ON 更快 20/20 | [逐轮计时](container-results-run1/summary.json)、[环境](records/container-run/environment.json) |

这些比值都以分子版本用时除以分母版本用时，OFF/ON 大于 1 表示 ON 更快。

## 2. 先确认转换，再阅读耗时

- [OFF 反汇编](records/bolt-1b4lbx4d/off.disasm) 与 [ON 反汇编](records/bolt-1b4lbx4d/on.disasm)：核对八条自拷贝确实消失，循环从 18 条/53 字节变为 10 条/33 字节。
- [ON BOLT 日志](records/bolt-1b4lbx4d/on.log)：包含实际删除统计。
- [PAD 反汇编](records/layout-control-cme6s3m7/pad.disasm)：与对应 OFF 保持每条指令地址与长度；只是目标位置换成 NOP。
- [check-1000000000.txt](records/layout-control-cme6s3m7/check-1000000000.txt)：大工作量下共同输出为 `18820130816`；其他 `check-*.txt` 保存小工作量输出。

OFF/PAD 的 23/24 轮收益支持“目标 MOV 在同地址条件下有可观测成本”；不代表能精确将总收益拆成寄存器相关成本、取指成本和布局成本。PAD/ON 同时改变动态指令数与位置，也不具有纯布局因果解释。

## 3. 早期辅助证据：与正式干净构建分开

[bolt-9rx71z1g](records/bolt-9rx71z1g/) 保留早期探索构建的计时、命令、反汇编及检查输出。20 轮中位 OFF/ON 为 1.8935348，20/20 轮 ON 更快。该构建并非本次正式隔离的干净工具，因此主结论采用后来独立构建的 1.89055 和 1.89191。

该阶段 PMU 分析保存在 [perf-analysis.json](records/bolt-9rx71z1g/perf-analysis.json)：

| 指标 | OFF | ON |
| --- | ---: | ---: |
| cycles | 4,495,911,588 | 2,365,725,681 |
| instructions | 18,013,815,469 | 10,008,675,124 |
| branches | 1,002,291,939 | 1,001,466,726 |
| branch-misses | 30,658 | 23,151 |

全进程 instructions 减少约 80.05 亿，与循环中少执行 80 亿条的预期接近，提供动态工作量方面的辅助证据。

## 4. 资料身份和读取范围



新运行结果建议保存到本目录下唯一的 `run-*` 子目录，与上述冻结记录区分；不要改写历史 `summary.json` 来更新统计。

[原始身份记录](records/synthetic-manifest.json)与[交付清单](../../MANIFEST.json)可用于核对输入。复测请按[操作指南](../REPRODUCE.md)运行。
