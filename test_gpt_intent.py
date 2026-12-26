import json,os,tempfile,unittest
from pathlib import Path
from unittest.mock import Mock,patch
from contextlib import redirect_stdout
from io import StringIO
import gpt_intent as g
from gpt_regional import before_write

class Intent(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder=Path(tmp.name)
        self.site='https://test.invalid'
        self.body='<h2>Costs</h2><p>Entry costs <strong>five</strong> coins.</p>'
        self.raw=dict(site=self.site,id=8,keyword='a',searches=list('abcde'),
            rivals={self.site+'/'+str(i):'terms' for i in range(7)},
            gaps=['what fee'],related=['cost'],questions=[],suggest=[],secondary=[],gsc=[],
            empty=dict(questions='none',suggest='none',secondary='none',gsc='zero'),
            serp_status='checked',gsc_status='checked',gsc_evidence='report',serp_evidence='results')
        self.answers=dict.fromkeys(['what fee','cost'],dict(heading='Costs',quote='Entry costs five coins.'))
        self.cap=[dict(kind='web',ok=True,q=q,results=['result'],related=['cost']) for q in 'abcde']
        self.cap.extend(dict(kind=k,ok=True,q='a') for k in ('qa','suggest'))
        self.save('capture',self.cap)
        self.save('research',self.raw)
        self.save('answers',self.answers)
        with redirect_stdout(StringIO()) as s:
            g.validate(self.folder,self.site,8,self.body,False)
        self.save('review',dict(decision='PASS',digest=s.getvalue().strip(),
            checked=dict.fromkeys(self.answers,'ANSWERED'),findings='covers cost'))
    def save(self,key,data):
        (self.folder/(key+'.json')).write_text(json.dumps(data))
    def test_unmapped_capture(self):
        self.cap[1]['related'].append('missed')
        self.save('capture',self.cap)
        with self.assertRaisesRegex(SystemExit,'omitted'):
            g.validate(self.folder,self.site,8,self.body,False)
    def test_valid(self):
        g.validate(self.folder,self.site,8,self.body.replace('<strong>','').replace('</strong>',''))
    def test_id_site_or_stale_review(self):
        for s,i,b in [(self.site,9,self.body),(self.site+'x',8,self.body),(self.site,8,self.body+'more')]:
            with self.assertRaises(SystemExit):g.validate(self.folder,s,i,b)
    def test_no_answer(self):
        del self.answers['cost']
        self.save('answers',self.answers)
        with self.assertRaises(SystemExit):g.validate(self.folder,self.site,8,self.body,False)
    def test_wrong_section(self):
        with self.assertRaises(SystemExit):
            g.validate(self.folder,self.site,8,self.body.replace('<p>','<h3>Other</h3><p>'),False)
    def test_missing_source(self):
        for delta in [dict(searches=['a']*5),dict(related=[]),dict(gaps=[]),dict(rivals={}),dict(serp_status='unavailable')]:
            with self.assertRaises(SystemExit):g.inventory(dict(self.raw,**delta))
    def test_wp(self):
        wp=Mock(base=self.site+'/wp-json/wp/v2')
        wp.req.return_value=dict(id=8,status='draft',content=dict(raw=self.body))
        with patch('gpt_similarity.check'),patch('gpt_regional.guard_body'),patch.dict(os.environ,ICHIGYO_INTENT_DIR=str(self.folder)):
            before_write(wp,'/posts/8',{'status':'publish'})
            for path,data in [('/posts',dict(content=self.body)),('/posts/8',dict(content='new'))]:
                with self.assertRaisesRegex(SystemExit,'INTENT_NG'):before_write(wp,path,data)
