from contextlib import chdir
import subprocess
import tempfile
import unittest
from pathlib import Path

from scripts.production_gate import production_paths, reaches_production


class ProductionGateTest(unittest.TestCase):
    def test_shared_and_prod_inputs(self):
        for path in (
            "applicationsets/platform-helm-addons-appset.yaml",  # PR #12
            "applicationsets/fleet-platform-project.yaml",
            "applicationsets/nested/another.yaml",
            "clusters/prod.yaml",
            "root-app.yaml",
            "addons/namespaces/base/platform-namespaces.yaml",
            "addons/kyverno-policies/base/protect-platform-baseline.yaml",
            "addons/kyverno-policies/overlays/prod/kustomization.yaml",
            "applicationsets/kyverno-policies-appset.yaml",
            "addons/security/policies/overlays/prod/rules/guard.yaml",
            "charts/product-namespace/templates/rbac.yaml",
            "products/schema.json",
            "applicationsets/product-apps.yaml",
            "applicationsets/product-namespaces.yaml",
            "applicationsets/product-projects.yaml",
            "applicationsets/fleet-product-projects.yaml",
            "charts/product-project/templates/appproject.yaml",
            "products/checkout/product.yaml",
            "product-deployments/checkout/base/deployment.yaml",
            "product-deployments/checkout/prod/kustomization.yaml",
            "infrastructure/modules/fleet-hub/main.tf",
            "infrastructure/argocd/values-local.yaml",
            ".github/workflows/production-gate.yaml",
            "scripts/production_gate.py",
        ):
            with self.subTest(path=path):
                self.assertTrue(reaches_production(path, ()))

    def test_dev_and_docs(self):
        for path in (
            "addons/namespaces/overlays/dev/kustomization.yaml",  # PRs #9 and #10
            "addons/security/policies/overlays/dev/rules/test.yaml",
            "addons/kyverno-policies/overlays/dev/kustomization.yaml",
            "product-deployments/checkout/dev/kustomization.yaml",
            "docs/production.md",
            "infrastructure/README.md",
        ):
            with self.subTest(path=path):
                self.assertFalse(reaches_production(path, ()))

    def test_inventory_and_moves_across_revisions(self):
        with tempfile.TemporaryDirectory() as repo, chdir(repo):

            def commit():
                subprocess.run(["git", "add", "-A"], check=True)
                subprocess.run(["git", "-c", "user.name=Test", "-c", "user.email=test@example.org",
                                "commit", "-qm", "fixture"], check=True)

            subprocess.run(["git", "init", "-q"], check=True)
            Path("clusters").mkdir()
            prod = Path("clusters/eu.yaml")
            dev = Path("clusters/dev.yaml")
            prod.write_text('environment: "prod" # quoted value\n')
            dev.write_text("environment: dev\n")
            old = Path("addons/ns/overlays/prod/item.yaml")
            new = Path("addons/ns/overlays/dev/item.yaml")
            old.parent.mkdir(parents=True)
            new.parent.mkdir(parents=True)
            old.write_text("unchanged contents\n")
            commit()

            dev.write_text("environment: dev\nregion: local\n")
            commit()
            self.assertEqual(list(production_paths("HEAD^", "HEAD")), [])

            old.rename(new)
            prod.write_text("environment: dev\n")
            dev.write_text("environment: prod\n")
            commit()
            self.assertCountEqual(production_paths("HEAD^", "HEAD"), [str(old), str(prod), str(dev)])

            dev.unlink()
            Path("clusters/new.yaml").write_text("environment: prod\n")
            commit()
            self.assertCountEqual(production_paths("HEAD^", "HEAD"), [str(dev), "clusters/new.yaml"])
