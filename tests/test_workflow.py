"""Guard the intended self-hosted deployment boundaries without executing CI."""
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]


class WorkflowTests(unittest.TestCase):
    def test_self_hosted_build_and_hosted_pages_deploy(self):
        text = (ROOT/'.github/workflows/publish.yml').read_text()
        build, deploy = text.split('\n  deploy:', 1)
        self.assertIn('runs-on: [self-hosted, linux, opnsense-build]', build)
        self.assertNotIn('ubuntu-latest', build)
        self.assertIn('runs-on: ubuntu-latest', deploy)
        self.assertNotIn('BUILD_SSH_KEY', deploy)

    def test_private_keys_and_build_not_exposed_to_pull_requests(self):
        text = (ROOT/'.github/workflows/publish.yml').read_text()
        self.assertIn('workflow_dispatch:', text)
        self.assertNotIn('pull_request', text)
        self.assertIn('StrictHostKeyChecking=yes', text)
        self.assertIn('BatchMode=yes', text)
        self.assertIn('mktemp -d "$RUNNER_TEMP/', text)
        self.assertNotIn('$HOME/.ssh/build_key', text)


if __name__ == '__main__':
    unittest.main()
