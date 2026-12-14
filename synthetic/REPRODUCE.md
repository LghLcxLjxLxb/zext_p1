# 阶段一复现指南

以下命令从 `zext-project/` 根目录执行，原生和 Docker 是两种可独立使用的运行方式。先用短测确认输出，再看正式计时。

## 1. 确认环境

```bash
uname -m
python3 --version
taskset -pc $$
ldd bin/llvm-bolt
CPU_ID=2
```

本次实验需要使用 x86-64 Linux 和 Python 3.9 以上版本，若动态库显示 `not found`，可改用第 4 步的镜像。将 CPU_ID 设为许可列表中的一个逻辑 CPU，各组顺序运行，避免并发争用。

## 2. 原生校验与正式计时

```bash
CPU="$CPU_ID" ROUNDS=4 REPETITIONS=1000000 python3 synthetic/run.py
```

该脚本会生成 OFF、ON各自的目标进程版本，并通过反汇编检查 ON 日志中的 `removed 8 proven`，随后核对原始程序与两个版本的输出，成功时打印 `SUMMARY_FILE` 和 `MEDIAN_OFF_OVER_ON`，短测只检查流程。正式测量使用下列命令，保留 RUN_DIR 供下一步使用。

```bash
RUN_DIR=$(mktemp -d "$PWD/synthetic/results/run-XXXXXXXX")
CPU="$CPU_ID" ROUNDS=20 REPETITIONS=1000000000 OUT_DIR="$RUN_DIR" python3 synthetic/run.py
cat "$RUN_DIR/summary.json"
```

`ROUNDS` 表示配对轮数，取不小于 4 的偶数；
`REPETITIONS` 是每次进程内的循环次数，范围为 1 至 10 亿；
`OUT_DIR` 指定本次输出目录，省略时原生脚本自动新建目录；
`wins` 统计 ON 更快的轮数，中位数大于 1 表示 ON 的典型用时较短。

## 3. 三组同布局对照

需要 PATH 中可用的 `llvm-objdump`，也可用 `LLVM_OBJDUMP` 指定完整路径，用第 2 步的正式产物运行。

```bash
python3 synthetic/layout_control.py --off "$RUN_DIR/off" --on "$RUN_DIR/on" --cpu "$CPU_ID" --rounds 24 --repetitions 1000000000
```

脚本会将本实验优化确定好应当被移除的指令替换成等长的 NOP 版本，检查八条指令的位置与长度，按六种顺序轮换执行。轮数须为 6 的正倍数。新目录中的 `summary.json` 预期应显示 `off_equals_pad=true` 和 `on_equals_off=false`。`median_ratios` 分别记录 OFF/PAD、OFF/ON、PAD/ON。

## 4. 可选的 Docker OFF/ON 复测

```bash
docker load -i synthetic/bolt-zext-candidate-image.tar.gz
docker image inspect bolt-zext-candidate:93c2450 --format '{{.Id}}'
DOCKER_DIR=$(mktemp -d "$PWD/synthetic/results/docker-XXXXXXXX")
docker run --rm --user "$(id -u):$(id -g)" --cpuset-cpus="$CPU_ID" -e CPU="$CPU_ID" -e ROUNDS=4 -e REPETITIONS=1000000 --mount "type=bind,src=$DOCKER_DIR,dst=/results" bolt-zext-candidate:93c2450
cat "$DOCKER_DIR/summary.json"
```

镜像 ID 见根目录 MANIFEST.json。正式复测重新创建 DOCKER_DIR，使用 20 轮和 10 亿次循环。`--user` 保持结果文件归当前用户，`--cpuset-cpus` 限定 CPU，`--mount` 保存结果，`--rm` 清理退出的容器。冻结镜像包含原版容器入口，原生入口另支持按项目相对路径运行。如需重建，在项目根目录执行 `docker build -f synthetic/Dockerfile -t bolt-zext-local .`，软件仓库更新可能改变镜像身份。
