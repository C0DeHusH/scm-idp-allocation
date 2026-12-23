from test_monitor import a,t,b,w,io
from openpyxl import load_workbook
assert a.get('/plan').status_code==200
assert b.get('/plan').status_code==403
assert w.get('/sheet').status_code==403
x=a.get('/sheet').data
r=a.post('/plan',data=dict(token=t,week='2026-12-23',days=30,A=30,B=30,C=30,reserve=1,file=(io.BytesIO(x),'a.xlsx')))
assert '?id=' in r.location,r.location
assert a.get(r.location).status_code==200
def report():
    return list(load_workbook(io.BytesIO(a.get(r.location+'&export=1').data)).active.values)
assert [row[11] for row in report()[1:]]==[5,0]
d={'token':t,'ref':r.location.split('=')[1],'0':5,'1':1,'reason':'test'}
assert '/plan' in a.post('/release',data=d).location
d['0']=4
assert '/weekly' in a.post('/release',data=d).location
assert a.post('/release',data=d).status_code==409
assert report()[1][12]==4
path='/weekly?week=2026-12-21'
assert b'MUTI TUPI' in a.get(path).data and b'MUTI TUPI' not in b.get(path).data
assert b'MUTI BANGA' in b.get(path).data
print('Weekly checks passed')
from test_monitor import v
from app import app,query,db
with app.app_context():
    i=query('SELECT id FROM units WHERE ref=?',d['ref']).fetchone()['id']
for rev in (0,1):
    assert w.post('/update',data=dict(token=v,id=i,rev=rev,status='Delivered',note=str(rev))).status_code==302
with app.app_context():
    query("UPDATE history SET stamp='2026-12-28 09:00:00' WHERE unit=? AND rev=1",i)
    query("UPDATE history SET stamp='2026-12-29 09:00:00' WHERE unit=? AND rev=2",i)
    db().commit()
assert sum(r[4] for r in list(load_workbook(io.BytesIO(a.get(path+'&export=1').data)).active.values)[1:] if r[1]=="ACCESS 125")==1
print('Delivery deadline check passed')
