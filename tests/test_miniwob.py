import json
from pathlib import Path
import re
import tempfile
import unittest
import urllib.error
import urllib.request

from framework import miniwob


class MiniWoBTests(unittest.TestCase):
    def test_first_episode_only(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            page = root / 'miniwob/html/miniwob/click-button.html'
            page.parent.mkdir(parents=True)
            page.write_text('<body></body>')
            with miniwob.episode(root, 'click-button', 7, 30) as (url, _, grade):
                with urllib.request.urlopen(url, timeout=3) as response:
                    html = response.read().decode()
                self.assertIn('Math.seedrandom(7)', html)
                self.assertIn('EPISODE_MAX_TIME = 30000', html)
                with self.assertRaises(urllib.error.HTTPError) as err:
                    urllib.request.urlopen(url, timeout=3)
                self.assertEqual(err.exception.code, 410)
                report = re.search(r"sendBeacon\('([^']+)'", html)[1]
                for payload in ('started', [0.5, 0.4, False], [1, 1, False]):
                    with urllib.request.urlopen(urllib.parse.urljoin(url, report), json.dumps(payload).encode(), timeout=3) as r:
                        self.assertEqual(r.status, 204)
                result = grade('done')
                self.assertEqual((result['score'], result['raw_reward']), (0, 0.5))

    def test_no_unlisted_task(self):
        with self.assertRaises(ValueError), miniwob.episode(Path('.'), '../secret', 42, 10):
            self.fail('unexpected server')
