{{- define "pn.name" -}}
{{- required "product.name is required" .Values.product.name -}}
{{- end -}}

{{- define "pn.size" -}}
{{- $s := index (.Files.Get "profiles.yaml" | fromYaml) .Values.size -}}
{{- if not $s -}}{{- fail (printf "unknown size %q" .Values.size) -}}{{- end -}}
{{- toYaml $s -}}
{{- end -}}

{{- define "pn.labels" -}}
app.kubernetes.io/managed-by: argocd
fleet.gitops/managed-by: platform
fleet.gitops/product: {{ include "pn.name" . | quote }}
fleet.gitops/owner: {{ required "product.owner is required" .Values.product.owner | quote }}
fleet.gitops/environment: {{ .Values.environment | quote }}
fleet.gitops/cost-center: {{ required "product.costCenter is required" .Values.product.costCenter | quote }}
{{- end -}}
