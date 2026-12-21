import contextlib
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import gpt_site as profiles


class SiteTests(unittest.TestCase):
    def setUp(self):
        self.one = 'https://one.example'
        self.two = 'https://two.example'
        self.env = {'WP_SITE': self.one, 'OTHER_WP_SITE': self.two + '/',
                    'WP_USER': 'a', 'OTHER_WP_USER': 'b',
                    'WP_APP_PASSWORD': 'first', 'OTHER_WP_APP_PASSWORD': 'second'}

    def denied(self, func, *args):
        with contextlib.redirect_stdout(io.StringIO()), self.assertRaises(SystemExit):
            func(*args)

    def test_selection(self):
        self.assertEqual(profiles.select(self.one, self.env)[0], '')
        _, selected = profiles.select(self.two, self.env)
        self.assertEqual(selected['WP_USER'], 'b')
        self.assertEqual(selected['WP_APP_PASSWORD'], 'second')
        self.denied(profiles.select, self.two, dict(self.env, OTHER_WP_USER=''))
        self.denied(profiles.select, self.two, dict(self.env, WP_SITE=self.two))
        self.denied(profiles.select, self.two + '.invalid', self.env)
        self.denied(profiles.select, self.one + '/path', self.env)

    def test_state_separation(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            with patch.object(profiles.state, 'find_page', return_value=None):
                profiles.initialize(folder, self.two)
            profiles.bind(folder, self.two, True)
            self.denied(profiles.bind, folder, self.one, False)
            self.denied(profiles.bind, folder, self.one, True)
            with patch.dict('os.environ', self.env), patch.object(profiles.state, 'call') as remote:
                self.denied(profiles.state.push, tmp)
                remote.assert_not_called()
            (folder / profiles.AUTH).write_text(json.dumps({'site': self.one + '/'}))
            self.denied(profiles.bind, folder, self.two, True)

    def test_cross_site_query(self):
        self.denied(profiles.search, None, self.one, False, self.env, ['kit', 'queries', self.two + '/'])

    def test_rewrite_checks(self):
        # 配布版のリライトの確かめも、ほかのサイトの URL では動かさない
        for op in ('rewrite_check', 'title_check', 'boost_check'):
            self.denied(profiles.search, None, self.one, False, self.env, ['kit', op, self.two + '/a/', '5'])
            self.denied(profiles.search, None, self.one, False, self.env, ['kit', op, self.one + '/a/'])
        self.denied(profiles.search, None, self.one, False, self.env, ['kit', 'publish'])

    def test_rewrite_record_reaches_kit(self):
        # 確かめの記録は、wp_post.py update が読むキットの rewrite/work に戻る
        with tempfile.TemporaryDirectory() as tmp:
            kit, site = Path(tmp) / 'kit', Path(tmp) / 'site'
            (kit / 'wp_auto/scripts').mkdir(parents=True)
            (kit / 'wp_auto/scripts/gsc_fetch.py').write_text('')
            (site / 'wp_auto').mkdir(parents=True)
            (site / 'wp_auto/title_log.csv').write_text('h\n')

            def fake(cmd, **kw):
                reader = Path(cmd[4])
                self.assertTrue((reader / 'wp_auto/title_log.csv').is_file())
                work = reader / 'wp_auto/rewrite/work'
                work.mkdir(parents=True)
                (work / '5_gsc_check.json').write_text('{}')
                return profiles.subprocess.CompletedProcess(cmd, 0)
            with patch.object(profiles.subprocess, 'run', side_effect=fake):
                code = profiles.search(site, self.one, False, self.env, [str(kit), 'rewrite_check', self.one + '/a/', '5'])
            self.assertEqual(code, 0)
            self.assertTrue((kit / 'wp_auto/rewrite/work/5_gsc_check.json').is_file())


if __name__ == '__main__':
    unittest.main()
