# OpenShift (OCP) & Kubernetes Agent Dağıtım Rehberi

Bu dizin, Red Hat OpenShift `restricted-v2` Security Context Constraint (SCC) ilkeleriyle tam uyumlu DaemonSet + OpenTelemetry Collector manifestlerini ve Helm chart iskeletini içerir.

## Hızlı Kurulum (OpenShift `oc` veya `kubectl`)

```bash
oc new-project nexus-observability
oc create secret generic nexus-rca-auth \
  --from-literal=endpoint='http://<NEXUS_RCA_HOST>:8080' \
  --from-literal=api-key='<API_KEY>' \
  -n nexus-observability

oc apply -f ocp-daemonset.yaml -n nexus-observability
```

## Güvenlik İlkeleri (`restricted-v2` SCC)
- `runAsNonRoot: true` (sabit root UID atanmaz, OpenShift namespace UID aralığı kullanılır)
- `allowPrivilegeEscalation: false`
- `readOnlyRootFilesystem: true`
- `capabilities.drop: ["ALL"]`
- `seccompProfile.type: RuntimeDefault`
