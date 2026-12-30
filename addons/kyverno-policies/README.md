# Product guardrails

The [ApplicationSet](../../applicationsets/kyverno-policies-appset.yaml) reads
`clusters/*.yaml` and selects the matching Kustomize overlay. The hub manages
`dev-kyverno-policies` and `prod-kyverno-policies`. Each owns three named
`kyverno.io/v1` ClusterPolicies on its workload cluster. The existing Kyverno
controllers execute them. No product or namespace is deployed in this step.

| Policy | DEV | PROD |
| --- | --- | --- |
| protect-platform-baseline | Enforce | Enforce |
| require-requests-limits | Audit | Enforce |
| disallow-latest-tag | Audit | Enforce |

Audit reports violations while admitting the resource. Enforce rejects a
violating admission request. Both workload rules select product namespaces
(`fleet.gitops/type=product`). Containers and init containers must declare CPU
and memory requests and a memory limit. Images require a tag other than
`latest` or an immutable digest. A registry port alone does not count as a tag.
LimitRange may default values before admission. CI also tests the original
manifests against PROD rules, including for DEV changes.

## Who controls the baseline

Kyverno checks the enclosing Namespace for writes to ResourceQuota, LimitRange,
NetworkPolicy, Role and RoleBinding. This also prevents an extra additive
NetworkPolicy from opening ingress. The namespace rule checks the previous
and incoming labels, including removal of the product marker. Status updates
to managed resources remain possible. The baseline rule uses admission
identity, so background evaluation is disabled only for this policy.

Both lab registrations currently use `kubernetes-admin` with membership in
`kubeadm:cluster-admins`. The policy checks both. Anyone holding the same
admin credentials has the same access. Keep them away from product teams.
For independent attribution, migrate to a dedicated platform identity through
a separate reviewed registration change. The [baseline chart](../../charts/product-namespace/)
uses scoped read access and a product AppProject restricts Git writes. Grant
the platform project only the specific namespace and baseline permissions
needed at future product onboarding.

## Verification

Run from the repository root with the CI tools, including Kyverno CLI 1.12.5.
The installed v1 CRD supports `spec.validationFailureAction`.
The [Kyverno 1.12 test matrix](https://release-1-12-0.kyverno.io/docs/installation/#compatibility-matrix)
covers Kubernetes 1.26–1.29. The lab runs 1.37. Offline policy tests do not
establish live compatibility. Review a supported Kyverno release and its
CRDs separately before relying on this for production enforcement.

```bash
kustomize build addons/kyverno-policies/overlays/dev
kustomize build addons/kyverno-policies/overlays/prod
python3 -m unittest discover -s tests -p test_guardrails.py -v
REQUIRE_ALL=1 ./scripts/validate.sh
```

Tests render Helm and run offline admissions with synthetic users. They check
the exact matching policy and result, including failures and audit warnings.
For a new policy or profile, include a negative case before review.

After merge, use the Fleet kubeconfigs and check both Applications for
`Synced` and `Healthy`. Confirm the actions in the table and Ready conditions
on both clusters. Investigate any generation or admission errors before
onboarding a product.

```bash
kubectl --context kind-platform -n argocd get applications.argoproj.io -l platform-addon=kyverno-policies
for env in dev prod; do
  kubectl --context "kind-$env" get clusterpolicies.kyverno.io \
    -o custom-columns='NAME:.metadata.name,ACTION:.spec.validationFailureAction,READY:.status.ready'
done
```
