import unittest
from unittest.mock import Mock
from gpt_regional import before_write


def sentence(i):
    return '<p>'+chr(0x5200+i)*23+'。</p>'


class Gate(unittest.TestCase):
    def setUp(self):
        self.wp = Mock()
        self.body = ''.join(map(sentence,range(20)))
        self.post = dict(id=8,status='draft',content=dict(raw=self.body))
        self.wp.req.return_value = self.post
        self.ref = dict(id=9,content=dict(raw=self.body[:len(sentence(0))*3]))
        self.wp.all.return_value = [self.post,self.ref]

    def test_exact_boundary(self):
        for status in ('publish','future'):
            with self.assertRaisesRegex(SystemExit,'3/20'):
                before_write(self.wp,'/posts/8',dict(status=status))
        self.post['status']='publish'
        with self.assertRaisesRegex(SystemExit,'3/20'):
            before_write(self.wp,'/posts/8',dict(content=self.body))
        self.wp.all.return_value=[self.ref]
        with self.assertRaisesRegex(SystemExit,'3/20'):
            before_write(self.wp,'/posts',dict(status='draft',content=self.body))

    def test_self_and_duplicate_matches(self):
        self.ref['content']['raw']=sentence(0)+sentence(1)
        self.wp.all.return_value.append(dict(self.ref,id=10))
        before_write(self.wp,'/posts/8',dict(status='publish'))

    def test_incomplete(self):
        for pages in [([],[]),([self.post],[]),([self.post],[self.post]),TimeoutError()]:
            self.wp.all.side_effect=pages
            with self.assertRaisesRegex(SystemExit,'SIMILARITY_NG'):
                before_write(self.wp,'/posts/8',dict(status='publish'))
