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
        # gift to the performer vs the performer's return gift
        self.assertTrue(distinct('バレエ発表会プレゼントの渡し方マナー','バレエ発表会のお返しは必要？友達へのお礼と渡し方',replacement=True))
        self.assertTrue(distinct('バレエ 発表会 お返し','発表会プレゼントの渡し方'))
        for a,b in [('プレゼントの渡し方','差し入れの渡し方'),('お返しの渡し方','内祝いの渡し方'),
                    ('プレゼントの渡し方','プレゼントとお返しの渡し方')]:
            self.assertFalse(distinct(a,b))

    def test_one_letter_place(self):
        rows=[dict(id=1,status='publish',title='柏市の大人バレエ教室5選'),
              dict(id=2,status='publish',title='横浜の大人バレエ教室おすすめ'),
              dict(id=3,status='draft',title='大人のバレエ教室の選び方')]
        self.assertEqual(filter_hits(rows,'https://example.org','柏 バレエ教室 大人'),rows[:1])

    def test_only_registered_drafts(self):
        f=Path(os.environ['ICHIGYO_STATE_DIR'])/'wp_auto'/'legacy_drafts.json'
        f.write_text(json.dumps(dict(exclude_from_edit_and_publish=[8])))
        hits=[dict(id=8,status='draft'),dict(id=8,status='publish'),dict(id=9,status='draft')]
        self.assertEqual(filter_hits(hits,'https://example.org','example'),hits[1:])
        self.assertRaises(SystemExit,filter_hits,hits,'https://wrong.invalid','example')
        self.assertRaises(SystemExit,filter_hits,None,'https://example.org','example')
