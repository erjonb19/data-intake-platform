#!/usr/bin/env bash
# Collect cluster state and pod logs into ./artifacts (used by CI on failure).
# shellcheck source=scripts/lib.sh
source "$(dirname "$0")/lib.sh"
require kubectl

out="$REPO_ROOT/artifacts"
mkdir -p "$out/logs"
export KUBECONFIG="$REPO_ROOT/.kube/kind-$CLUSTER_NAME.yaml"

kubectl get all,pvc,jobs -A -o wide > "$out/resources.txt" 2>&1 || true
kubectl get events -A --sort-by=.lastTimestamp > "$out/events.txt" 2>&1 || true
kubectl describe pods -A > "$out/pods-describe.txt" 2>&1 || true

kubectl get pods -A --no-headers -o custom-columns=NS:.metadata.namespace,NAME:.metadata.name 2>/dev/null |
  while read -r ns pod; do
    # One container at a time, init containers included, with the previous run of each:
    # `--all-containers` fails whole while any container waits (a crash-looping init
    # container, then PodInitializing), which hid minio-sse's error (24.38).
    containers="$(kubectl get pod -n "$ns" "$pod" \
      -o jsonpath='{range .spec.initContainers[*]}{.name}{" "}{end}{range .spec.containers[*]}{.name}{" "}{end}' 2>/dev/null || true)"
    for c in $containers; do
      for prev in false true; do
        logs="$(kubectl logs -n "$ns" "$pod" -c "$c" --previous="$prev" 2>/dev/null || true)"
        [[ -n "$logs" ]] || continue
        { echo "=== $c$([[ $prev == true ]] && echo ' (previous run)')"; echo "$logs"; }
      done
    done > "$out/logs/$ns.$pod.log"
  done

# The warehouse's ops schema (intake files, quarantine, DQ results): synthetic data only.
kubectl -n dip-data exec postgres-0 -- pg_dump -U postgres -d warehouse -n ops --no-owner \
  > "$out/ops.sql" 2>&1 || true

log "diagnostics written to $out"
