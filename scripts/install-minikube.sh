#!/usr/bin/env bash
set -euo pipefail

TMP_DIR=$(mktemp -d)
trap 'rm -rf "$TMP_DIR"' EXIT

cd "$TMP_DIR"

curl -fL --retry 3 \
  https://github.com/kubernetes/minikube/releases/latest/download/minikube-linux-amd64 \
  -o minikube-linux-amd64

curl -fL --retry 3 \
  https://github.com/kubernetes/minikube/releases/latest/download/minikube-linux-amd64.sha256 \
  -o minikube-linux-amd64.sha256

echo "$(cat minikube-linux-amd64.sha256)  minikube-linux-amd64" | sha256sum --check

install -m 0755 \
  minikube-linux-amd64 \
  /usr/local/bin/minikube

minikube version

echo "[PASS] Minikube installed"
