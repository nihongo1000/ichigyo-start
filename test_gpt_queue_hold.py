import csv
import tempfile
import unittest
from datetime import datetime
from pathlib import Path

from gpt_queue_failure import drop_held, held_row, hold_article


def rows(path):
    with path.open(encoding='utf-8') as file:
        return list(csv.reader(file))


class HoldTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.state = Path(self.dir.name)
        (self.state / 'wp_auto').mkdir()
        self.queue = self.state / 'wp_auto' / 'keywords_queue.csv'
        self.queue.write_text('キーワード,メモ\nA語,\nB語,\n', encoding='utf-8')
        self.article = self.state / 'final.html'
        self.article.write_text('<p>本文です。</p>', encoding='utf-8')
        self.now = datetime(2026, 12, 27, 17, 0)

    def tearDown(self):
        self.dir.cleanup()

    def test_first_failure_is_held_and_keyword_stays_first(self):
        outcome, _, _ = hold_article(self.state, 'A語', 'r1', '文末12%超', self.article, '文章検査', now=self.now)
        self.assertEqual(outcome, 'HELD')
        self.assertEqual(rows(self.queue)[1][0], 'A語')
        row = held_row(self.state, 'A語')
        self.assertEqual(row[3], '文章検査')
        self.assertTrue((self.state / 'wp_auto' / 'held_articles' / row[2]).read_text(encoding='utf-8'))

    def test_second_failure_drops_hold_and_defers(self):
        hold_article(self.state, 'A語', 'r1', '文末12%超', self.article, '文章検査', now=self.now)
        outcome, count, _ = hold_article(self.state, 'A語', 'r2', '文末12%超', self.article, '文章検査', now=self.now)
        self.assertEqual((outcome, count), ('DEFERRED', 1))
        self.assertIsNone(held_row(self.state, 'A語'))
        self.assertEqual([r[0] for r in rows(self.queue)[1:]], ['B語', 'A語'])

    def test_done_removes_hold(self):
        hold_article(self.state, 'A語', 'r1', '採点', self.article, '独立採点', now=self.now)
        self.assertTrue(drop_held(self.state, 'A語'))
        self.assertIsNone(held_row(self.state, 'A語'))


if __name__ == '__main__':
    unittest.main()
