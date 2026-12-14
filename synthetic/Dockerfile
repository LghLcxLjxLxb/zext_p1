FROM ubuntu@sha256:168a88cc61bdd95c8f871e3903d4e0a525e340c2b28a70dadd6d1503ecc7c391
ARG DEBIAN_FRONTEND=noninteractive
RUN apt-get update && apt-get install -y --no-install-recommends \
    ca-certificates liblzma5 libstdc++6 libzstd1 python3 util-linux zlib1g \
    && rm -rf /var/lib/apt/lists/*
WORKDIR /opt/zext
COPY bin/llvm-bolt /opt/zext/bin/llvm-bolt
COPY synthetic/workload/input /opt/zext/workload/input
COPY synthetic/workload/train.fdata /opt/zext/workload/train.fdata
COPY synthetic/run.py /opt/zext/run.py
COPY optimization.patch /opt/zext/optimization.patch
COPY tests/redundant-zext.s /opt/zext/tests/redundant-zext.s
RUN chmod 0755 /opt/zext/bin/llvm-bolt /opt/zext/run.py \
    && chmod 0755 /opt/zext/workload/input \
    && chmod 0644 /opt/zext/workload/train.fdata \
    && mkdir -p /results && sha256sum /opt/zext/bin/llvm-bolt /opt/zext/workload/input /opt/zext/workload/train.fdata > /opt/zext/INPUTS.sha256
ENV CPU=2 ROUNDS=20 REPETITIONS=1000000000 OUT_DIR=/results
ENTRYPOINT ["python3", "/opt/zext/run.py"]
