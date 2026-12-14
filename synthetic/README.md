# 阶段一｜合成负载

合成负载专门验证 BOLT 的删除条件和可控性能收益。它把八组 `32 位加法 + 自拷贝` 放在循环中，便于观察反汇编、输出一致性和同地址 PAD 对照。

- [阶段报告](DESIGN.md)
- [逐步复现](REPRODUCE.md)
- [结果索引](results/README.md)
- [源代码与输入](workload/)
- [回归测试](../tests/redundant-zext.s)

原生复测入口是 [run.py](run.py)，Docker 复测由 [Dockerfile](Dockerfile) 和随附镜像完成，阶段一使用自己的 `workload/`、`results/` 和历史记录，优化实现位于上级 [optimization.patch](../optimization.patch)，两阶段共用上级 [bin/llvm-bolt](../bin/llvm-bolt)。

结果重点如下：

| 对照 | 配对比值中位数 | 用途 |
|---|---:|---|
| OFF/ON | 1.89055× | 高密度候选的机制收益 |
| OFF/PAD | 1.17662× | 相同地址和指令长度下的控制 |
| PAD/ON | 1.61032× | 完整删除和保留 NOP 的总差异 |
| Docker OFF/ON | 1.86625× | 冻结用户态后的复测 |

## 文件与实验流程

[driver.c](workload/driver.c) 读取循环次数并检查计算结果；
[kernel.S](workload/kernel.S) 提供八组独立累加操作，复测直接使用两者编译链接得到的 workload/input 和以 1000 次循环插桩训练的 workload/train.fdata，两种版本使用相同的输入和训练数据；
[run.py](run.py) 负责生成版本、校验结果、预热和计时；
[layout_control.py](layout_control.py) 从 OFF 生成 PAD，并核对指令地址和长度。results/records/ 保留原始测量和构建日志，results/container-results-run1/ 保存容器正式记录。新复测结果单独写入 results/ 下的新目录。
