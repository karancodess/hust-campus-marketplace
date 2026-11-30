import os,tempfile,time,json,statistics,math,concurrent.futures
from pathlib import Path
from sqlalchemy import create_mock_engine,update,select
from sqlalchemy.dialects import postgresql
from app.db import Base
from app.models import Listing,RentalBooking
from app.main import app
from fastapi.testclient import TestClient
import jwt
out=Path('extended_evidence');out.mkdir(exist_ok=True)
statements=[]
engine=create_mock_engine('postgresql://',lambda sql,*a,**k:statements.append(str(sql.compile(dialect=postgresql.dialect()))))
Base.metadata.create_all(engine)
statements.append(str(update(Listing).where(Listing.id==1,Listing.status=='active').values(version=Listing.version+1).compile(dialect=postgresql.dialect())))
statements.append(str(select(RentalBooking.id).where(RentalBooking.start_ts<200,RentalBooking.end_ts>100).compile(dialect=postgresql.dialect())))
(out/'postgresql_sql.txt').write_text('\n\n'.join(statements))
with TestClient(app) as c:
 def register(i): return c.post('/api/register',json=dict(student_id=f'AUDIT{i}',display_name=f'Demo {i}',dorm='Demo dorm',password='example-password-123')).json()
 a,b=register(1),register(2); h={'Authorization':'Bearer '+a['token']}; hb={'Authorization':'Bearer '+b['token']}
 base=dict(mode='sale',title='Synthetic bicycle',category='Transport',condition='good',price_cents=1000)
 r=c.post('/api/listings',json=base,headers=h); lid=r.json()['id']
 from app.db import SessionLocal
 from app.models import User
 with SessionLocal.begin() as db:
  db.add_all([Listing(dorm='Demo dorm',seller_id=a['user']['id'],**dict(base,title=f'Synthetic bicycle {i}')) for i in range(999)])
 checks=[]
 def check(name,r,expected): checks.append(dict(name=name,status=r.status_code,expected=expected,passed=r.status_code==expected))
 check('Anonymous listing creation',c.post('/api/listings',json=base),401)
 check('Invalid token',c.get('/api/me',headers={'Authorization':'Bearer invalid'}),401)
 check('Wrong password',c.post('/api/login',json={'student_id':'AUDIT1','password':'wrong'}),401)
 check('Unauthorized unlisting',c.delete(f'/api/listings/{lid}',headers=hb),403)
 check('Negative price',c.post('/api/listings',json=dict(base,price_cents=-1),headers=h),422)
 r=c.get('/api/listings',params={'q':"' OR 1=1 --"}); check('SQL-like search returns no records',r,200); checks[-1]['passed'] = r.status_code==200 and r.json()==[]
 check('Unsafe receipt URL accepted (expected rejection)',c.post('/api/listings',json=dict(base,receipt_url='javascript:void(0)'),headers=h),422)
 check('Known default signing key (expected rejection)',c.get('/api/me',headers={'Authorization':'Bearer '+jwt.encode({'sub':str(a['user']['id'])},'development-only-secret-change-before-deployment',algorithm='HS256')}),401)
 results=[]
 for workers in (1,5,10,20):
  def request(i):
   t=time.perf_counter();r=c.get('/api/listings',params={'q':'bicycle'});return (time.perf_counter()-t)*1000,r.status_code
  t=time.perf_counter()
  with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as pool: rows=list(pool.map(request,range(100)))
  duration=time.perf_counter()-t; v=sorted(x[0] for x in rows);results.append(dict(workers=workers,requests=100,success=sum(x[1]==200 for x in rows),median=round(statistics.median(v),2),p95=round(v[94],2),rps=round(100/duration,2)))
 (out/'results.json').write_text(json.dumps(dict(postgresql_compiled_statements=len(statements),security=checks,concurrency=results),indent=2))
 print((out/'results.json').read_text())
