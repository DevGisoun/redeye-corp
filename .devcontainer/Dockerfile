FROM node:26.15.1-bookworm-slim AS node

RUN npm install --global --prefix /opt/pnpm pnpm@11.25.0

FROM python:3.14.11-slim-bookworm

RUN apt-get update && apt-get install -y --no-install-recommends \
        ca-certificates curl git libatomic1 libstdc++6 locales sudo tzdata \
    && rm -rf /var/lib/apt/lists/* \
    && sed -i 's/^# *ko_KR.UTF-8 UTF-8/ko_KR.UTF-8 UTF-8/' /etc/locale.gen \
    && locale-gen \
    && useradd --create-home --shell /bin/bash vscode \
    && echo 'vscode ALL=(ALL) NOPASSWD:ALL' > /etc/sudoers.d/vscode \
    && chmod 0440 /etc/sudoers.d/vscode

COPY --from=node /usr/local/bin/node /usr/local/bin/node
COPY --from=node /opt/pnpm /opt/pnpm
COPY --from=ghcr.io/astral-sh/uv:0.14.0 /uv /uvx /usr/local/bin/

ENV LANG=ko_KR.UTF-8 \
    TZ=Asia/Seoul \
    PATH="/opt/pnpm/bin:${PATH}"

WORKDIR /workspace/redeye-corp

# Docker Desktop의 Windows 바인드 마운트는 root 소유로 표시됨
RUN git config --system --add safe.directory /workspace/redeye-corp

# 새 Linux 볼륨에서만 사용할 초기 소유권 준비
RUN install -d -o vscode -g vscode fe-redeye-corp/node_modules be-redeye-corp/.venv

USER vscode
