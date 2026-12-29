import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import yaml

from src.generators.code_generator import CodeGenerator
from src.llm.client import TruncatedReplyError
from src.quality.bug_fixer import BugFixer
from src.quality.code_reviewer import CodeReviewer
from src.utils.naming import slugify, stack_name

NAME = 'Real-Time: Industrial Anomaly & "Narrative" $(System)'


class TestNaming(unittest.TestCase):
    def test_slugify(self):
        self.assertEqual(slugify("Real-Time Anomaly & Narrative System"), "real-time-anomaly-narrative-system")
        self.assertEqual(slugify("AI/ML: my_app!"), "ai-ml-my-app")
        self.assertEqual(slugify("&"), "app")

    def test_stack_name(self):
        self.assertEqual(stack_name("3D Viewer"), "app-3d-viewer")
        self.assertLessEqual(len(stack_name("x" * 300)), 128)


class TestGeneratedFiles(unittest.TestCase):
    def setUp(self):
        llm = mock.MagicMock()
        llm.generate_batch.return_value = {"app_code": "x = 1\n", "readme": "r", "cloudformation": ""}
        idea = {"name": NAME, "description": "d", "features": [], "aws_services": ["s3"]}
        self.files = CodeGenerator(llm).generate_app(idea, "rag_on_aws", Path("."))

    def test_deploy_script_passes_one_safe_stack_name(self):
        with tempfile.TemporaryDirectory() as d:
            aws = Path(d) / "aws"
            aws.write_text('#!/bin/bash\nprintf "%s\\n" "$@"\n')
            aws.chmod(0o755)
            result = subprocess.run(
                ["bash", "-c", self.files["aws/deploy.sh"]],
                env={"PATH": f"{d}:/usr/bin:/bin"}, capture_output=True, text=True
            )
        self.assertEqual((result.returncode, result.stderr), (0, ""))
        lines = result.stdout.splitlines()
        self.assertIn(f"Deploying {NAME} to AWS...", lines)
        self.assertEqual(lines[lines.index("--stack-name") + 1],
                         "real-time-industrial-anomaly-narrative-system")

    def test_placeholder_template_is_valid_yaml(self):
        loader = type("CfnLoader", (yaml.SafeLoader,), {})
        loader.add_multi_constructor("!", lambda ldr, suffix, node: node.value)
        template = yaml.load(self.files["aws/cloudformation/template.yaml"], Loader=loader)
        self.assertIn(NAME, template["Description"])
        self.assertEqual(template["Resources"]["AppLogGroup"]["Properties"]["LogGroupName"],
                         "/real-time-industrial-anomaly-narrative-system")


class TestLostReplies(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        (self.root / "app.py").write_text("x = 1\n")
        self.llm = mock.MagicMock()

    def test_unreadable_review_raises(self):
        for reply in ("[{", "", "{}"):
            self.llm.generate.return_value = reply
            with self.assertRaises(ValueError):
                CodeReviewer(self.llm).review_app(self.root)
        self.llm.generate.return_value = "```json\n[]\n```"
        self.assertEqual(CodeReviewer(self.llm).review_app(self.root), [])

    def test_failed_review_is_reported(self):
        from scripts.daily_iteration import DailyIterator
        it = DailyIterator.__new__(DailyIterator)
        it.config = mock.MagicMock()
        it.config.github.target_repo_path = self.root
        it.config.generation.bug_fixes.count = 1
        self.llm.generate.side_effect = TruncatedReplyError("cut off")
        it.code_reviewer = CodeReviewer(self.llm)
        failed = []
        self.assertEqual(it._fix_bugs([{"name": "Demo", "path": "."}], failed), [])
        self.assertEqual(failed, ["Demo: cut off"])

    def test_cut_off_startup_check_does_not_stop_the_run(self):
        from scripts.daily_iteration import DailyIterator
        it = DailyIterator.__new__(DailyIterator)
        it.config = mock.MagicMock()
        it.llm = self.llm
        self.llm.generate.side_effect = TruncatedReplyError("cut off")
        it._check_llm()

    def test_cut_off_fix_keeps_earlier_fixes(self):
        self.llm.generate.side_effect = ["x = 2\n", TruncatedReplyError("cut off")]
        issues = [{"severity": "high", "issue": i, "suggestion": "s"} for i in "ab"]
        self.assertEqual(len(BugFixer(self.llm).fix_issues(self.root, issues)), 1)
        self.assertEqual((self.root / "app.py").read_text().strip(), "x = 2")


if __name__ == "__main__":
    unittest.main()
