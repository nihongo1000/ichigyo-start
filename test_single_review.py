import os, json, tempfile, unittest
from pathlib import Path
from unittest.mock import patch
from test_regional_review import sample, END, PHOTO
from gpt_regional import is_local


class SingleReview(unittest.TestCase):
    def test_single_capture(self):
        home = 'https://example.org/'
        url = home + 'official.jpg'
        image = PHOTO.replace('shot_1.jpg', url).replace('<figure>', '<figure class="ichigyo-official-shot">')
        article = (END + sample(False).split('<iframe')[0].replace(PHOTO, image)
                   + '料金や内容は変更されることがあるため、申し込み前に公式サイトをご確認ください。'
                   + '<a href="' + home + '">公式</a>' + END)
        with tempfile.TemporaryDirectory() as d, patch.dict(os.environ, {}, clear=True):
            self.assertTrue(is_local(article))
            rec, facts = Path(d)/'capture', Path(d)/'facts'
            facts.write_text('公式｜' + home)
            rec.write_text(json.dumps(dict(media_id=1, official_home=home, captured_url=home,
                url=url, visible_site_name='Example', visible_main_content='class')))
            os.environ.update(ICHIGYO_REVIEW_CAPTURE_RECORD=str(rec), ICHIGYO_REVIEW_FACTS=str(facts))
            self.assertFalse(is_local(article))
            for other in [article+image, article+sample(False), article+sample(True),
                          article.replace(url, 'other.jpg'), article.replace('<h3>A', '<h3>1位：A'),
                          article+'<iframe src="/maps/embed/v1/search"></iframe>']:
                self.assertTrue(is_local(other))
            with self.assertRaises(SystemExit):
                is_local(article.replace('項目','別項'))
