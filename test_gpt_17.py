import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import gpt_17 as g


class Gate(unittest.TestCase):
    def test_target_and_readback(self):
        target = dict(id=5, url='https://example.org/p', modified='a')
        post = dict(id=5, link=target['url'], status='publish', modified_gmt='a',
                    content={'raw':'new'}, excerpt={'raw':'desc'})
        data = dict(content='new', excerpt='desc', featured_media=9)
        with patch.object(g, 'description', return_value='desc'), tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            (folder/'gpt17.json').write_text(json.dumps(dict(
                target=target, hash=g.body_hash('new'), excerpt='desc')))
            g.before(target, folder, data)
            for bad in (dict(content='stale'),dict(excerpt='old'),dict(featured_media=0)):
                self.assertRaises(SystemExit,g.before,target,folder,dict(data,**bad))
            for saved in (False,True):
                g.validate_excerpt(5,target,post,data,saved)
                self.assertRaises(SystemExit,g.validate_excerpt,6,target,post,data,saved)
            self.assertRaises(SystemExit,g.validate_excerpt,5,target,
                              dict(post, excerpt={'raw':'old'}),data,True)

    def test_bad_record(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            (folder/'画像-invalid.request.json').write_text('{}')
            with self.assertRaises(SystemExit):
                list(g.records(folder,'画像'))

    def test_missing_research(self):
        with self.assertRaises(SystemExit):
            g.check_log('ICHIGYO_RUN OK calls=0 dry_run=True keyword=test','test')
