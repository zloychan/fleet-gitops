# Product namespace baseline

The platform owns the [profiles](profiles.yaml) and templates. The chart takes
`product.name`, `product.owner` (a Kubernetes group), `product.costCenter` and
`product.podSecurity` from a product declaration, plus `environment` and `size`
from its environment entry. Module 05 only renders the charts in CI.

## Preview from the repository root

```bash
helm template demo charts/product-namespace \
  --set product.name=demo,product.owner=team-demo,product.costCenter=cc-12 \
  --set product.podSecurity=restricted,environment=prod,size=medium
```

The seven objects are a Namespace, ResourceQuota, LimitRange, three ingress
NetworkPolicies and a RoleBinding. The Namespace records the product, owner,
cost center and environment. Its Pod Security enforce, audit and warn labels
use the same level, either `restricted` (default) or `baseline`.

| Size | CPU / memory requests | CPU / memory limits | Pods | Container request | Container limit |
| --- | --- | --- | ---: | --- | --- |
| small | 1 / 2Gi | 2 / 4Gi | 20 | 50m / 64Mi | 250m / 256Mi |
| medium | 2 / 4Gi | 4 / 8Gi | 40 | 100m / 128Mi | 500m / 512Mi |
| large | 4 / 8Gi | 8 / 16Gi | 80 | 100m / 128Mi | 1 / 1Gi |

The first three numeric columns are namespace quotas. The last two are
LimitRange defaults for each container. Teams request a larger profile by PR
against the relevant `product.environments[].size` in
`products/<name>/product.yaml` during onboarding or later. Include observed
usage and expected growth. Platform reviewers check capacity before approval.
For changes beyond those tiers, request a reviewed platform change. Direct
edits would break the reviewed budget and Argo CD can revert them.

## Trust boundaries

The owning group has the built-in `view` role only in its own namespace.
Use Git for writes. The [product project](../product-project/) also denies the
baseline resource types to product Applications. Review any aggregation into
`view` and the product repository and group before onboarding.

Ingress is denied by default and allowed from the same namespace and
`ingress-system`. Egress is unchanged. The CNI must implement NetworkPolicy.
Test actual connectivity before relying on isolation. Admission tests only
verify the manifests and policy decisions.

`argocd.argoproj.io/sync-options: Prune=false` on the Namespace tells Argo CD
to retain it during sync pruning. Other objects can still be pruned. It does
not provide a backup or protect against a manual namespace deletion or a
cascading Application deletion. Review data retention and access before
offboarding.

See [Kyverno guardrails](../../addons/kyverno-policies/) for policy tests and
the identity used by the lab.
