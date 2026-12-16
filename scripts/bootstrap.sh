#!/usr/bin/env bash
set -euo pipefail

export DEBIAN_FRONTEND=noninteractive

apt-get update

apt-get install -y \
  ca-certificates \
  curl \
  git \
  gnupg \
  unzip \
  jq \
  tmux \
  nano \
  openssh-server \
  python3 \
  python3-venv \
  make

systemctl enable --now ssh

echo "[PASS] Base packages installed"
