import os,tempfile,unittest,secrets
from datetime import datetime
from unittest.mock import patch
tmp=tempfile.TemporaryDirectory()
pw=secrets.token_urlsafe(20)
os.environ.update(DB_PATH=tmp.name+'/test.db',LOCAL='1',SECRET_KEY=secrets.token_hex(),ADMIN_PASSWORD=pw)
import app
app.app.testing=True
def login(name):
    c=app.app.test_client()
    c.get('/login')
    with c.session_transaction() as s:t=s['csrf']
    assert c.post('/login',data=dict(name=name,password=pw,csrf=t)).status_code==302
    assert c.get("/").status_code==200
    return c
def post(c,action,**data):
    with c.session_transaction() as s:data.update(csrf=s['csrf'],token=secrets.token_hex(),action=action)
    return c.post('/update',data=data,follow_redirects=True)
class Workflow(unittest.TestCase):
    @patch('app.now')
    def test_workflow(self,clock):
        clock.return_value=datetime.fromisoformat('2026-12-21T12:00:00+08:00')
        a=login('admin')
        for b in ['North','South']:
            self.assertIn(b'Saved successfully',post(a,'Plan',model='Model'+b,branch=b,source='GW',units=10,brand='',note='').data)
        for name,role in [('north','Branch'),('wh','Logistics')]:
            self.assertIn(b'Saved successfully',post(a,'Account',name=name,password=pw,role=role,branch='North').data)
        b=login('north')
        w=login('wh')
        self.assertNotIn(b'ModelSouth',b.get('/?branch=South').data)
        self.assertIn(b'ModelNorth',b.get('/').data)
        self.assertEqual(post(b,'Dispatch').status_code,403)
        self.assertEqual(post(w,'Cancel').status_code,403)
        self.assertEqual(post(a,'Delivered').status_code,403)
        self.assertEqual(a.post('/update').status_code,403)
        def move(c,k,v,n):
            return b'Saved successfully' in post(c,k,id=1,version=v,units=n,ref='STS01').data
        self.assertTrue(move(w,'Dispatch',1,4))
        self.assertFalse(move(w,'Dispatch',1,4))
        self.assertFalse(move(w,'Delivered',3,5))
        self.assertFalse(move(a,'Cancel',3,7))
        self.assertTrue(move(a,'Cancel',3,1))
        clock.return_value=datetime.fromisoformat('2026-12-28T12:00:00+08:00')
        self.assertIn(b'Opening<b>5</b>',b.get('/').data)
        self.assertTrue(move(w,'Delivered',4,3))
        self.assertIn(b'In transit<b>1</b>',b.get('/').data)
        self.assertIn(b'In transit<b>4</b>',b.get('/?week=2026-12-21').data)
        post(a,'Disable',name='north')
        self.assertEqual(b.get('/').status_code,302)
