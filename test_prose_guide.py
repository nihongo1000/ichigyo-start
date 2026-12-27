import unittest

from gpt_prose import analyze, ending_limit


def article(endings):
    return '\n'.join(f'<p>練習{i}の場面では足の向きを{e}。</p>' for i, e in enumerate(endings))


class ProseGuideTest(unittest.TestCase):
    def test_guide_gives_exact_count_and_free_forms(self):
        body = ['確かめます'] * 6 + [f'そろえる時間{i}' for i in range(24)]
        report = analyze(article(body))
        self.assertFalse(report.passed)
        need = 6 - ending_limit(report.sentence_count)
        text = report.render()
        self.assertIn(f'ちょうど{need}文だけ別の形にする', text)
        self.assertIn('空きのある行き先', text)
        self.assertIn('上限に達した形（ここへは変えない）: 「ます」', text)
        self.assertIn('の3連続: 真ん中の', text)

    def test_no_guide_when_passing(self):
        body = ['確かめます', '確かめません', '確かめました', '確かめてください', '確かめますか',
                '確かめたいです', '確かめたかったでした', '確かめますね', 'そろえる時間']
        report = analyze(article(body))
        self.assertTrue(report.passed, report.render())
        self.assertNotIn('直し方の案内', report.render())


if __name__ == '__main__':
    unittest.main()
