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


if __name__ == '__main__':
    unittest.main()
