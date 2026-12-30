import base64
import http.server
import json
import os
import pathlib
import re
import subprocess
import tempfile
import threading
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
WORKFLOWS_DIR = ROOT / ".github" / "workflows"


def extract_python_blocks(workflow_name: str) -> list[str]:
    text = (WORKFLOWS_DIR / workflow_name).read_text(encoding="utf-8")
    blocks = []
    pattern = re.compile(r"python3 - <<'PY'\n(.*?)\n([ \t]*)PY(?:\n|$)", re.DOTALL)
    for match in pattern.finditer(text):
        body, indent = match.group(1), match.group(2)
        lines = []
        for line in body.splitlines():
            if line.startswith(indent):
                lines.append(line[len(indent):])
            else:
                lines.append(line)
        blocks.append("\n".join(lines) + "\n")
    return blocks


class WorkflowSyntaxTests(unittest.TestCase):
    def test_workflows_exist_and_have_valid_structure(self):
        for name in (
            "reusable-pr-metadata.yml",
            "reusable-pr-gate.yml",
            "reusable-workflow-lint.yml",
            "ci.yml",
        ):
            path = WORKFLOWS_DIR / name
            self.assertTrue(path.exists(), f"Missing {name}")
            content = path.read_text(encoding="utf-8")
            self.assertIn("permissions:", content)
            if name != "ci.yml":
                self.assertIn("timeout-minutes:", content)

    def test_python_blocks_compile(self):
        meta_blocks = extract_python_blocks("reusable-pr-metadata.yml")
        gate_blocks = extract_python_blocks("reusable-pr-gate.yml")
        self.assertEqual(len(meta_blocks), 1)
        self.assertEqual(len(gate_blocks), 2)
        for idx, code in enumerate(meta_blocks + gate_blocks):
            compile(code, f"block_{idx}.py", "exec")

    def test_runs_on_parameterized_in_reusables(self):
        for name in (
            "reusable-pr-metadata.yml",
            "reusable-pr-gate.yml",
            "reusable-workflow-lint.yml",
        ):
            content = (WORKFLOWS_DIR / name).read_text(encoding="utf-8")
            self.assertIn("runs-on: ${{ fromJSON(inputs.runs_on) }}", content)
            self.assertIn('default: \'["ubuntu-latest"]\'', content)


class SpecCheckTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.spec_code = extract_python_blocks("reusable-pr-gate.yml")[0]

    def run_spec_check(self, title: str, body: str = "", labels: list[str] | None = None):
        env = {
            **os.environ,
            "PR_TITLE": title,
            "PR_BODY": body,
            "PR_LABELS": json.dumps(labels or []),
        }
        return subprocess.run(["python3", "-c", self.spec_code], env=env, capture_output=True, text=True)

    def test_non_feat_pr_skips_spec(self):
        res = self.run_spec_check("fix(ci): update workflow")
        self.assertEqual(res.returncode, 0)

    def test_feat_pr_requires_spec(self):
        res = self.run_spec_check("feat(ui): add dark mode", "No spec here")
        self.assertNotEqual(res.returncode, 0)
        self.assertIn("Feature PRs must reference a spec", res.stderr)

    def test_feat_pr_rejects_placeholder_spec(self):
        for body in ("Spec: TBD", "- **Spec:** TBD", "**Spec**: <url>"):
            res = self.run_spec_check("feat(ui): add dark mode", body)
            self.assertNotEqual(res.returncode, 0, f"Should reject {body!r}")

    def test_feat_pr_accepts_valid_spec(self):
        for body in (
            "Spec: docs/tasks/TASK-69.md",
            "**Spec**: docs/tasks/TASK-69.md",
            "- **Spec:** docs/tasks/TASK-69.md",
        ):
            res = self.run_spec_check("feat(ui): add dark mode", body)
            self.assertEqual(res.returncode, 0, res.stderr)
            self.assertIn("TASK-69.md", res.stdout)

    def test_feat_pr_accepts_no_spec_label(self):
        res = self.run_spec_check("feat(ui): add dark mode", "", ["no-spec"])
        self.assertEqual(res.returncode, 0)


class ReleaseGateTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.gate_code = extract_python_blocks("reusable-pr-gate.yml")[1]

    def _init_repo(self, tmpdir: str, gate_json: dict | None = None):
        def git(*args):
            subprocess.run(["git", *args], cwd=tmpdir, check=True, capture_output=True, text=True)

        git("init", "-b", "main")
        git("config", "user.email", "test@example.com")
        git("config", "user.name", "Tester")
        if gate_json is not None:
            p = pathlib.Path(tmpdir) / ".agents"
            p.mkdir(parents=True, exist_ok=True)
            (p / "release-gate.json").write_text(json.dumps(gate_json), encoding="utf-8")
        (pathlib.Path(tmpdir) / "README.md").write_text("init\n", encoding="utf-8")
        git("add", ".")
        git("commit", "-m", "chore: init")
        git("update-ref", "refs/remotes/origin/main", "HEAD")

    def _run_gate(self, tmpdir: str, head_ref: str, base_ref: str = "main"):
        sha = subprocess.run(
            ["git", "rev-parse", "HEAD"], cwd=tmpdir, check=True, capture_output=True, text=True
        ).stdout.strip()
        env = {**os.environ, "HEAD_REF": head_ref, "BASE_REF": base_ref, "HEAD_SHA": sha}
        return subprocess.run(
            ["python3", "-c", self.gate_code], cwd=tmpdir, env=env, capture_output=True, text=True
        )

    def test_skips_when_release_gate_file_absent(self):
        with tempfile.TemporaryDirectory() as tmp:
            self._init_repo(tmp, gate_json=None)
            res = self._run_gate(tmp, "feat/anything")
            self.assertEqual(res.returncode, 0)
            self.assertIn("skipping", res.stdout)

    def test_blocks_out_of_scope_feature_and_allows_in_scope(self):
        gate = {
            "release": "v1.0.0",
            "state": "ACTIVE",
            "protectedBranches": ["main"],
            "allowedFeatures": ["auth", "sync"],
        }
        with tempfile.TemporaryDirectory() as tmp:
            self._init_repo(tmp, gate_json=gate)
            ok = self._run_gate(tmp, "feat/auth/login")
            self.assertEqual(ok.returncode, 0, ok.stderr)
            blocked = self._run_gate(tmp, "feat/payments/stripe")
            self.assertNotEqual(blocked.returncode, 0)
            self.assertIn("outside active release", blocked.stderr)

    def test_blocks_tampering_with_release_gate(self):
        gate = {"release": "v1.0.0", "state": "ACTIVE", "allowedFeatures": ["auth"]}
        with tempfile.TemporaryDirectory() as tmp:
            self._init_repo(tmp, gate_json=gate)
            subprocess.run(["git", "checkout", "-b", "fix/bypass"], cwd=tmp, check=True, capture_output=True)
            (pathlib.Path(tmp) / ".agents" / "release-gate.json").write_text('{"state":"OPEN"}', encoding="utf-8")
            subprocess.run(["git", "add", "."], cwd=tmp, check=True, capture_output=True)
            subprocess.run(["git", "commit", "-m", "fix: tamper"], cwd=tmp, check=True, capture_output=True)
            res = self._run_gate(tmp, "fix/bypass")
            self.assertNotEqual(res.returncode, 0)
            self.assertIn("anti-tamper", res.stderr)


class PrMetadataTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.meta_code = extract_python_blocks("reusable-pr-metadata.yml")[0]

    def _run_with_mock_api(self, routes: dict, env_overrides: dict):
        patched = []

        class Handler(http.server.BaseHTTPRequestHandler):
            def log_message(self, format, *args):
                pass

            def do_GET(self):
                if self.path in routes:
                    status, body = routes[self.path]
                else:
                    status, body = 404, {"message": "Not Found"}
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(json.dumps(body).encode())

            def do_PATCH(self):
                length = int(self.headers.get("Content-Length", "0"))
                payload = json.loads(self.rfile.read(length).decode())
                patched.append((self.path, payload))
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(b"{}")

        server = http.server.HTTPServer(("127.0.0.1", 0), Handler)
        port = server.server_address[1]
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            env = {
                **os.environ,
                "GH_TOKEN": "test-token",
                "GITHUB_API_URL": f"http://127.0.0.1:{port}",
                "REPO": "nchungdev/demo",
                "PR_NUMBER": "42",
                "PR_TITLE": "feat(ui): add button",
                "HEAD_REF": "feat/ui/button",
                "BASE_REF": "main",
                "CURRENT_LABELS": "[]",
                "CURRENT_MILESTONE": "",
                "DEFAULT_RELEASE": "",
                "NEXT_RELEASE": "",
                "MANAGE_SCOPE_LABELS": "true",
                "OUT_OF_SCOPE_LABEL": "post-v1",
                **env_overrides,
            }
            res = subprocess.run(["python3", "-c", self.meta_code], env=env, capture_output=True, text=True)
            return res, patched
        finally:
            server.shutdown()
            server.server_close()

    def test_type_label_only_when_no_release_gate(self):
        res, patched = self._run_with_mock_api({}, {"CURRENT_LABELS": '["e2e"]'})
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertEqual(len(patched), 1)
        self.assertEqual(patched[0][1], {"labels": ["e2e", "feat"]})

    def test_syncs_milestone_and_scope_when_release_gate_exists(self):
        gate = {"release": "v1.0.0", "nextRelease": "v1.1.0", "allowedFeatures": ["auth"]}
        encoded = base64.b64encode(json.dumps(gate).encode()).decode()
        routes = {
            "/repos/nchungdev/demo/contents/.agents/release-gate.json?ref=main": (200, {"content": encoded}),
            "/repos/nchungdev/demo/milestones?state=open&per_page=100": (
                200,
                [{"number": 1, "title": "v1.0.0"}, {"number": 2, "title": "v1.1.0"}],
            ),
        }
        res, patched = self._run_with_mock_api(
            routes,
            {"PR_TITLE": "feat(pay): stripe", "HEAD_REF": "feat/pay/stripe"},
        )
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertEqual(patched[0][1], {"labels": ["feat", "post-v1"], "milestone": 2})


if __name__ == "__main__":
    unittest.main()
