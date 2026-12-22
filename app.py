import os, sqlite3, secrets, time, json
from datetime import datetime,date,timedelta
from zoneinfo import ZoneInfo
from flask import Flask,request,session,g,abort,render_template,redirect,flash,url_for
from werkzeug.security import generate_password_hash,check_password_hash

app=Flask(__name__)
app.config.update(SECRET_KEY=os.environ['SECRET_KEY'],SESSION_COOKIE_SECURE=os.getenv('LOCAL')!='1',
 SESSION_COOKIE_SAMESITE='Lax',PERMANENT_SESSION_LIFETIME=timedelta(hours=8),MAX_CONTENT_LENGTH=2_000_000)
DB=os.getenv('DB_PATH','portal.db')
def connect():
    db=sqlite3.connect(DB,timeout=10)
    db.row_factory=sqlite3.Row
    db.execute('pragma foreign_keys=on')
    return db

def init():
    with connect() as db:
        db.executescript("""
        create table if not exists users(name text primary key,pw text,role text,branch text,version text);
        create table if not exists orders(id integer primary key,branch text,model text,source text,brand text,note text,origin text unique);
        create table if not exists events(id integer primary key,oid integer references orders,stamp text,kind text,n integer,ref text,actor text,token text unique);
        create index if not exists byorder on events(oid,id);
        create table if not exists attempts(name text,t real);
        """)
        db.execute('begin immediate')
        if not db.execute('select 1 from users').fetchone():
            pw=os.environ['ADMIN_PASSWORD']
            if len(pw)<14: raise RuntimeError('Use 14+ characters')
            db.execute("insert into users values('admin',?,'Admin','',?)",(generate_password_hash(pw),secrets.token_hex()))
init()
def now():
    return datetime.now(ZoneInfo('Asia/Manila'))
def text(k):
    return request.form.get(k,'').strip()
def require(ok):
    if not ok: raise ValueError('Check the fields, quantities and current balance.')
def number(n):
    require(str(n).isdigit() and 0<int(n)<=99999)
    return int(n)
@app.before_request
def start():
    if request.endpoint=='static':return
    g.db=connect()
    session.setdefault('csrf',secrets.token_hex())
    if request.method=='POST' and text('csrf')!=session['csrf']:abort(403)
    g.user=g.db.execute('select * from users where name=? and version=?',(session.get('name'),session.get('version'))).fetchone()
    if request.endpoint!='login' and not g.user:return redirect('/login')
@app.teardown_request
def end(error):
    if 'db' in g:g.db.close()
@app.after_request
def headers(r):
    r.headers.update({'Cache-Control':'no-store','X-Content-Type-Options':'nosniff','Content-Security-Policy':"default-src 'self'; frame-ancestors 'none'; form-action 'self'; base-uri 'none'"})
    return r
@app.route('/login',methods=['GET','POST'])
def login():
    if request.method=='POST':
        name=text('name').lower()
        db=g.db
        db.execute('delete from attempts where t<?',(time.time()-600,))
        count=db.execute('select count(*) from attempts where name=?',(name,)).fetchone()[0]
        if count>=8:abort(429)
        u=db.execute('select * from users where name=?',(name,)).fetchone()
        if u and check_password_hash(u['pw'],request.form['password']):
            db.execute('delete from attempts where name=?',(name,))
            db.commit()
            session.clear()
            session.update(name=name,version=u['version'])
            session.permanent=True
            return redirect('/')
        db.execute('insert into attempts values(?,?)',(name,time.time()))
        db.commit()
        flash('Sign-in failed. Check your credentials.')
    return render_template('index.html',login=True)
@app.post('/logout')
def logout():
    session.clear()
    return redirect('/login')

def record(oid,kind,n,ref,token,stamp=None):
    g.db.execute('insert into events(oid,stamp,kind,n,ref,actor,token) values(?,?,?,?,?,?,?)',
        (oid,stamp or now().isoformat(timespec='seconds'),kind,n,ref,g.user['name'],token))

def create(r,token,seed=False):
    fields=[str(r[k]).strip() for k in ('branch','model','source','brand','note')]
    require(all(fields[:3]) and max(map(len,fields))<=1000)
    oid=g.db.execute('insert into orders(branch,model,source,brand,note,origin) values(?,?,?,?,?,?)',
        fields+[r['key'] if seed else None]).lastrowid
    qty=number(r['units'])
    stamp='2026-12-21T00:00:00+08:00' if seed else None
    record(oid,'Plan',qty,'Snapshot • original plan '+r['date'] if seed else 'New allocation',token,stamp)
    if seed and r['sent']:
        n=number(r['sent'])
        require(n<=qty)
        record(oid,'Dispatch',n,str(r['ref'])+' • source delivery date '+r['delivery'],token+'s',stamp)

@app.post('/update')
def update():
    role=g.user['role']
    action=text('action')
    if action not in {'Admin':['Plan','Add','Cancel','Account','Disable','Import'],'Logistics':['Dispatch','Delivered','Delay','Preparing']}.get(role,[]):abort(403)
    db=g.db
    try:
        db.execute('begin immediate')
        token=text('token')
        require(token)
        if action=='Plan':create(request.form,token)
        elif action=='Import':
            require(not db.execute('select 1 from orders').fetchone())
            rows=json.load(request.files['file'])
            require(len(rows)==426 and sum(r['units'] for r in rows)==1068 and sum(r['sent'] for r in rows)==2)
            for i,r in enumerate(rows):create(r,token+str(i),True)
        elif action in ('Account','Disable'):
            name=text('name').lower()
            require(name and name!='admin' and len(name)<=80)
            if action=='Disable':
                db.execute('delete from users where name=?',(name,))
            else:
                branch=text('branch')
                role=text('role')
                pw=request.form['password']
                require(role in ('Branch','Logistics','Admin') and len(pw)>=14)
                if role=='Branch':
                    require(branch and db.execute('select 1 from orders where branch=?',(branch,)).fetchone())
                db.execute('insert into users values(?,?,?,?,?)',(name,generate_password_hash(pw),role,branch if role=='Branch' else '',secrets.token_hex()))
        else:
            oid=int(text('id'))
            events=db.execute('select * from events where oid=? order by id',(oid,)).fetchall()
            require(events and events[-1]['id']==int(text('version')) and text('ref'))
            n=0 if action in ('Delay','Preparing') else number(text('units'))
            openqty,road=balance(events)
            if action in ('Cancel','Dispatch'):require(n<=openqty)
            if action=='Delivered':require(n<=road)
            if not n:require(openqty+road>0)
            record(oid,action,n,text('ref')[:500],token)
        db.commit()
        flash('Saved successfully.')
    except (ValueError,KeyError,TypeError,sqlite3.IntegrityError):
        db.rollback()
        flash('No changes saved. Check for a duplicate, outdated line, invalid import or quantity above the balance.')
    return redirect(url_for('home',q=text('q'),branch=text('filter')))
def balance(events):
    total=lambda kind:sum(e['n'] for e in events if e['kind']==kind)
    return total('Plan')+total('Add')-total('Cancel')-total('Dispatch'),total('Dispatch')-total('Delivered')
@app.get('/')
def home():
    role=g.user['role']
    today=now().date()
    try:day=date.fromisoformat(request.args.get('week',''))
    except ValueError:day=today
    day=min(today,max(day,date(2000,1,1)))
    start=day-timedelta(days=day.weekday())
    end=start+timedelta(days=7)
    branch=g.user['branch'] if role=='Branch' else request.args.get('branch','')
    q=request.args.get('q','').strip()
    db=g.db
    branches=[r[0] for r in db.execute('select distinct branch from orders order by branch')] if role!='Branch' else []
    sql='select * from orders where branch=?' if role=='Branch' or branch else 'select * from orders'
    lines=[]
    for o in db.execute(sql+' order by id desc',(branch,) if branch or role=='Branch' else ()):
        ev=db.execute('select * from events where oid=? and stamp<? order by id',(o['id'],end.isoformat())).fetchall()
        if not ev:continue
        if q and q.lower() not in (' '.join(map(str,o))+' '+' '.join(e['ref'] for e in ev)).lower():continue
        earlier=[e for e in ev if e['stamp']<start.isoformat()]
        opening,transit=balance(earlier)
        week=ev[len(earlier):]
        if not week and not opening+transit:continue
        pending,road=balance(ev)
        count=lambda k:sum(e['n'] for e in week if e['kind']==k)
        last=ev[-1]
        status=('Delivered' if any(e['kind']=='Delivered' for e in ev) else 'Cancelled') if not pending+road else last['kind'] if last['kind'] in ('Delay','Preparing') else 'In transit' if road else 'Pending'
        lines.append((o,ev,status,[opening,count('Plan')+count('Add'),count('Cancel'),count('Dispatch'),pending,road,count('Delivered')]))
    return render_template('index.html',lines=lines,totals=[sum(l[3][i] for l in lines) for i in range(7)],role=role,
        branches=branches,branch=branch,q=q,start=start,end=end,current=end>today,uid=secrets.token_hex,
        users=db.execute('select name,role,branch from users order by name').fetchall() if role=='Admin' else [])
