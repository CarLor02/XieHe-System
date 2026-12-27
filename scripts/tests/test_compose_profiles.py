"""用临时配置验证 Compose 的实际服务图，不连接 Docker 守护进程。"""

import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


class ComposeProfileTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        (self.root / "scripts").mkdir()
        for name in ("compose.sh", "docker_start_all.sh"):
            shutil.copy(ROOT / "scripts" / name, self.root / "scripts")
        (self.root / "infrastructure").symlink_to(ROOT / "infrastructure")
        self.env = {"PATH": os.environ["PATH"], "HOME": os.environ["HOME"]}

    def services(self, **overrides):
        output = subprocess.check_output(
            ["./scripts/compose.sh", "config", "--format", "json"],
            cwd=self.root,
            env={**self.env, **overrides},
        )
        return json.loads(output)["services"]

    def check_local_models(self, services):
        for key, name, port in (("AP", "ai-ap", 8001), ("LAT", "ai-lat", 8002)):
            model = services[name]
            self.assertFalse(model.get("ports"))
            self.assertIn("medical_network", model["networks"])
            self.assertEqual(model["logging"], services["backend"]["logging"])
            self.assertNotIn(name, services["backend"]["depends_on"])
            dependency = services["ai-worker"]["depends_on"][name]
            self.assertEqual(dependency["condition"], "service_healthy")
            for caller in ("backend", "ai-worker"):
                env = services[caller]["environment"]
                self.assertEqual(
                    env[f"AI_{key}_MEASUREMENT_OBJECT_URL"],
                    f"http://{name}:{port}/api/measurement",
                )
                self.assertEqual(env["STORAGE_AI_ENDPOINT"], "http://frontend:3000")
                self.assertEqual(
                    model["environment"],
                    {
                        "STORAGE_AI_ENDPOINT": env["STORAGE_AI_ENDPOINT"],
                        "IMAGE_FILE_BUCKET": env["IMAGE_FILE_BUCKET"],
                    },
                )

    def test_templates_support_local_and_external_models(self):
        dotenv = self.root / "dotenv"
        dotenv.mkdir()
        for template in (ROOT / "dotenv").glob(".env.*.example"):
            shutil.copy(template, dotenv / template.stem)
        self.env.update(
            BACKEND_PORT_BIND="127.0.0.1:8080:8080",
            FRONTEND_PORT_BIND="127.0.0.1:3030:3000",
        )
        self.check_local_models(self.services())
        external = {
            "AI_AP_MEASUREMENT_OBJECT_URL": "http://models:16000/api/measurement",
            "AI_LAT_MEASUREMENT_OBJECT_URL": "http://models:16001/api/measurement",
            "STORAGE_AI_ENDPOINT": "https://files.example.com",
        }
        services = self.services(COMPOSE_PROFILES="", **external)
        self.assertFalse({"ai-ap", "ai-lat"} & services.keys())
        for caller in ("backend", "ai-worker"):
            for key, value in external.items():
                self.assertEqual(services[caller]["environment"][key], value)

    def run_installer(self, **overrides):
        # 只允许安装脚本在临时目录生成配置，再交给真实 Compose 解析。
        shutil.copy(ROOT / "deploy_pc.sh", self.root)
        docker = self.root / "docker"
        docker.write_text("#!/bin/sh\nexit 0\n")
        docker.chmod(0o700)
        subprocess.run(
            ["./deploy_pc.sh", "--yes", "--skip-pull", "--ip", "192.0.2.1"],
            cwd=self.root,
            env={**self.env, **overrides, "PATH": f"{self.root}:{self.env['PATH']}"},
            stdout=subprocess.DEVNULL,
            check=True,
        )

    def test_pc_installer_defaults_to_local_models(self):
        self.run_installer()
        services = self.services()
        self.check_local_models(services)
        self.assertNotIn("uptime-kuma", services)

    def test_monitoring_is_optional_and_independent_of_business_services(self):
        self.run_installer(COMPOSE_PROFILES="ai,monitoring")
        services = self.services()
        self.check_local_models(services)
        kuma = services.pop("uptime-kuma")
        self.assertFalse(kuma.get("depends_on"))
        for service in services.values():
            self.assertNotIn("uptime-kuma", service.get("depends_on", {}))
        self.assertEqual(kuma["logging"], services["backend"]["logging"])
        self.assertIn("medical_network", kuma["networks"])
        self.assertEqual(kuma["environment"], {"UPTIME_KUMA_DB_TYPE": "sqlite"})
        (data,) = kuma["volumes"]
        self.assertEqual((data["type"], data["target"]), ("volume", "/app/data"))
        (port,) = kuma["ports"]
        self.assertEqual((port["host_ip"], port["published"]), ("127.0.0.1", "3001"))

        external = self.services(COMPOSE_PROFILES="monitoring", UPTIME_KUMA_PORT="3101")
        self.assertFalse({"ai-ap", "ai-lat"} & external.keys())
        (port,) = external["uptime-kuma"]["ports"]
        self.assertEqual((port["published"], port["target"]), ("3101", 3001))

    def test_pc_installer_can_skip_models_without_weights(self):
        self.run_installer(COMPOSE_PROFILES="")
        services = self.services()
        self.assertFalse({"ai-ap", "ai-lat"} & services.keys())
        for caller in ("backend", "ai-worker"):
            for view in ("AP", "LAT"):
                self.assertFalse(
                    services[caller]["environment"][f"AI_{view}_MEASUREMENT_OBJECT_URL"]
                )


if __name__ == "__main__":
    unittest.main()
