"""Repeatable local API benchmark; no real student data."""
import csv, tempfile, time, statistics, platform, sys, json, math
from pathlib import Path
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from fastapi.testclient import TestClient
from app.db import Base,get_db
from app.main import app
from app.models import User,Listing

def run():
    rows=[]
    with tempfile.TemporaryDirectory() as tmp:
        for n in (100,500,1000):
            engine=create_engine(f'sqlite:///{tmp}/catalog{n}.db',connect_args={'check_same_thread':False})
            Base.metadata.create_all(engine)
            Session=sessionmaker(bind=engine)
            with Session.begin() as db:
                db.add_all([User(student_id=f'SYN{i:04}',display_name=f'Demo {i}',dorm='Demo dorm',password_hash='not-a-login') for i in range(20)])
                db.flush()
                db.add_all([Listing(seller_id=i%20+1,mode='rent' if i%2 else 'sale',title=f'{"Air fryer" if i%2 else "Bicycle"} {i}',description='Synthetic item',category='Kitchen' if i%2 else 'Transport',condition='good' if i%3 else 'used',dorm='Demo dorm',status='sold' if i%10==0 else 'active',price_cents=500+i%100*100) for i in range(n)])
            def override():
                with Session() as db: yield db
            app.dependency_overrides[get_db]=override
            try:
                with TestClient(app) as c:
                    for label,params in [('Browse',{}),('Keyword',{'q':'Bicycle'}),('Combined filters',{'mode':'rent','category':'Kitchen','condition':'good','min_price':500,'max_price':5000,'sort':'price_low'})]:
                        for j in range(55):
                            t=time.perf_counter(); r=c.get('/api/listings',params=params); elapsed=(time.perf_counter()-t)*1000
                            assert r.status_code==200
                            data=r.json(); assert data and len(data)<=40 and all(x['status']=='active' for x in data)
                            if label=='Keyword': assert all('Bicycle' in x['title'] for x in data)
                            if label=='Combined filters':
                                assert all(x['mode']=='rent' and x['category']=='Kitchen' and x['condition']=='good' and 500<=x['price_cents']<=5000 for x in data)
                                assert [x['price_cents'] for x in data]==sorted(x['price_cents'] for x in data)
                            if j>=5: rows.append((n,label,j-4,elapsed,len(data)))
            finally:
                app.dependency_overrides.clear(); engine.dispose()
    with open('benchmark_raw.csv','w',newline='') as f:
        w=csv.writer(f);w.writerow(['listings','query','trial','ms','returned']);w.writerows(rows)
    summary=[]
    for n in (100,500,1000):
        for label in ('Browse','Keyword','Combined filters'):
            v=sorted(r[3] for r in rows if r[:2]==(n,label)); summary.append(dict(listings=n,query=label,median=round(statistics.median(v),2),p95=round(v[math.ceil(.95*len(v))-1],2),maximum=round(max(v),2)))
    print(json.dumps({'python':sys.version,'platform':platform.platform(),'results':summary},indent=2))
if __name__=='__main__':run()
