import os,tempfile,io,secrets
from pathlib import Path
from openpyxl import Workbook
tmp=tempfile.TemporaryDirectory()
os.environ.update(SECRET_KEY=secrets.token_hex(),DB_FILE=tmp.name+'/test.db',DATABASE_URL='',VERCEL='',HTTPS_ONLY='0')
from app import app,headers,query
app.testing=True
runner=app.test_cli_runner()
assert runner.invoke(args=['init']).exit_code==0
pw=secrets.token_hex()
def user(role):
    args=['account',role,role]+(['--branch','MUTI BANGA'] if role=='branch' else [])
    assert runner.invoke(args=args,input=pw+'\n'+pw+'\n').exit_code==0
    c=app.test_client()
    c.get('/login')
    with c.session_transaction() as s:t=s['token']
    assert c.post('/login',data=dict(username=role,password=pw,token=t)).status_code==302
    assert c.get('/').status_code==200
    with c.session_transaction() as s:return c,s['token']
a,t=user('admin')
w,v=user('warehouse')
b,u=user('branch')
def upload(branch,ref):
    book=Workbook()
    book.active.append(headers)
    for name in ['MUTI BANGA',branch]:book.active.append(['Raider',name,'A',2,''])
    f=io.BytesIO()
    book.save(f)
    f.seek(0)
    return a.post('/add',data=dict(token=t,day='2026-12-23',ref=ref,file=(f,'test.xlsx')),follow_redirects=True).text
assert 'No units added' in upload('UNKNOWN','A')
assert '4 units allocated' in upload('MUTI SAMAL','A')
assert 'already exists' in upload('MUTI SAMAL','A')
assert '1 unit allocated' in a.post('/add',data=dict(token=t,day='2026-12-23',ref='B',Branch='MUTI BANGA',Model='Honda',Quantity=1),follow_redirects=True).text
for c,k in [(b,u),(w,v)]:assert c.post('/add',data=dict(token=k)).status_code==403
for c,k in [(b,u),(a,t)]:assert c.post('/update',data=dict(token=k)).status_code==403
assert w.post('/update').status_code==403
data=dict(token=v,id=1,rev=0,status='Delivered',note='STS123')
assert 'updated.' in w.post('/update',data=data,follow_redirects=True).text
assert 'record changed' in w.post('/update',data=data,follow_redirects=True).text
page=b.get('/?branch=MUTI+SAMAL').text
assert 'MUTI SAMAL' not in page and '3 units ·' in page
assert '1 unit ·' in b.get('/?q=STS123&status=Delivered&from=2026-12-23').text
with app.app_context():assert query('SELECT count(*) FROM history').fetchone()[0]==1
print('Role, import, isolation, history and filter checks passed')
