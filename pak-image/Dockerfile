# The .pak in an image, for sites that distribute files through a container registry (docs/INSTALL-ENTERPRISE.md).
# FROM scratch: no operating system, no shell, nothing to scan or patch. The image cannot run; take the files out with
#   docker create --name pak <image> && docker cp pak:/pak/. ./ && docker rm pak && sha256sum -c SHA256SUMS
# Next to the pack, repack.py (tools/repack.py): the script that points the pack at an internal registry, so that
# an install from that registry needs nothing from GitHub. It is a text file here; python3 on the host runs it.
# Built and pushed by .github/workflows/release.yml, which copies the pack and repack.py and writes SHA256SUMS next
# to this file.
FROM scratch
ARG VERSION
ARG RELEASE
ARG ADAPTER_DIGEST
LABEL org.opencontainers.image.title="NSX Federation management pack (.pak)" \
      org.opencontainers.image.version="${RELEASE}" \
      org.opencontainers.image.source="https://github.com/sorinplaton/vcf-ops-nsx-federation-mp" \
      org.opencontainers.image.licenses="MIT" \
      org.opencontainers.image.description="NSXFederation_${VERSION}.pak for VCF Operations. The adapter runs from ghcr.io/sorinplaton/nsxfederation@${ADAPTER_DIGEST}, which the pack names." \
      io.github.sorinplaton.fedmp.pack-version="${VERSION}" \
      io.github.sorinplaton.fedmp.adapter-digest="${ADAPTER_DIGEST}"
COPY NSXFederation_${VERSION}.pak repack.py SHA256SUMS /pak/
CMD ["/pak/none"]
