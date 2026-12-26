# Local Kind fleet

The platform team owns this Terraform root. [Module 02](https://www.platformengr.com/learn/fleet-gitops/course/02-clusters-as-code.html) stops after installing Argo CD and registering the workload clusters. The first apply is a separate, manual step after the infrastructure PR merges.

## What the plan should contain

| Terraform resource | First plan | Source |
| --- | --- | --- |
| Kind hub | `platform` | [Kind root](kind/main.tf) |
| Kind workload clusters | `dev`, `prod` | [Inventory](../clusters/) entries with `provider: kind` |
| Helm release | `argocd` in namespace `argocd` on the hub | [fleet-hub](modules/fleet-hub/main.tf) and [local values](argocd/values-local.yaml) |
| Argo CD cluster registrations | `cluster-dev`, `cluster-prod` on the hub | Inventory labels and certificates from the new workload clusters |

The initial Terraform plan should add six resources, with zero changes or deletions. The namespace is created by Helm. The public Git repository needs no credential Secret. The root Application is conditional on `root-app.yaml`, which arrives in Module 03. The GitHub Actions `plan` job counts generated Argo CD Applications, so zero is expected in this PR.

Each inventory filename supplies the cluster name. Kind joins the nodes to the shared Docker network, where the hub uses `https://dev-control-plane:6443` and `https://prod-control-plane:6443`. The registration labels carry the name, environment, region and upgrade wave. Both Terraform providers for hub access use the new hub endpoint and certificates. The default Helm profile is `local`, including when one workload cluster is named `prod`.

## First run after review

Start on an up-to-date, clean `main` in the repository root. Confirm the local Docker host and check that the names `platform`, `dev` and `prod` are unused. Stop if the checkout already has unexpected state, inputs, kubeconfig files or matching Docker containers.

```bash
git status -sb
docker context show
kind get clusters
docker ps -a --filter label=io.x-k8s.kind.cluster
cd infrastructure/kind
umask 077
terraform init -lockfile=readonly
terraform validate
terraform plan -out=fleet.tfplan
```

Read the resource names and counts above. If the plan matches and the rollout has been authorized, apply the reviewed plan from the same directory. A saved plan runs without a second confirmation.

```bash
terraform apply fleet.tfplan
```

## Verify the fleet

The provider writes separate kubeconfigs next to the Terraform root. In each new shell, run the export below from `infrastructure/kind`. Use an explicit context for every check. The default kubeconfig stays separate.

```bash
export KUBECONFIG="$PWD/platform-config:$PWD/dev-config:$PWD/prod-config"
for context in kind-platform kind-dev kind-prod; do
  kubectl --context "$context" get nodes
done
kubectl --context kind-platform -n argocd get pods
terraform output registered_clusters
kubectl --context kind-platform -n argocd get applications.argoproj.io
```

Expect one Ready node in each context, ready Argo CD pods on the hub and two registrations. The Terraform output lists labels only. Confirm both clusters in Argo CD under Settings → Clusters. No root Application is expected yet.

## State and recovery

The course uses local state and Kind admin certificates. Keep state, backups, saved plans and generated kubeconfigs private. Retain the state for future modules. Keep the reviewed provider lock file in Git. Avoid sharing these credentials with a real environment.

If an apply stops halfway, keep the state and inspect a fresh plan before retrying. A Git revert alone cannot undo infrastructure changes. Check the active Docker host, state, and any proposed replacements before proceeding. Moving this checkout changes the absolute kubeconfig paths and can cause replacement.
