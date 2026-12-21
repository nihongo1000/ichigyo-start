import unittest
from unittest.mock import patch
import ichigyo_state as state


class StateRoutes(unittest.TestCase):
    def test_no_article_writes(self):
        with patch.object(state, 'site') as site:
            for method in ('POST', 'PUT', 'PATCH', 'DELETE'):
                for path in ('posts', 'posts/7', 'pages/1/../posts/7'):
                    with self.assertRaises(SystemExit):
                        state.call(method, path, {'content': 'x'})
            with self.assertRaises(SystemExit):
                state.call('GET', 'posts/7', query={'_method': 'POST'})
            with self.assertRaises(SystemExit):
                state.call('POST', 'pages/7', {'content':'x'})
            site.assert_not_called()

    def test_private_record_transport(self):
        body = dict(title=state.TITLE, slug=state.SLUG, status='private', content=state.HEAD+' sha=fixture')
        with patch.object(state, 'site', return_value='https://example.org'), patch.object(state, 'auth', return_value=''), patch.object(state.OPENER, 'open') as send:
            send.return_value.__enter__.return_value.read.return_value=b'{}'
            for path in ('pages','pages/7'):
                self.assertEqual(state.call('POST',path,body),{})
            self.assertEqual(send.call_count,2)
