import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch, Mock
from gpt_local_tail import fingerprint, tail, check_overlap
from gpt_prose import check_regional_review
from gpt_regional import layout, before_write

PHOTO = '<!-- wp:image {"id":1} --><figure><a href="https://example.org"><img src="shot_1.jpg"/></a></figure><!-- /wp:image -->'
P = '<!-- wp:paragraph --><p>この会場は月曜のみ開きます。</p><!-- /wp:paragraph -->'
END = '<!-- wp:heading --><h2>Comparison</h2><!-- /wp:heading --><p>First difference</p><p>Second difference</p>'


def sample(rank):
    name = '1位：A' if rank else 'A'
    header = '<th></th><th>詳細</th>' if rank else '<th>項目</th><th>内容</th>'
    return (f'<!-- wp:heading --><h3>{name}</h3><!-- /wp:heading -->'+PHOTO+
            '<!-- wp:table --><table><tr>'+header+'</tr><tr><td>1</td></tr></table><!-- /wp:table -->'+P+
            '<iframe src="https://example.org/maps/embed/v1/'+('search' if rank else 'place')+'"></iframe>'+END)


class ReviewOrder(unittest.TestCase):
    def test_layout(self):
        for rank in (True,False):
            html = sample(rank)
            self.assertEqual(layout(html,1),1)
            for bad in (html.replace(PHOTO,''),html.replace(PHOTO,P+PHOTO),
                        html.replace(PHOTO,PHOTO+P), html.replace(P,''), html.replace(PHOTO,PHOTO*2)):
                with self.assertRaises(SystemExit):
                    layout(bad)
            with self.assertRaises(ValueError):
                tail(html+'<h2>FAQ</h2>','FAQ')

    def test_overlap(self):
        text = 'この会場で初めて参加するときには事前に受付で希望する曜日と参加経験を申告しましょう。曜日が確定したら毎週の予定を家族と共有しておきましょう。'
        with self.assertRaises(ValueError):
            check_overlap([('p','青市'+text)], [dict(id=1,content=[('p','赤市'+text)])])

    def test_review(self):
        html = sample(False)
        with tempfile.TemporaryDirectory() as d, patch.dict(os.environ, {}, clear=True):
            check_regional_review('<p>General article</p>')
            with self.assertRaises(SystemExit):
                check_regional_review(html)
            req, res = Path(d)/'request', Path(d)/'response'
            os.environ.update(ICHIGYO_TAIL_REQUEST=str(req), ICHIGYO_TAIL_RESPONSE=str(res))
            candidate = tail(html)
            digest = fingerprint(candidate)
            req.write_text(json.dumps(dict(after='Comparison', 比較先=[dict(id=1,content=[['p','Other']])],
                                           published_count=1, 候補=candidate, digest=digest,
                                           site='https://example.org',category=2,exclude=None)))
            result = dict(ids=[1], digest=digest, evidence=['First difference','Second difference'],
                          findings=['Distinct schedules'], decision='FAIL')
            res.write_text(json.dumps(result))
            with self.assertRaises(SystemExit):
                check_regional_review(html)
            result['decision'] = 'PASS'
            res.write_text(json.dumps(result))
            check_regional_review(html.replace('First','<strong>First</strong>'))
            with self.assertRaises(SystemExit):
                check_regional_review(html+'<p>Another sentence</p>')
            wp = Mock(base='https://example.org/wp-json/wp/v2')
            wp.req.return_value = dict(id=5,status='draft',categories=[2],content=dict(raw=html))
            wp.all.return_value = [wp.req.return_value,dict(id=7,content=dict(raw='<p>時計の文字盤を覆うガラスを新しく交換しました。</p>'))]
            with patch('gpt_local_tail.fetch_posts',return_value=[]), patch('gpt_prose.analyze',return_value=Mock(passed=True)):
                with self.assertRaisesRegex(SystemExit,'比較先'):
                    before_write(wp,'/posts/5',dict(status='publish'))
            wp.req.return_value['content']['raw'] = html.replace(PHOTO,P+PHOTO)
            with self.assertRaisesRegex(SystemExit,'CAPTURE_TABLE_NG'):
                before_write(wp,'/posts/5',dict(status='publish'))

class LegacyComparison(unittest.TestCase):
    def test_all_reference_sections_only(self):
        from gpt_local_tail import reference_tail
        old = sample(False).replace(END, '<h3>B</h3><p>Second class</p>'+END)
        with self.assertRaises(ValueError):
            tail(old)
        rows = reference_tail(old)
        self.assertIn(('p','Second class'), rows)
        self.assertEqual(rows[-1], ('p','Second difference'))
        self.assertEqual(reference_tail(sample(False)), tail(sample(False)))
        with self.assertRaises(ValueError):
            reference_tail('<h2>Comparison</h2>')
