#!/usr/bin/env bash
# Read-only check. Run from team repo root. Does not apply or delete resources.
set -euo pipefail
path=${1:?Usage: bash tools/check-render.sh k8s/overlays/cpu}
command -v kubectl >/dev/null || { echo 'BLOCKED: kubectl missing'; exit 2; }
render=$(mktemp)
chmod 600 "$render"
trap 'rm -f "$render"' EXIT
kubectl kustomize "$path" > "$render"
if grep -q 'REPLACE_' "$render"; then
  echo 'BLOCKED: unresolved REPLACE_ in rendered manifests. Open the source files.'
  exit 3
fi
if grep -Eq '^kind: Secret[[:space:]]*$' "$render"; then
  echo 'BLOCKED: rendered Secret object; use approved external secret injection instead.'
  exit 4
fi
printf 'Render PASS (not a deployment): %s\n' "$path"
printf 'Current context: '; kubectl config current-context
printf 'Next: verify context, ownership and namespace, then approved server dry-run.\n'
