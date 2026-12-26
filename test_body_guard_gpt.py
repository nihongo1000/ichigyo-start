"""本文の関所（gpt_regional.guard_body）の試し。部品（wp_auto/scripts）を開けた場所を ICHIGYO_KIT_SCRIPTS に入れて動かす。"""
import os
import sys
import unittest

KIT = os.environ.get('ICHIGYO_KIT_SCRIPTS')

ORIG = ('<!-- wp:loos/balloon {"balloonID":"1"} --><div class="swell-block-balloon"><p>準備は？</p></div><!-- /wp:loos/balloon -->\n'
        '<!-- wp:list --><ul class="wp-block-list"><!-- wp:list-item --><li>名刺</li><!-- /wp:list-item --></ul><!-- /wp:list -->\n'
        '<!-- wp:html --><iframe src="https://www.google.com/maps/embed/v1/place?key={{MAPS_KEY}}&amp;q=x"></iframe><!-- /wp:html -->')


@unittest.skipUnless(KIT, 'ICHIGYO_KIT_SCRIPTS が無い')
class GuardBody(unittest.TestCase):
    def setUp(self):
        sys.path.insert(0, KIT)
        import body_guard
        import tempfile
        import pathlib
        body_guard.LOG = pathlib.Path(tempfile.mkdtemp()) / 'log.csv'
        from gpt_regional import guard_body
        self.g = guard_body
        self.cur = {'id': 5, 'status': 'publish', 'content': {'raw': ORIG}, 'title': {'raw': 't'}, 'link': 'https://ex.jp/5'}

    def test_lost(self):
        body = ORIG.split('\n', 1)[1]
        with self.assertRaisesRegex(SystemExit, '減った物'):
            self.g('/posts/5', {'content': body}, self.cur)

    def test_script(self):
        with self.assertRaisesRegex(SystemExit, '危ない物'):
            self.g('/posts/5', {'content': ORIG + '<script src="https://evil.example/x.js"></script>'}, self.cur)

    def test_publish_draft_with_frame(self):
        cur = dict(self.cur, status='draft', content={'raw': ORIG + '<iframe src="https://evil.example/f"></iframe>'})
        with self.assertRaisesRegex(SystemExit, '危ない物'):
            self.g('/posts/5', {'status': 'publish'}, cur)

    def test_ok(self):
        d = {'content': ORIG + '\n<!-- wp:paragraph --><p>足した段落。</p><!-- /wp:paragraph -->'}
        self.g('/posts/5', d, self.cur)
        self.assertIn('足した段落', d['content'])


if __name__ == '__main__':
    unittest.main()
