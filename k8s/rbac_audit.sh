#!/bin/bash
# rbac_audit.sh — Per-workload ServiceAccount/RBAC audit for the `mig`
# namespace (ITDR Wave, Sub-wave 1, item 4).
#
# What this specifically checks for — the KUBE_PING-style class of
# finding: a workload silently depending on API access it was never
# granted. Two live checks per pod, not one:
#   1. Does this pod actually have a projected ServiceAccount token
#      mounted at all? (kube-api-access-* volume present/absent — this is
#      the concrete, structural answer, not just reading the manifest's
#      automountServiceAccountToken field back at itself.)
#   2. For whichever ServiceAccount the pod runs as, what does
#      `kubectl auth can-i --list --as=system:serviceaccount:mig:<sa>`
#      actually say live, right now, against the real cluster — not what
#      the manifests claim.
#
# Same method as pam-sim's Wave 2 audit (WAVE2_BUILD_LOG.md ~line 440):
# confirm zero grants beyond baseline self-review, then confirm that
# matches what each workload's own config actually needs (grep'd from the
# live ConfigMaps, not assumed from memory).
set -euo pipefail

NAMESPACE="mig"

echo "=================================================================="
echo " RBAC / ServiceAccount audit — namespace: ${NAMESPACE}"
echo " $(date -u +%Y-%m-%dT%H:%M:%SZ)"
echo "=================================================================="

echo
echo "--- Pods in ${NAMESPACE} and their ServiceAccount ---"
kubectl get pods -n "${NAMESPACE}" -o custom-columns=\
"POD:.metadata.name,SERVICEACCOUNT:.spec.serviceAccountName,AUTOMOUNT:.spec.automountServiceAccountToken"

echo
echo "--- Token mount check (structural, not just reading the manifest back) ---"
for pod in $(kubectl get pods -n "${NAMESPACE}" -o jsonpath='{.items[*].metadata.name}'); do
    token_volumes=$(kubectl get pod "${pod}" -n "${NAMESPACE}" -o jsonpath='{.spec.volumes[*].name}' | tr ' ' '\n' | grep -c '^kube-api-access-' || true)
    if [ "${token_volumes}" -eq 0 ]; then
        echo "  [OK]   ${pod}: no kube-api-access-* volume present — token genuinely not mounted"
    else
        echo "  [WARN] ${pod}: ${token_volumes} kube-api-access-* volume(s) present — this pod CAN reach the K8s API"
    fi
done

echo
echo "--- Live kubectl auth can-i sweep, per ServiceAccount actually in use ---"
service_accounts=$(kubectl get pods -n "${NAMESPACE}" -o jsonpath='{.items[*].spec.serviceAccountName}' | tr ' ' '\n' | sort -u)
for sa in ${service_accounts}; do
    echo
    echo "  ServiceAccount: ${sa}"
    echo "  \$ kubectl auth can-i --list --as=system:serviceaccount:${NAMESPACE}:${sa}"
    kubectl auth can-i --list --as="system:serviceaccount:${NAMESPACE}:${sa}" -n "${NAMESPACE}" | sed 's/^/    /'
done

echo
echo "--- Cross-reference: does any workload's own LIVE config actually need K8s API access? ---"
echo "  (queries the live ConfigMap's data, not the source file — a source"
echo "   file's own comments can name kubernetes_sd_configs while explaining"
echo "   its absence, which a naive grep on the file would misreport as a hit)"
echo "  \$ kubectl get configmap prometheus-config -n ${NAMESPACE} -o jsonpath='{.data.prometheus\\.yml}' | grep -c kubernetes_sd_configs"
sd_count=$(kubectl get configmap prometheus-config -n "${NAMESPACE}" -o jsonpath='{.data.prometheus\.yml}' | grep -c "kubernetes_sd_configs" || true)
echo "  -> ${sd_count} occurrence(s) in the live scrape config — expected 0 (static scrape target only)"

echo
echo "=================================================================="
echo " Audit complete."
echo "=================================================================="
