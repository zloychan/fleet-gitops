# Product self-service

Open an **Onboard a product** issue. In one PR, add the declaration, the team's
Kustomize config and explicit entries in [CODEOWNERS](../.github/CODEOWNERS).
Link the issue. The platform team reviews the namespace, access and capacity.
No product is deployed by this example.

## Contract

Save a file like this as `products/demo/product.yaml`. Replace the example
issue number with your onboarding issue.

```yaml
apiVersion: platform.platformengr.io/v1alpha1
kind: Product
product:
  name: demo
  description: Example service
  owner: team-demo
  costCenter: cc-1234
  request: https://github.com/zloychan/fleet-gitops/issues/123
  repository: https://github.com/zloychan/fleet-gitops.git
  path: product-deployments/demo
  podSecurity: restricted
  environments:
    - environment: dev
      size: small
    - environment: prod
      size: medium
```

The [schema](schema.json) requires a unique name matching the folder, an owner
group, cost center, this repository, the product's own path and at least one
environment with a size. Description and request are optional. Pod Security
defaults to `restricted`. Review any request for `baseline`. System names and
the `fleet-` and `kube-` prefixes are reserved.

Each environment needs a `product-deployments/demo/<environment>/kustomization.yaml`
setting `namespace: demo`. Use local YAML resources and optionally `../base`
with inline patches, images, replicas or labels. CI rejects remote or sibling
inputs and symlinks. The workload project allows Deployments and Services.
Pin images, set CPU and memory requests and a memory limit. CI checks both
environments against production policies.

Add explicit rules for `/products/demo/` and `/product-deployments/demo/`.
This personal repository uses `@zloychan` for both. The Kubernetes group
`team-demo` receives namespace-local `view`. Push changes through Git.

## What Argo CD builds

| ApplicationSet | Application for the example | Access |
| --- | --- | --- |
| product-projects | product-demo-project | Only AppProjects on the hub, from this repository |
| product-namespaces | demo-dev-baseline, demo-prod-baseline | Platform baseline in the demo namespace |
| product-apps | demo-dev, demo-prod | Product workloads in the demo namespace |

The first Application renders [two separate projects](../charts/product-project/).
The product owns workloads in `demo`. The platform owns `fleet-platform-demo`,
which can manage only Namespace `demo` and the four namespaced baseline kinds.
Keep the hub provisioner `fleet-product-projects` under admin review. It can
write AppProjects in `argocd`. The add-on repositories in `fleet-platform`
have no such access. Never give product authors direct Application write access.

The two nested matrices expand each declaration by environment and then by
registered clusters labelled `fleet.gitops/environment`. Cluster names keep
Applications unique. A platform PR adding a cluster must align the server
allowlist in [values.yaml](../charts/product-project/values.yaml) with
[the inventory](../clusters/). The product contract stays unchanged.

The [baseline chart](../charts/product-namespace/README.md) selects small,
medium or large quotas. It also provisions default container limits, three
ingress policies, the group binding and Pod Security labels. Workloads retry
if the namespace is still missing. A project can take another reconciliation
cycle to appear. Verify the baseline before relying on its controls.

## Review and recovery

Run `python3 scripts/fleet_check.py` and `./scripts/validate.sh`. For this
example expect five additional Applications. The plan counts generated
Applications separately from the Terraform-managed root. Shared inputs,
declarations and production overlays require production review. A dev-only
deployment change does not.

After merge, inspect the ApplicationSets and Applications on `kind-platform`
and the namespace, quota, limits, policies and binding on each selected
cluster. If a project is missing, inspect the hub provisioning Application
first. For a missing environment, compare the inventory, registration labels
and server allowlist. Correct the reviewed input through a PR.

To roll back a workload, revert its change through a PR. Removing an entire
declaration can remove workloads. Project and baseline ApplicationSets retain
their resources on Application deletion. The Namespace also has `Prune=false`
during sync. Plan cleanup, data retention and access revocation separately.
