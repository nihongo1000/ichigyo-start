from pathlib import Path
import unittest, tempfile, io, contextlib, os
from unittest.mock import patch, Mock
from gpt_prose import check_both

class JointChecks(unittest.TestCase):
    @patch.dict(os.environ,{'ICHIGYO_TAIL_REQUEST':'','ICHIGYO_TAIL_RESPONSE':''})
    def test_results(self):
        with tempfile.TemporaryDirectory() as d:
            f=Path(d)/'body.html'
            f.write_text('<p>本文です。</p>')
            for ok in [False,True]:
                for line,code in [('結果: FAIL 0件',0),('結果: FAIL 1件',0),('',0),('結果: FAIL 0件',1)]:
                    out=io.StringIO()
                    report=Mock(passed=ok)
                    report.render.return_value='PROSE_OK' if ok else 'PROSE_NG'
                    with patch('gpt_prose.analyze',return_value=report),patch('subprocess.run',return_value=Mock(stdout=line,returncode=code)) as proc,contextlib.redirect_stdout(out):
                        if ok and line=='結果: FAIL 0件' and not code:
                            self.assertEqual(check_both(f,d),line)
                        else:
                            with self.assertRaisesRegex(SystemExit,'PROSE_STYLE_NG'):
                                check_both(f,d)
                        proc.assert_called_once()
                        self.assertIn(report.render.return_value,out.getvalue())
                        self.assertIn(line,out.getvalue())
