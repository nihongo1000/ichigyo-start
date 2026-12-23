import os, tempfile, unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
import json
from gpt_map_preview import guard, binding

class Preview(unittest.TestCase):
    def test_gate(self):
        from PIL import Image
        with tempfile.TemporaryDirectory() as d, patch('places_fetch.maps_key',return_value='example-key'), patch('places_fetch.places_key',return_value='other'):
            f=Path(d)/'map.json'
            site='https://example.org'
            w=SimpleNamespace(base=site+'/wp-json/wp/v2')
            post=dict(id=8,status='draft')
            body='<iframe src="https://www.google.com/maps/embed/v1/search?key=example-key&amp;q=local&amp;language=ja"></iframe>'
            with patch.dict(os.environ, ICHIGYO_MAP_REVIEW=str(f)):
                guard(w,{},dict(status='draft'),body)
                for status in ('publish','future'):
                    with self.assertRaises(SystemExit):
                        guard(w,post,dict(status=status),body)
                Image.new('RGB',(12,12)).save(f.with_suffix('.png'))
                f.write_text(json.dumps(binding(site,8,body,'local',f.with_suffix('.png'),['road','area','pin'])))
                self.assertNotIn('example-key',f.read_text())
                guard(w,post,dict(status='publish'),body)
                for pid,b in [(9,body),(8,body+'x')]:
                    with self.assertRaises(SystemExit):
                        guard(w,dict(id=pid,status='publish'),dict(content=b),b)
                f.with_suffix('.png').unlink()
                with self.assertRaises(SystemExit):
                    guard(w,post,dict(status='publish'),body)

class StaticMap(unittest.TestCase):
    def test_static_write(self):
        from gpt_regional import check_static_map
        body = '<iframe src="https://www.google.com/maps/embed/v1/search?key=example-key&amp;q=local&amp;language=ja"></iframe>'
        with patch.dict(os.environ, ICHIGYO_AREA_MAP_QUERY='local', MAPS_EMBED_KEY='example-key'):
            check_static_map(body)
            for invalid in ('', body*2, body.replace('local','wrong'), body.replace('example-key','{{MAPS_KEY}}'), body.replace('https:', 'http:')):
                with self.assertRaisesRegex(SystemExit, 'AREA_MAP_STATIC_NG'):
                    check_static_map(invalid)
