import unittest
from gpt_full_school import lesson_prices, trial_unavailable


class LessonFacts(unittest.TestCase):
    def test_negative(self):
        for text in ('なし', '見学不可', '体験制度はございません。', '通常の見学・体験制度なし', '体験もありません'):
            self.assertTrue(trial_unavailable(text), text)

    def test_positive(self):
        for text in ('無料', '2,000円', '予約なしで参加可', '見学不可、体験1,000円'):
            self.assertFalse(trial_unavailable(text), text)

    def test_single(self):
        self.assertEqual(lesson_prices('## 公式サイト（A）\n- 料金：通常１回１，４００円。翌月から1,500円 ｜ 出典\n## 公式サイト（B）\n- 料金：一般チケット1回3,000円。5回14,000円'), {'A':1400,'B':3000})

    def test_do_not_guess(self):
        for text in ('月4回10,000円', '体験1回500円', '11回20,000円', '1回2,000円〜', '単発1,000円、単発2,000円'):
            self.assertEqual(lesson_prices('## 公式サイト（A）\n- 料金：'+text), {})
