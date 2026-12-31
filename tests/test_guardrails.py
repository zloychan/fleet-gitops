"""Offline checks. No Kubernetes API or registry is used."""

import json
import subprocess
import tempfile
import unittest
from pathlib import Path

import yaml


BASELINE = "protect-platform-baseline"
IMAGES = "disallow-latest-tag"
RESOURCES = "require-requests-limits"
ADMIN = ("kubernetes-admin", ["kubeadm:cluster-admins", "system:authenticated"])
TEAM = ("developer", ["team-demo", "system:authenticated"])


def documents(*args):
    return list(yaml.safe_load_all(subprocess.check_output(args, text=True)))


class Guardrails(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(temp.cleanup)
        cls.work = Path(temp.name)
        for env in ("dev", "prod"):
            policies = documents("kustomize", "build", f"addons/kyverno-policies/overlays/{env}")
            (cls.work / env).with_suffix(".yaml").write_text(yaml.safe_dump_all(policies))
        cls.objects = documents("helm", "template", "demo", "charts/product-namespace",
                                "--set", "product.name=demo,product.owner=team-demo,product.costCenter=cc-12")

    def check_admission(self, obj, expected, *, env="prod", user=TEAM, operation="CREATE", old=None,
                        namespace_type="product"):
        # A missing match, policy error or unexpected skip is not a negative test pass.
        values = {
            "apiVersion": "cli.kyverno.io/v1alpha1", "kind": "Value",
            "metadata": {"name": "context"},
            "namespaceSelector": [{"name": "demo", "labels": {"fleet.gitops/type": namespace_type}}],
            "globalValues": {"request.operation": operation},
        }
        if old is not None:
            values["globalValues"]["request.oldObject"] = old
        identity = {
            "apiVersion": "cli.kyverno.io/v1alpha1", "kind": "UserInfo",
            "metadata": {"name": "caller"},
            "userInfo": {"username": user[0], "groups": user[1]},
        }
        for name, data in (("input", obj), ("values", values), ("user", identity)):
            (self.work / f"{name}.yaml").write_text(yaml.safe_dump(data))
        p = subprocess.run(
            ["kyverno", "apply", f"{env}.yaml", "-r", "input.yaml", "-f", "values.yaml",
             "-u", "user.yaml", "--policy-report", "--remove-color", "--audit-warn"],
            cwd=self.work, text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=30)
        if not expected:
            self.assertEqual(p.returncode, 0)
            self.assertIn("resource skipped", p.stdout)
            return
        self.assertIn("apiVersion: wgpolicyk8s.io/", p.stdout, p.stdout[-1200:])
        report = yaml.safe_load(p.stdout[p.stdout.index("apiVersion: wgpolicyk8s.io/"):])
        results = [(r["policy"], r["result"]) for r in report.get("results", [])]
        self.assertCountEqual(results, list(expected.items()), p.stdout[:1500])
        self.assertEqual(p.returncode, int("fail" in expected.values()))

    def test_actions_and_scope(self):
        for env, action in (("dev", "Audit"), ("prod", "Enforce")):
            policies = list(yaml.safe_load_all((self.work / f"{env}.yaml").read_text()))
            self.assertEqual(len(policies), 3)
            self.assertEqual({p["metadata"]["name"]: p["spec"]["validationFailureAction"] for p in policies},
                             {BASELINE: "Enforce", IMAGES: action, RESOURCES: action})
            for p in policies:
                self.assertEqual((p["apiVersion"], p["kind"]), ("kyverno.io/v1", "ClusterPolicy"))
                self.assertTrue(p["spec"]["rules"])

    def test_rendered_baseline(self):
        self.assertCountEqual([d["kind"] for d in self.objects],
                              ["Namespace", "ResourceQuota", "LimitRange", "RoleBinding"] + ["NetworkPolicy"] * 3)
        for d in self.objects:
            m = d["metadata"]
            self.assertEqual(m["labels"]["fleet.gitops/owner"], "team-demo")
            self.assertEqual(m["labels"]["fleet.gitops/cost-center"], "cc-12")
            if d["kind"] == "Namespace":
                self.assertEqual(m["name"], "demo")
                self.assertEqual(m["labels"]["fleet.gitops/type"], "product")
                self.assertEqual(m["annotations"]["argocd.argoproj.io/sync-options"], "Prune=false")
                for mode in ("enforce", "audit", "warn"):
                    self.assertEqual(m["labels"]["pod-security.kubernetes.io/" + mode], "restricted")
            else:
                self.assertEqual(m["namespace"], "demo")
            if d["kind"] == "RoleBinding":
                self.assertEqual(d["roleRef"]["name"], "view")
                self.assertEqual(d["subjects"], [{"apiGroup": "rbac.authorization.k8s.io",
                                                   "kind": "Group", "name": "team-demo"}])

    def test_size_profiles_and_ingress(self):
        for size, cpu, memory, pods in (("small", 1, 2, 20), ("medium", 2, 4, 40), ("large", 4, 8, 80)):
            docs = documents("helm", "template", "demo", "charts/product-namespace", "--set",
                             f"size={size},environment=prod,product.podSecurity=baseline")
            quota = next(d["spec"]["hard"] for d in docs if d["kind"] == "ResourceQuota")
            self.assertEqual(quota, {"requests.cpu": str(cpu), "requests.memory": f"{memory}Gi",
                                     "limits.cpu": str(2 * cpu), "limits.memory": f"{2 * memory}Gi",
                                     "pods": str(pods)})
            ns = next(d for d in docs if d["kind"] == "Namespace")
            self.assertEqual(ns["metadata"]["labels"]["pod-security.kubernetes.io/enforce"], "baseline")
            self.assertEqual(ns["metadata"]["labels"]["fleet.gitops/environment"], "prod")
            policies = {d["metadata"]["name"]: d["spec"] for d in docs if d["kind"] == "NetworkPolicy"}
            self.assertEqual(policies["default-deny-ingress"], {"podSelector": {}, "policyTypes": ["Ingress"]})
            self.assertEqual(policies["allow-same-namespace"]["ingress"], [{"from": [{"podSelector": {}}]}])
            self.assertEqual(policies["allow-from-ingress"]["ingress"], [
                {"from": [{"namespaceSelector": {"matchLabels": {"kubernetes.io/metadata.name": "ingress-system"}}}]}
            ])

    def test_product_project(self):
        project, baseline = documents("helm", "template", "demo", "charts/product-project")
        self.assertEqual(baseline["spec"]["clusterResourceWhitelist"],
                         [{"group": "", "kind": "Namespace", "name": "example"}])
        self.assertEqual(project["spec"]["destinations"], baseline["spec"]["destinations"])
        self.assertEqual(project["spec"]["namespaceResourceWhitelist"],
                         [{"group": "apps", "kind": "Deployment"}, {"group": "", "kind": "Service"}])
        self.assertEqual(project["spec"]["clusterResourceWhitelist"], [])
        denied = {(rule["group"], rule["kind"]) for rule in project["spec"]["namespaceResourceBlacklist"]}
        for arg in ("product.name=default", "product.repository=*"):
            check = subprocess.run(["helm", "template", "demo", "charts/product-project", "--set", arg],
                                   capture_output=True)
            self.assertNotEqual(check.returncode, 0)
        for item in self.objects:
            if item["kind"] != "Namespace":
                self.assertIn((item["apiVersion"].rpartition("/")[0], item["kind"]), denied)

    def test_reject_unsafe_chart_inputs(self):
        for arg in ("size=unlimited", "product.owner=system:masters", "product.name=kube-system",
                    "product.podSecurity=privileged", "sizes.small.quota.pods=999"):
            with self.subTest(arg=arg):
                p = subprocess.run(["helm", "template", "example", "charts/product-namespace", "--set", arg],
                                   capture_output=True)
                self.assertNotEqual(p.returncode, 0)

    def test_platform_can_create_baseline(self):
        for env in ("dev", "prod"):
            for obj in self.objects:
                with self.subTest(env=env, resource=obj["metadata"]["name"]):
                    self.check_admission(obj, {BASELINE: "pass"}, env=env, user=ADMIN)

    def test_protected_objects(self):
        for obj in self.objects:
            with self.subTest(name=obj["metadata"]["name"]):
                self.check_admission(obj, {BASELINE: "pass"}, operation="UPDATE", user=ADMIN, old=obj)
                self.check_admission(obj, {BASELINE: "fail"}, operation="DELETE", old=obj)
                changed = json.loads(json.dumps(obj))
                changed["metadata"]["labels"] = {"app": "other"}
                self.check_admission(changed, {BASELINE: "fail"}, operation="UPDATE", old=obj)

    def test_no_blanket_exemptions(self):
        obj = next(d for d in self.objects if d["kind"] == "NetworkPolicy")
        obj = dict(obj, metadata={"name": "extra", "namespace": "demo"})
        for identity in (TEAM, ("kubernetes-admin", []), ("other", ADMIN[1]),
                         ("system:serviceaccount:kube-system:example", ["system:serviceaccounts:kube-system"])):
            with self.subTest(identity=identity):
                self.check_admission(obj, {BASELINE: "fail"}, env="dev", user=identity)
        self.check_admission(obj, {BASELINE: "pass"}, user=ADMIN)
        self.check_admission(obj, {}, namespace_type="platform")

    def test_workloads(self):
        image = "registry.example.org:5000/demo"
        ok = {"name": "app", "image": image + ":v1",
              "resources": {"requests": {"cpu": "10m", "memory": "20Mi"}, "limits": {"memory": "32Mi"}}}
        pod = {"apiVersion": "v1", "kind": "Pod", "metadata": {"name": "demo", "namespace": "demo"},
               "spec": {"containers": [ok]}}
        self.check_admission(pod, {IMAGES: "pass", RESOURCES: "pass"})
        pod["spec"]["containers"] = [dict(ok, image=image + "@sha256:" + "a" * 64)]
        self.check_admission(pod, {IMAGES: "pass", RESOURCES: "pass"})
        for bad in ("demo", image, image + ":latest", "demo:latest@sha256:" + "a" * 64):
            with self.subTest(image=bad):
                pod["spec"]["containers"] = [ok, dict(ok, name="sidecar", image=bad)]
                self.check_admission(pod, {IMAGES: "fail", RESOURCES: "pass"})
        pod["spec"] = {"containers": [ok], "initContainers": [{"name": "init", "image": "demo:latest"}]}
        self.check_admission(pod, {IMAGES: "fail", RESOURCES: "fail"})
        self.check_admission(pod, {IMAGES: "warn", RESOURCES: "warn"}, env="dev")
        self.check_admission(pod, {}, namespace_type="platform")
        for group, key in (("requests", "cpu"), ("requests", "memory"), ("limits", "memory")):
            with self.subTest(field=key, group=group):
                incomplete = json.loads(json.dumps(ok))
                del incomplete["resources"][group][key]
                pod["spec"] = {"containers": [incomplete]}
                self.check_admission(pod, {IMAGES: "pass", RESOURCES: "fail"})
        deployment = {"apiVersion": "apps/v1", "kind": "Deployment", "metadata": pod["metadata"],
                      "spec": {"selector": {"matchLabels": {"app": "demo"}},
                               "template": {"metadata": {"labels": {"app": "demo"}},
                                            "spec": {"containers": [{"name": "app", "image": "demo:latest"}]}}}}
        self.check_admission(deployment, {IMAGES: "fail", RESOURCES: "fail"})
        deployment["spec"]["template"]["spec"]["containers"] = [ok]
        self.check_admission(deployment, {IMAGES: "pass", RESOURCES: "pass"})


if __name__ == "__main__":
    unittest.main()
