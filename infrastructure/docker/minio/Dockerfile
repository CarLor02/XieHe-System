FROM golang:1.26-alpine@sha256:4d2cf55d41880773be5cf6ad35fbdd53d3555d44e476a7892594482eac973bbe AS builder

ARG GOPROXY=https://proxy.golang.org,direct
ENV CGO_ENABLED=0 GOBIN=/out GOMAXPROCS=4

# 固定上游版本对应的 Go 模块，避免依赖已停止分发的社区镜像和二进制下载站。
RUN --mount=type=cache,id=xiehe-minio-mod,target=/go/pkg/mod \
    --mount=type=cache,id=xiehe-minio-build,target=/root/.cache/go-build \
    go install -trimpath -tags kqueue -ldflags="-s -w \
      -X github.com/minio/minio/cmd.Version=2025-10-15T17:29:55Z \
      -X github.com/minio/minio/cmd.ReleaseTag=RELEASE.2025-10-15T17-29-55Z \
      -X github.com/minio/minio/cmd.CopyrightYear=2025 \
      -X github.com/minio/minio/cmd.ShortCommitID=9e49d5e7a648 \
      -X github.com/minio/minio/cmd.CommitID=9e49d5e7a648f00e26f2246f4dc28e6b07f8c84a" \
    github.com/minio/minio@v0.0.0-20251015172955-9e49d5e7a648 && \
    cp /go/pkg/mod/github.com/minio/minio@v0.0.0-20251015172955-9e49d5e7a648/LICENSE /out/minio.LICENSE

RUN --mount=type=cache,id=xiehe-minio-mod,target=/go/pkg/mod \
    --mount=type=cache,id=xiehe-minio-build,target=/root/.cache/go-build \
    go install -trimpath -tags kqueue -ldflags="-s -w \
      -X github.com/minio/mc/cmd.Version=2025-08-13T08:35:41Z \
      -X github.com/minio/mc/cmd.ReleaseTag=RELEASE.2025-08-13T08-35-41Z \
      -X github.com/minio/mc/cmd.CopyrightYear=2025 \
      -X github.com/minio/mc/cmd.ShortCommitID=7394ce0dd2a8 \
      -X github.com/minio/mc/cmd.CommitID=7394ce0dd2a80935aded936b09fa12cbb3cb8096" \
    github.com/minio/mc@v0.0.0-20250813083541-7394ce0dd2a8 && \
    cp /go/pkg/mod/github.com/minio/mc@v0.0.0-20250813083541-7394ce0dd2a8/LICENSE /out/mc.LICENSE

FROM alpine:3.23@sha256:469c9ea410b9215eaee7976ba6c0639039b444be8e5d638f7abbada189971eb2
COPY --from=builder /out/minio /out/mc /usr/bin/
COPY --from=builder /out/*.LICENSE /usr/share/licenses/
ENTRYPOINT ["minio"]
