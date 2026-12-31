"""Test the fleet preview with a disposable product. No Kubernetes API calls."""
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import yaml

from scripts import fleet_check as fleet


class Products(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        for path in ("applicationsets", "clusters", "charts/product-project"):
            shutil.copytree(fleet.ROOT / path, self.root / path)
        shutil.copy(fleet.ROOT / "root-app.yaml", self.root)
        self.file = self.root / "products/demo/product.yaml"
        self.file.parent.mkdir(parents=True)
        shutil.copy(fleet.ROOT / "products/schema.json", self.root / "products")
        self.owners = self.root / ".github/CODEOWNERS"
        self.owners.parent.mkdir()
        self.owners.write_text("/products/demo/ @zloychan\n/product-deployments/demo/ @zloychan\n")
        self.deploy = self.root / "product-deployments/demo"
        for env in ("dev", "prod"):
            folder = self.deploy / env
            folder.mkdir(parents=True)
            (folder / "kustomization.yaml").write_text("resources: [../base]\n")
        base = self.deploy / "base"
        base.mkdir()
        (base / "kustomization.yaml").write_text("resources: [service.yaml]\n")
        (base / "service.yaml").write_text("apiVersion: v1\nkind: Service\nmetadata: {name: demo}\n")
        self.repo = fleet.load_yaml(self.root / "root-app.yaml")["spec"]["source"]["repoURL"]
        self.product = dict(name="demo", owner="team-demo", costCenter="cc-12", repository=self.repo,
                            path="product-deployments/demo", podSecurity="restricted",
                            environments=[dict(environment="dev", size="small"),
                                          dict(environment="prod", size="medium")])
        scope = patch.object(fleet, "ROOT", self.root)
        scope.start()
        self.addCleanup(scope.stop)
        self.addCleanup(fleet.errors.clear)
        self.inv = fleet.load_inventory()
        self.assertEqual(fleet.errors, [])

    def check(self, **changes):
        fleet.errors.clear()
        doc = dict(apiVersion="platform.platformengr.io/v1alpha1", kind="Product",
                   product=dict(self.product, **changes))
        self.file.write_text(yaml.safe_dump(doc))
        fleet.load_products(self.inv, self.repo)
        return "\n".join(fleet.errors)

    def test_empty_then_product(self):
        before = fleet.simulate(self.inv)
        self.assertFalse(any(a["product"] for a in before))
        self.assertEqual(self.check(), "")
        apps = fleet.simulate(self.inv)
        self.assertEqual(fleet.errors, [])
        self.assertEqual([a for a in apps if not a["product"]], before)
        expected = {"product-demo-project": ("fleet-product-projects", "hub", "argocd", "charts/product-project")}
        for cluster, entry in self.inv.items():
            env = entry["environment"]
            if env in ("dev", "prod"):
                expected[f"demo-{cluster}"] = ("demo", cluster, "demo", f"product-deployments/demo/{env}")
                expected[f"demo-{cluster}-baseline"] = ("fleet-platform-demo", cluster, "demo", "charts/product-namespace")
        self.assertEqual({a["name"]: (a["project"], fleet.cluster_name(a["server"], self.inv),
                                     a["namespace"], a["source"]) for a in apps if a["product"]}, expected)

    def test_generated_values_and_retry(self):
        self.assertEqual(self.check(), "")
        for file in sorted((self.root / "applicationsets").glob("product-*.yaml")):
            spec = fleet.load_yaml(file)["spec"]
            params = fleet.gen_params(spec["generators"][0], self.inv, True, {}, str(file))
            for row in params:
                app = fleet.render(spec["template"], row, True)["spec"]
                source = app["source"]
                self.assertEqual(source["repoURL"], self.repo)
                self.assertEqual(source["targetRevision"], "main")
                if file.stem == "product-apps":
                    self.assertGreater(app["syncPolicy"]["retry"]["limit"], 0)
                    self.assertNotIn("CreateNamespace=true", app["syncPolicy"].get("syncOptions", []))
                else:
                    values = yaml.safe_load(source["helm"]["values"])
                    self.assertEqual(values["product"], self.product)
                    if file.stem == "product-namespaces":
                        self.assertEqual(values["environment"], row["environment"])
                        self.assertEqual(values["size"], row["size"])

    def test_rendered_permissions(self):
        self.assertEqual(self.check(), "")
        output = subprocess.check_output(["helm", "template", "demo", "charts/product-project", "-f", self.file])
        projects = {p["metadata"]["name"]: p["spec"] for p in yaml.safe_load_all(output)}
        self.assertEqual(set(projects), {"demo", "fleet-platform-demo"})
        for spec in projects.values():
            self.assertEqual(spec["sourceRepos"], [self.repo])
            self.assertCountEqual(spec["destinations"], [
                {"namespace": "demo", "server": c["server"]} for c in self.inv.values()
                if c["environment"] in ("dev", "prod")])
        self.assertEqual(projects["demo"]["clusterResourceWhitelist"], [])
        self.assertEqual(projects["fleet-platform-demo"]["clusterResourceWhitelist"],
                         [dict(group="", kind="Namespace", name="demo")])
        hub = fleet.load_yaml(self.root / "applicationsets/fleet-product-projects.yaml")["spec"]
        self.assertEqual(hub["sourceRepos"], [self.repo])
        self.assertEqual(hub["destinations"], [dict(server="https://kubernetes.default.svc", namespace="argocd")])
        self.assertEqual(hub["namespaceResourceWhitelist"], [dict(group="argoproj.io", kind="AppProject")])
        self.assertEqual(hub["clusterResourceWhitelist"], [])

    def test_dev_only(self):
        self.assertEqual(self.check(environments=self.product["environments"][:1]), "")
        output = subprocess.check_output(["helm", "template", "demo", "charts/product-project", "-f", self.file])
        for project in yaml.safe_load_all(output):
            self.assertCountEqual(project["spec"]["destinations"], [
                {"namespace": "demo", "server": c["server"]} for c in self.inv.values()
                if c["environment"] == "dev"])
        self.assertFalse(any(a["name"] == "demo-prod" for a in fleet.simulate(self.inv)))
        self.assertEqual(fleet.errors, [])

    def test_invalid_contracts(self):
        for changes, message in (
            (dict(name="different"), "must match"),
            (dict(name="fleet-platform"), "not"),
            (dict(name="kyverno"), "not"),
            (dict(repository="https://example.org/repo.git"), "repository"),
            (dict(path="../applicationsets"), "path"),
            (dict(path="product-deployments/other"), "product-deployments/demo"),
            (dict(podSecurity="privileged"), "podSecurity"),
            (dict(environments=[dict(environment="staging", size="small")]), "matches no cluster"),
            (dict(environments=[dict(environment="dev", size="huge")]), "size"),
            (dict(environments=self.product["environments"] * 2), "listed twice"),
            (dict(cluster="dev"), "Additional properties"),
        ):
            with self.subTest(changes=changes):
                self.assertIn(message, self.check(**changes))
        self.product.pop("owner")
        self.assertIn("required property", self.check())

    def test_missing_config_or_owner(self):
        self.owners.write_text("* @zloychan\n/products/demo/ @zloychan\n/product-deployments/demo/\n")
        self.assertIn("CODEOWNERS", self.check())
        (self.deploy / "dev/kustomization.yaml").unlink()
        self.assertIn("does not exist", self.check())

    def test_external_or_cross_environment_inputs(self):
        overlay = self.deploy / "prod/kustomization.yaml"
        for path in ("../dev", "../../../applicationsets", "https://example.org/base"):
            overlay.write_text(f"resources: [{path}]\n")
            self.assertIn("expected a local", self.check())
        override = self.deploy / "prod/.argocd-source.yaml"
        override.write_text("path: ../dev")
        self.assertIn("source overrides", self.check())
        overlay.unlink()
        overlay.symlink_to("../dev/kustomization.yaml")
        self.assertIn("symlinks", self.check())

    def test_duplicate_application(self):
        self.assertEqual(self.check(), "")
        other = self.root / "applicationsets/collision.yaml"
        other.write_text("kind: Application\nmetadata: {name: demo-dev}\n")
        fleet.simulate(self.inv)
        self.assertIn("duplicate Application name 'demo-dev'", "\n".join(fleet.errors))
