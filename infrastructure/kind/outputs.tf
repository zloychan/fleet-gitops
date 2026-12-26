output "contexts" {
  description = "kubectl contexts in the per-cluster kubeconfig files."
  value = merge(
    { hub = "kind-${kind_cluster.hub.name}" },
    { for name, c in kind_cluster.spoke : name => "kind-${c.name}" }
  )
}

output "registered_clusters" {
  description = "Spokes registered with Argo CD and the labels product ApplicationSets select on."
  value       = module.fleet_hub.registered_clusters
}

output "next_steps" {
  value = <<-EOT
    Select the fleet contexts in this shell:
      export KUBECONFIG='${join(":", concat([kind_cluster.hub.kubeconfig_path], [for c in kind_cluster.spoke : c.kubeconfig_path]))}'

    Argo CD UI:
      kubectl --context kind-${kind_cluster.hub.name} -n argocd port-forward svc/argocd-server 8080:443
      https://localhost:8080
    After adding the root Application in Module 03:
      kubectl --context kind-${kind_cluster.hub.name} -n argocd get applications -w
  EOT
}
