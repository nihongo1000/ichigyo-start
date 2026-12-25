from test_gpt_replacement import Replacement
from gpt_duplicate import distinct, filter_hits
import json
from pathlib import Path
import os

class Scope(Replacement):
    def test_scope(self):
        for a,b in [('子供','大人'),('例文','渡し方'),('渡し方','花以外のおすすめプレゼント')]:
            self.assertTrue(distinct(a,b))
        for a,b in [('キッズ','子供'),('全年齢','大人'),('教室','子供教室'),('渡し方','渡し方とメッセージ'),('おすすめ','例文')]:
            self.assertFalse(distinct(a,b))
        self.assertTrue(distinct('教室一覧','子供教室',replacement=True))

    def test_only_registered_drafts(self):
        f=Path(os.environ['ICHIGYO_STATE_DIR'])/'wp_auto'/'legacy_drafts.json'
        f.write_text(json.dumps(dict(exclude_from_edit_and_publish=[8])))
        hits=[dict(id=8,status='draft'),dict(id=8,status='publish'),dict(id=9,status='draft')]
        self.assertEqual(filter_hits(hits,'https://example.org','example'),hits[1:])
        self.assertRaises(SystemExit,filter_hits,hits,'https://wrong.invalid','example')
        self.assertRaises(SystemExit,filter_hits,None,'https://example.org','example')
