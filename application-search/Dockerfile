# Build context: minimal rootfs prepared by build_image.py --rootfs DIR
FROM scratch
COPY . /
ENV PATH=/usr/bin:/bin LC_ALL=C ZEXT_IMAGE=1 ZEXT_OUT=/results
WORKDIR /opt/zext
ENTRYPOINT ["/usr/bin/python3", "-I", "-S", "-B", "/opt/zext/application-search/zstd_case.py"]
