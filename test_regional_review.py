import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from gpt_local_tail import fingerprint, tail
from gpt_prose import check_regional_review

class ReviewOrder(unittest.TestCase):
    def test_review(self):
        html = ('<iframe src="https://www.google.com/maps/embed/v1/search"></iframe>'
                '<h2>Comparison</h2><p>First difference</p><p>Second difference</p>')
        with tempfile.TemporaryDirectory() as d, patch.dict(os.environ, {}, clear=True):
            check_regional_review('<p>General article</p>')
            with self.assertRaises(SystemExit):
                check_regional_review(html)
            req, res = Path(d)/'request', Path(d)/'response'
            os.environ.update(ICHIGYO_TAIL_REQUEST=str(req), ICHIGYO_TAIL_RESPONSE=str(res))
            req.write_text(json.dumps({'after':'Comparison','比較先':[{'id':1}],
                                       'digest':fingerprint(tail(html,'Comparison'))}))
            result = dict(ids=[1], evidence=['First difference','Second difference'],
                          findings=['Distinct schedules'], decision='FAIL')
            res.write_text(json.dumps(result))
            with self.assertRaises(SystemExit):
                check_regional_review(html)
            result['decision'] = 'PASS'
            res.write_text(json.dumps(result))
            check_regional_review(html.replace('First','<strong>First</strong>'))
            with self.assertRaises(SystemExit):
                check_regional_review(html+'<p>Another sentence</p>')
