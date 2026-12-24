import json
import os
from pathlib import Path
from types import SimpleNamespace
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch, Mock
import gpt_replacement as mod


class Replacement(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        root = Path(self.temp.name)
        site = 'https://example.org'
        (root/'wp_auto').mkdir()
        (root/'wp_auto/site_profile.json').write_text(json.dumps({'site': site}))
        self.env = patch.dict(os.environ, WP_SITE=site, WP_USER='user',
                              WP_APP_PASSWORD='dummy', ICHIGYO_AI='gpt',
                              ICHIGYO_STATE_DIR=str(root), ICHIGYO_INTENT_DIR=str(root))
        self.env.start()
        self.addCleanup(self.env.stop)
        self.row = dict(id=7, link=site+'/post/', modified_gmt='today', status='publish')
        self.wp = SimpleNamespace(base=site+'/wp-json/wp/v2', req=Mock(return_value=self.row))
        self.original = Mock(return_value=[self.row])
        self.dup = SimpleNamespace(enabled=lambda: True, find_existing=self.original)
        def check(word):
            rows = self.dup.find_existing(site,'u','pw',word)
            return ('found' if rows else 'none', rows)
        self.dup.check = check
        modules = patch.dict('sys.modules', wp_post=SimpleNamespace(WP=lambda:self.wp), dup_guard=self.dup)
        modules.start()
        self.addCleanup(modules.stop)
        self.args = ['tool', '--keyword', 'test', '--replace-id', '7']

    def test_new(self):
        with mod.generation(self.args[:-2]):
            self.assertEqual(self.dup.check('test')[0], 'found')
        self.assertFalse(mod.marker().exists())

    def test_same(self):
        with mod.generation(self.args):
            self.assertIn('--dry-run', self.args)
            self.assertEqual(self.dup.check('test')[0], 'none')
        self.assertIs(self.dup.find_existing, self.original)
        mod.before(self.wp, '/posts/7', {'content':'new'})
        for path in ['/posts','/posts/8']:
            self.assertRaises(SystemExit, mod.before, self.wp, path, {})
        self.row['modified_gmt']='later'
        self.assertRaises(SystemExit, mod.before, self.wp, '/posts/7', {})

    def test_other(self):
        for status in ('draft','publish','pending','future','private'):
            self.original.return_value=[self.row,dict(self.row,id=8,status=status)]
            with self.assertRaises(SystemExit), mod.generation(self.args.copy()):
                self.fail()
            self.assertIs(self.dup.find_existing, self.original)

    def test_unavailable(self):
        self.original.return_value=None
        with self.assertRaises(SystemExit), mod.generation(self.args.copy()):
            self.fail()

    def test_wrong_target(self):
        for change in (dict(status='draft'),dict(id=9),dict(link='https://other.invalid/')):
            self.wp.req.return_value=dict(self.row,**change)
            with self.assertRaises(SystemExit), mod.generation(self.args.copy()):
                self.fail()
