# 阶段二复现指南

## 一、快速复测--Docker 镜像

在 x86-64 Linux 上，进入解压后的 `zext-project/`，镜像已包含运行依赖，复测不需要联网、编译 LLVM、挂载源码或开启特权模式。

### 1.1 导入并运行

```bash
docker load -i application-search/bolt-zext-zstd-image.tar.gz
docker run --rm --network none bolt-zext-zstd:93c2450
```

默认运行 `focus`。脚本从冻结的压缩宿主 ELF 生成 OFF 和 ON，分别压缩 ISO 3166-2 数据十次，比较输出并用 zstd 解压核对原文。脚本自动选择容器允许的第一个逻辑 CPU，出现 `PASS` 表示删除数、压缩字节和解压结果均通过检查，代码尺寸由本轮产物现场测量。

### 1.2 保存结果并核对指标

需要查看二进制、日志和 JSON 时，用下列命令重新运行，输出目录所在的文件系统需要允许执行新生成的 ELF。

```bash
RUN_DIR=$(mktemp -d "$PWD/application-search/results/docker-XXXXXXXX")
docker run --rm --network none --user "$(id -u):$(id -g)" --mount "type=bind,src=$RUN_DIR,dst=/results" bolt-zext-zstd:93c2450 --scope focus
docker run --rm --network none --user "$(id -u):$(id -g)" --mount "type=bind,src=$RUN_DIR,dst=/results" bolt-zext-zstd:93c2450 --scope all
cat "$RUN_DIR"/zstd-*/summary.json
```

每次生成一个独立子目录，用 `scope` 区分实验，用 `saved_bytes` 查看 OFF 减 ON 的字节差。

| 模式 | 删除处数 | 两个 Zstd 热点函数合计 | .text |
|---|---:|---:|---:|
| focus，仅两个热点 | 7 | 5,434 → 5,420 | 5,445 → 5,433 |
| all，整个多库 ELF | 72 | 5,434 → 5,420 | 809,677 → 809,421 |

函数和代码节是主要核对项，文件路径、元数据和对齐会影响整个 ELF 的长度。原生历史记录中 focus 的文件缩短 16 字节，解出镜像文件试跑时文件长度持平，两次的函数与代码节差值相同。

### 1.3 镜像范围与可选重建

镜像只运行 Zstd 案例，默认执行不采集 PMU 计数。若需复核约 1.11% 的动态指令削减，使用下文 2.2 节的主机命令。Duktape 按第一节原生运行。冻结镜像的配置摘要和归档 SHA-256 见根目录 MANIFEST.json。

若需重建，使用 Ubuntu 24.04 amd64、系统 Python 3.12、GNU binutils、zstd、ldd 和随包 BOLT 所需动态库。在项目根目录准备独立构建上下文，避免把其他负载和历史结果打入镜像。

```bash
BUILD_DIR=$(mktemp -d)
python3 application-search/build_image.py --rootfs "$BUILD_DIR/rootfs"
docker build -f application-search/Dockerfile -t bolt-zext-zstd:local "$BUILD_DIR/rootfs"
docker run --rm --network none bolt-zext-zstd:local
```

直接执行 `python3 application-search/build_image.py` 会重新生成同名离线归档。若只需复测，直接导入随包镜像即可。

---

以下原生复测命令从交付包根目录执行，需要 x86-64 Linux、Python 3.9+、随包 ELF 所依赖的动态库和可用的逻辑 CPU，用 `taskset -pc $$` 查看可用编号。

## 二、Duktape

### 2.1 Duktape 短测

```bash
taskset -pc $$
ldd bin/llvm-bolt
ldd application-search/workload/original
python3 application-search/run.py --case checksum --cpu 2 --rounds 2 --repeat 1
python3 application-search/run.py --case iso --cpu 2 --rounds 2 --repeat 1
python3 application-search/run.py --case pad --cpu 2 --rounds 2 --repeat 1
```

每条命令都应输出一个新结果目录、`off/on` 或 `off/pad` 比值和实际胜出轮数。胜出次数可为 0、1 或 2。脚本首先重新生成两个 BOLT 版本，然后检查完整标准输出与 Python 参考结果一致。输入和工具哈希不符时会停止。

### 2.2 正式文件校验

```bash
python3 application-search/run.py --case checksum --cpu 2 --rounds 20
```

默认每个进程计算 12 次摘要。将 `--cpu` 改为其他可用逻辑 CPU，可重复换核测量。正式历史结果为 CPU 2 的 1.01067× 和 CPU 0 的 1.03067×，结果已经写入 `application-search/results/` 的独立目录。

### 2.3 同地址 PAD 和 ISO 统计

```bash
python3 application-search/run.py --case pad --cpu 0 --rounds 20
python3 application-search/run.py --case iso --cpu 2 --rounds 20
```

`pad` 只将 OFF 中三个两字节 MOV 替换为等长 NOP，并检查代码段哈希。它用于控制地址位置，不能当成第三种 BOLT 优化，只是作为对照实验。`iso` 使用 ISO 3166-2 行政区划记录，默认每个进程执行 80 次统计。历史中位数为 1.00200× 和 0.98713×。

### 2.4 解读结果

检查新目录的 on.log 中是否出现 removed 3 proven，再读 summary.json 的 median、wins 和 pairs。--rounds 指定正偶数配对轮数，--repeat 指定每个进程的任务次数，--out 可另选输出父目录。原始程序和计时程序均需与 Python 参考输出一致，校验失败会中止。

`off/on` 或 `off/pad` 大于 1 表示分母版本更快，复测应保留新结果目录，不要覆盖 `results/records/` 中的历史记录。

## 三、Zstd

### 3.1 Zstd：独立复测空间与正确性

可直接从项目根目录执行，无须先跑 Duktape；需要 Python 3.9+、GNU binutils 和 zstd；根据可用 CPU 修改编号。

```bash
taskset -pc $$
python3 application-search/zstd_case.py --scope focus --cpu 2
python3 application-search/zstd_case.py --scope all --cpu 2
```

默认不需要 perf。focus 只改写两个函数，all 处理整个多库 ELF。脚本校验工具和输入哈希，生成 OFF/ON，要求分别命中 7 或 72 处，并比较压缩输出和解压结果。控制台给出新目录和字节数。打开该目录下的 summary.json，查看 symbols、text 和 elf。相同代码在不同目录运行时，BOLT 写入的路径等元数据可能影响整个 ELF 大小，需以本次配对差值为准。

### 3.2 Zstd：增加重复计时和硬件计数

需要 perf stat 能读取 instructions:u 和 cycles:u。先用 6 轮检查流程；正式 24 轮含六种先后顺序，每种四次。

```bash
python3 application-search/zstd_case.py --scope focus --cpu 2 --rounds 6
for cpu in 2 0; do
  for scope in all focus; do
    python3 application-search/zstd_case.py --scope "$scope" --cpu "$cpu" --rounds 24
  done
done
```

每次运行生成独立的 results/zstd-* 目录。summary.json 的 rows 保存每轮原值，ratios 中的 on 表示 OFF/ON，aa 表示 OFF/重复 OFF。数组依次为中位比值、大于 1 的轮数、排序后第 7 和第 18 项，短测仅提供前两项。计数权限不足时仅运行第 5 步。

原始构建使用以下命令，复测默认使用冻结 ELF。不同系统的库版本可能产生不同的候选数量。

```bash
gcc -O2 -no-pie -Wl,--emit-relocs application-search/workload/codecs/codec.c -Wl,-Bstatic -lzstd -llzma -lbrotlienc -lbrotlicommon -lz -Wl,-Bdynamic -lm -o codec-local
```
