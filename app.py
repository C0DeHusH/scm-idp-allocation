from flask import Flask, request, session, redirect, render_template, abort, g, flash, send_file
from werkzeug.security import generate_password_hash, check_password_hash
from pathlib import Path
from datetime import datetime, timezone, timedelta
import json, os, sqlite3, secrets, click, io, zipfile, re
from openpyxl import Workbook, load_workbook

root=Path(__file__).parent
catalog=json.loads((root/'catalog.json').read_text())
states=['Allocated','Preparing','In transit','Delivered','On hold']
headers=['Model','Branch','CLASS','Quantity','Remarks']
app=Flask(__name__)
url=os.getenv('DATABASE_URL')
if os.getenv('VERCEL') and not url:
    raise RuntimeError('Set DATABASE_URL to persistent PostgreSQL')
app.config.update(SECRET_KEY=os.environ['SECRET_KEY'],MAX_CONTENT_LENGTH=5*1024**2,
    SESSION_COOKIE_SECURE=bool(os.getenv('VERCEL') or os.getenv('HTTPS_ONLY')=='1'),
    SESSION_COOKIE_SAMESITE='Lax',PERMANENT_SESSION_LIFETIME=timedelta(hours=8))

def db():
    if 'conn' not in g:
        if url:
            import psycopg
            from psycopg.rows import dict_row
            g.conn=psycopg.connect(url,row_factory=dict_row)
        else:
            g.conn=sqlite3.connect(os.getenv('DB_FILE',root/'monitor.sqlite'),timeout=15)
            g.conn.row_factory=sqlite3.Row
    return g.conn

def query(sql,*args):
    return db().execute(sql.replace('?','%s') if url else sql,args)

@app.teardown_appcontext
def close(error):
    if 'conn' in g: g.conn.close()

@app.cli.command('init')
def init():
    query("CREATE TABLE IF NOT EXISTS plans (ref TEXT PRIMARY KEY, owner TEXT, payload TEXT, released TEXT)")
    pk='SERIAL PRIMARY KEY' if url else 'INTEGER PRIMARY KEY'
    query('CREATE TABLE IF NOT EXISTS accounts (username TEXT PRIMARY KEY, password TEXT, role TEXT, branch TEXT, version TEXT)')
    query('CREATE TABLE IF NOT EXISTS batches (ref TEXT PRIMARY KEY, day TEXT, creator TEXT)')
    query(f'''CREATE TABLE IF NOT EXISTS units (id {pk}, ref TEXT, branch TEXT, model TEXT,
        grade TEXT, remarks TEXT, status TEXT, updated TEXT, actor TEXT, note TEXT, rev INTEGER DEFAULT 0)''')
    query('CREATE INDEX IF NOT EXISTS branch_idx ON units(branch)')
    query('CREATE TABLE IF NOT EXISTS history (unit INTEGER, rev INTEGER, status TEXT, actor TEXT, stamp TEXT, note TEXT, PRIMARY KEY(unit,rev))')
    db().commit()

@app.cli.command('account')
@click.argument('username')
@click.argument('role',type=click.Choice(['admin','warehouse','branch']))
@click.option('--branch',default='')
@click.password_option()
def account(username,role,branch,password):
    branch=branch.strip().upper()
    if len(password)<12 or (role=='branch' and branch not in catalog['branches']) or (role!='branch' and branch):
        raise click.ClickException('Check branch assignment and use at least 12 password characters.')
    query('''INSERT INTO accounts VALUES(?,?,?,?,?) ON CONFLICT(username) DO UPDATE SET
        password=excluded.password,role=excluded.role,branch=excluded.branch,version=excluded.version''',
        username.strip().lower(),generate_password_hash(password),role,branch,secrets.token_hex())
    db().commit()

@app.before_request
def auth():
    if request.endpoint=='static':return
    if 'token' not in session:session['token']=secrets.token_hex()
    if request.method=='POST' and request.form.get('token')!=session['token']:abort(403)
    if request.endpoint=='login':return
    g.user=query('SELECT * FROM accounts WHERE username=? AND version=?',session.get('user',''),session.get('version','')).fetchone()
    if not g.user:return redirect('/login')
    if request.endpoint in ('add','template','plan','sheet','release') and g.user['role']!='admin':abort(403)
    if request.endpoint=='update' and g.user['role']!='warehouse':abort(403)

@app.after_request
def secure(r):
    r.headers['Cache-Control']='no-store'
    r.headers['X-Frame-Options']='DENY'
    r.headers['Content-Security-Policy']="default-src 'self'; form-action 'self'; base-uri 'none'"
    return r

@app.route('/login',methods=['GET','POST'])
def login():
    if request.method=='POST':
        u=query('SELECT * FROM accounts WHERE username=?',request.form['username'].strip().lower()).fetchone()
        if u and check_password_hash(u['password'],request.form['password']):
            session.clear()
            session.update(user=u['username'],version=u['version'])
            session.permanent=True
            return redirect('/')
        flash('Check your username and password.')
    return render_template('login.html')

@app.post('/logout')
def logout():
    session.clear()
    return redirect('/login')

def now():
    return datetime.now(timezone(timedelta(hours=8))).strftime('%Y-%m-%d %H:%M:%S')

@app.get('/')
def home():
    args=request.args
    branch=g.user['branch'] or args.get('branch','')
    where=' WHERE 1=1'
    params=[]
    for col,val,op in [('branch',branch,'='),('status',args.get('status'),'='),('day',args.get('from'),'>='),('day',args.get('to'),'<=')]:
        if val:
            where+=f' AND {col} {op} ?'
            params.append(val)
    if args.get('q'):
        where+=' AND (upper(model) LIKE ? OR upper(u.ref) LIKE ? OR CAST(id AS TEXT)=? OR upper(note) LIKE ?)'
        term=args['q'].strip().upper()
        params.extend(['%'+term+'%']*2+[term.lstrip('#0') or '0','%'+term+'%'])
    base=' FROM units u JOIN batches b ON u.ref=b.ref'+where
    counts={r['status']:r['n'] for r in query('SELECT status,count(*) AS n'+base+' GROUP BY status',*params)}
    total=sum(counts.values())
    pages=max(1,(total+39)//40)
    page=min(pages,max(1,args.get('page',1,type=int)))
    rows=query('SELECT u.*,day'+base+' ORDER BY id DESC LIMIT 40 OFFSET ?',*params,(page-1)*40).fetchall()
    return render_template('home.html',rows=rows,states=states,total=total,counts=counts,
        page=page,pages=pages,branches=[branch] if g.user['branch'] else catalog['branches'],
        models=catalog['models'] if g.user['role']=='admin' else [],today=now()[:10])

@app.get('/template')
def template():
    w=Workbook()
    w.active.title='Delivery Allocation'
    w.active.append(headers)
    for k,width in zip('ABCDE',[32,30,16,14,40]):w.active.column_dimensions[k].width=width
    w.active.freeze_panes='A2'
    for name in catalog:
        sheet=w.create_sheet(name)
        sheet.column_dimensions['A'].width=38
        for value in catalog[name]:sheet.append([value])
    f=io.BytesIO()
    w.save(f)
    f.seek(0)
    return send_file(f,download_name='Allocation.xlsx',as_attachment=True)

def source():
    if 'file' not in request.files:
        yield [request.form.get(k,'') for k in headers]
        return
    f=request.files['file']
    try:
        with zipfile.ZipFile(f) as z:
            if sum(i.file_size for i in z.infolist())>25000000:raise ValueError()
        w=load_workbook(f,read_only=True)
        rows=w.worksheets[0].values
        if [str(x).strip().lower() for x in next(rows)[:5]]!=[x.lower() for x in headers]:raise ValueError()
        for i,row in enumerate(rows):
            if i>=10000:raise ValueError()
            yield row[:5]
    except Exception as e:
        raise ValueError('Use the five template columns on the first sheet, up to 10,000 rows.') from e

@app.post('/add')
def add():
    ref=request.form['ref'].strip().upper()
    day=request.form['day']
    data=[]
    try:
        datetime.strptime(day,'%Y-%m-%d')
        if not re.fullmatch('[A-Z0-9_./-]{1,50}',ref):raise ValueError('Use a batch reference with letters, numbers, dots, slashes, underscores or hyphens.')
        for i,row in enumerate(source(),2):
            model,branch,grade,qty,remarks=[str(v if v is not None else '').strip() for v in row]
            if not any([model,branch,grade,qty,remarks]):continue
            if not model or branch.upper() not in catalog['branches'] or not re.fullmatch('[0-9]{1,5}',qty) or not 1<=int(qty)<=10000-len(data) or max(map(len,[model,grade,remarks]))>500:
                raise ValueError(f'Row {i} rejected. Check model, registered branch, positive whole quantity, 500-character fields and 10,000-unit batch limit.')
            data.extend([(ref,branch.upper(),model.upper(),grade,remarks,states[0],now(),session['user'],'')]*int(qty))
        if not data:raise ValueError('No allocation rows found.')
        if not query('INSERT INTO batches VALUES(?,?,?) ON CONFLICT(ref) DO NOTHING',ref,day,session['user']).rowcount:
            raise ValueError('Batch reference already exists.')
        sql='INSERT INTO units(ref,branch,model,grade,remarks,status,updated,actor,note) VALUES(?,?,?,?,?,?,?,?,?)'
        db().cursor().executemany(sql.replace('?','%s') if url else sql,data)
        db().commit()
        flash(f"{ref} · {len(data)} unit{'' if len(data)==1 else 's'} allocated.")
    except ValueError as e:flash(str(e)+' No units added.')
    return redirect('/')

@app.post('/update')
def update():
    f=request.form
    stamp=now()
    if f['status'] not in states or len(f['note'])>500:abort(400)
    result=query('UPDATE units SET status=?, note=?, updated=?, actor=?, rev=rev+1 WHERE id=? AND rev=?',
        f['status'],f['note'],stamp,session['user'],int(f['id']),int(f['rev']))
    if result.rowcount:
        query('INSERT INTO history VALUES(?,?,?,?,?,?)',int(f['id']),int(f['rev'])+1,f['status'],session['user'],stamp,f['note'])
        db().commit()
        flash('Unit #'+f['id']+' updated.')
    else:flash('This record changed. Review the latest status before retrying.')
    return redirect('/?'+request.query_string.decode('ascii'))

from datetime import date
columns='Warehouse|Model|Branch|Class|Free stock|On hand|Incoming|Sales|Minimum|Priority'.split('|')

def monday(s):
    d=date.fromisoformat(s or now()[:10])
    return d-timedelta(days=d.weekday())

def workbook(tables,name):
    book=Workbook()
    book.remove(book.active)
    from openpyxl.styles import Font,PatternFill
    for title,rows in tables.items():
        ws=book.create_sheet(title)
        for row in rows:
            ws.append(row)
            for cell in ws[ws.max_row]:
                if cell.data_type=='f':cell.data_type='s'
        for c in ws[1]:
            c.font=Font(color='FFFFFF',bold=True)
            c.fill=PatternFill('solid',fgColor='102F54')
            ws.column_dimensions[c.column_letter].width=29
        ws.freeze_panes='A2'
        ws.auto_filter.ref=ws.dimensions
    out=io.BytesIO()
    book.save(out)
    out.seek(0)
    return send_file(out,download_name=name+'.xlsx',as_attachment=True)

@app.get('/sheet')
def sheet():
    return workbook({'Demand':[columns,['Greatwall','ACCESS 125','MUTI TUPI','A',6,0,1,6,1,1],
        ['Greatwall','ACCESS 125','MUTI BANGA','B',6,1,0,5,1,2]],
        'Branches':[['Branch']]+[[x] for x in catalog['branches']],
        'Models':[['Model']]+[[x] for x in catalog['models']]},'Weekly_input')

def calculate(rows,days,targets,reserve):
    pool={}
    seen=set()
    output=[]
    for n,row in enumerate(rows,2):
        if not any(x is not None for x in row):continue
        if n>1001 or len(row)!=10:raise ValueError('Use ten columns and up to 1,000 demand lines.')
        wh,m,b,c=[str(x or '').strip().upper() for x in row[:4]]
        key=(wh,m)
        if (not wh or len(wh)>60 or m not in catalog['models'] or b not in catalog['branches']
            or c not in targets or (m,b) in seen or any(type(x)!=int or not 0<=x<=1000000 for x in row[4:]) or not 1<=row[-1]<=9):
            raise ValueError(f'Row {n} — check catalog, class, whole quantities, priority and duplicate branch/model.')
        seen.add((m,b))
        stock,hand,incoming,sales,minimum,priority=row[4:]
        if pool.setdefault(key,stock)!=stock:raise ValueError(f'Row {n} — conflicting free stock for this warehouse and model.')
        need=max(0,max(minimum,(sales*targets[c]+days-1)//days)-hand-incoming)
        output.append([wh,m,b,c,*row[4:],need])
    if not output:raise ValueError('No demand lines.')
    output.sort(key=lambda r:(r[9],r[5]+r[6]>0,r[3],-r[10],r[2]))
    for r in output:
        k=tuple(r[:2])
        q=min(r[10],max(0,pool[k]-reserve))
        pool[k]-=q
        r.append(q)
    return output

@app.route('/plan',methods=['GET','POST'])
def plan():
    if request.method=='POST':
        try:
            f=request.form
            week=str(monday(f['week']))
            days,a,b,c,reserve=[int(f[x]) for x in ('days','A','B','C','reserve')]
            if not all(1<=x<=365 for x in (days,a,b,c)) or not 0<=reserve<=10000:raise ValueError('Check day and reserve limits.')
            file=request.files['file']
            with zipfile.ZipFile(file) as z:
                if sum(i.file_size for i in z.infolist())>25000000:raise ValueError('Workbook too large.')
            ws=load_workbook(file,read_only=True).worksheets[0]
            rows=ws.iter_rows(max_col=10,max_row=1002,values_only=True)
            if list(next(rows))!=columns:raise ValueError('Use the weekly input template.')
            lines=calculate(rows,days,dict(A=a,B=b,C=c),reserve)
            ref='WA-'+week+'-'+secrets.token_hex(4).upper()
            p=dict(week=week,lines=lines,reserve=reserve,settings=f'{days} sales days · A {a} / B {b} / C {c} days · Reserve {reserve}',created=now())
        except Exception as e:
            flash(str(e) if isinstance(e,ValueError) else 'Check the XLSX workbook and required fields.')
            return redirect('/plan')
        query('INSERT INTO plans VALUES(?,?,?,NULL)',ref,session['user'],json.dumps(p))
        db().commit()
        return redirect('/plan?id='+ref)
    rec=query('SELECT * FROM plans WHERE ref=?',request.args.get('id','')).fetchone()
    p=json.loads(rec['payload']) if rec else None
    if p and 'export' in request.args:
        return workbook({'Plan':[columns+['Need','Suggested','Released']]+[r[:12]+[r[12] if rec['released'] else None] for r in p['lines']],
            'Settings':[['Reference','Monday','Planner','Settings','Reason','Release time','Released by'],[rec['ref'],p['week'],rec['owner'],p['settings'],p.get('reason'),rec['released'],p.get('actor')]]},rec['ref'])
    return render_template('plan.html',p=p,rec=rec,week=monday(''),plans=query('SELECT ref,owner,released FROM plans ORDER BY ref DESC'),cols=columns)

@app.post('/release')
def release():
    f=request.form
    ref=f['ref']
    rec=query('SELECT * FROM plans WHERE ref=? AND released IS NULL',ref).fetchone()
    if not rec:abort(409)
    p=json.loads(rec['payload'])
    used={}
    units=[]
    stamp=now()
    actor=session['user']
    reason=f['reason'].strip()
    try:
        for i,r in enumerate(p['lines']):
            q=int(f[str(i)])
            k=tuple(r[:2])
            used[k]=used.get(k,0)+q
            if not 0<=q<=r[10] or used[k]>max(0,r[4]-p['reserve']) or len(units)+q>10000:
                raise ValueError('Check need, available stock, reserve and 10,000-unit limit.')
            if q!=r[11] and not reason:raise ValueError('Explain the adjustment before releasing.')
            r.append(q)
            units.extend([(ref,r[2],r[1],r[3],r[0],states[0],stamp,actor,'')]*q)
        if not units:raise ValueError('No units to release.')
    except ValueError as e:
        flash(str(e))
        return redirect('/plan?id='+ref)
    p.update(reason=reason,actor=actor)
    if not query('UPDATE plans SET released=?,payload=? WHERE ref=? AND released IS NULL',stamp,json.dumps(p),ref).rowcount:abort(409)
    if not query('INSERT INTO batches VALUES(?,?,?) ON CONFLICT(ref) DO NOTHING',ref,p['week'],actor).rowcount:abort(409)
    sql='INSERT INTO units(ref,branch,model,grade,remarks,status,updated,actor,note) VALUES(?,?,?,?,?,?,?,?,?)'
    db().cursor().executemany(sql.replace('?','%s') if url else sql,units)
    db().commit()
    flash(f'{ref} released · {len(units)} units')
    return redirect('/weekly?week='+p['week'])

@app.get('/weekly')
def weekly():
    start=monday(request.args.get('week'))
    end=start+timedelta(days=7)
    sql="""SELECT u.*,b.day,(SELECT MAX(stamp) FROM history h WHERE h.unit=u.id AND h.status='Delivered' AND NOT EXISTS (SELECT 1 FROM history prev WHERE prev.unit=h.unit AND prev.rev=h.rev-1 AND prev.status='Delivered')) delivered
    FROM units u JOIN batches b ON b.ref=u.ref WHERE b.day>=? AND b.day<?"""
    args=[str(start),str(end)]
    if g.user['role']=='branch':
        sql+=' AND u.branch=?'
        args.append(g.user['branch'])
    groups={}
    for r in query(sql+' ORDER BY branch,model',*args):
        line=groups.setdefault((r['branch'],r['model']),[0]*5)
        due=date.fromisoformat(r['day'])+timedelta(days=7)
        done=r['status']=='Delivered'
        line[0]+=1
        line[1]+=done
        line[2]+=int(bool(done and r['delivered'] and r['delivered'][:10]<=str(due)))
        line[3]+=not done and now()[:10]>str(due)
        line[4]+=r['status']=='On hold'
    labels=['Allocated','Delivered','Within 7 days','Overdue open','On hold']
    if 'export' in request.args:
        return workbook({'Results':[['Branch','Model']+labels]+[[*k,*v] for k,v in groups.items()]},'Results-'+str(start))
    totals=[sum(v[i] for v in groups.values()) for i in range(5)]
    return render_template('weekly.html',start=start,last=end-timedelta(days=1),groups=groups,labels=labels,totals=totals)
