"""Regression tests for transaction conflicts, upload privacy and authentication."""
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from datetime import datetime, timedelta
from io import BytesIO
from PIL import Image
from test_marketplace import slot


def race(*calls):
    barrier = Barrier(len(calls))
    def run(call):
        barrier.wait(timeout=10)
        return call().status_code
    with ThreadPoolExecutor(max_workers=len(calls)) as pool:
        return sorted(pool.map(run, calls))


def balance(client, person):
    return client.get('/api/me', headers=person['headers']).json()['balance_cents']


def reconciled(client, *people):
    for person in people:
        ledger = client.get('/api/wallet/ledger', headers=person['headers']).json()
        assert sum(row['amount_cents'] for row in ledger) == balance(client, person)


def test_parallel_wallet_debits(client, people, listing):
    a,b,buyer=people('OWNER001'),people('OWNER002'),people('BUYER001')
    x,y=listing(a,price=30000),listing(b,price=30000)
    assert race(*[lambda item=item:client.post(f'/api/listings/{item["id"]}/buy',headers=buyer['headers']) for item in (x,y)]) == [201,409]
    assert balance(client,buyer)==20000
    assert sum(balance(client,p) for p in (a,b,buyer))==150000
    reconciled(client,a,b,buyer)


def test_purchase_vs_accept_bid(client,people,listing):
    a,b,c=people('OWNER001'),people('BIDDER01'),people('BUYER001')
    path=f'/api/listings/{listing(a)["id"]}'
    assert client.post(path+'/bids',json={'amount_cents':10000},headers=b['headers']).status_code==201
    assert race(lambda:client.post(path+'/accept-bid',headers=a['headers']),lambda:client.post(path+'/buy',headers=c['headers']))==[201,409]
    assert sum(balance(client,p) for p in (a,b,c))==150000
    reconciled(client,a,b,c)


def test_parallel_equal_bids(client,people,listing):
    a,b,c=people('OWNER001'),people('BIDDER01'),people('BIDDER02')
    path=f'/api/listings/{listing(a)["id"]}/bids'
    assert race(*[lambda p=p:client.post(path,json={'amount_cents':10000},headers=p['headers']) for p in (b,c)])==[201,422]
    assert len(client.get(path).json())==1


def test_purchase_vs_unlist(client,people,listing):
    a,b=people('OWNER001'),people('BUYER001')
    path=f'/api/listings/{listing(a)["id"]}'
    codes=race(lambda:client.post(path+'/buy',headers=b['headers']),lambda:client.delete(path,headers=a['headers']))
    assert codes in ([200,409],[201,409])
    assert client.get(path).json()['status'] in ('sold','unlisted')
    reconciled(client,a,b)


def test_booking_vs_unlist(client,people,listing):
    a,b=people('OWNER001'),people('RENTER01')
    path=f'/api/listings/{listing(a,"rent",500,3000)["id"]}'
    codes=race(lambda:client.post(path+'/book',json=slot(),headers=b['headers']),lambda:client.delete(path,headers=a['headers']))
    assert codes in ([200,409],[201,409])
    assert (client.get(path).json()['status']=='active')==(codes==[201,409])
    reconciled(client,a,b)


def test_parallel_cancel_and_early_return(client,people,listing):
    a,b=people('OWNER001'),people('RENTER01')
    item=listing(a,'rent',500,3000)
    booking=client.post(f'/api/listings/{item["id"]}/book',json=slot(),headers=b['headers']).json()
    path=f'/api/bookings/{booking["id"]}'
    assert race(lambda:client.post(path+'/cancel',headers=b['headers']),lambda:client.post(path+'/return',headers=a['headers']))==[200,409]
    assert balance(client,b)==50000
    reconciled(client,a,b)


def test_parallel_return(client,people,listing,monkeypatch):
    from app import services
    a,b=people('OWNER001'),people('RENTER01')
    item=listing(a,'rent',500,3000)
    s=slot();booking=client.post(f'/api/listings/{item["id"]}/book',json=s,headers=b['headers']).json()
    class Later(datetime):
        @classmethod
        def now(cls,tz=None): return datetime.fromisoformat(s['end']).astimezone(tz)+timedelta(minutes=1)
    monkeypatch.setattr(services,'datetime',Later)
    path=f'/api/bookings/{booking["id"]}/return'
    assert race(*[lambda:client.post(path,headers=a['headers']) for _ in range(2)])==[200,409]
    assert balance(client,a)==51000 and balance(client,b)==49000
    reconciled(client,a,b)


def test_parallel_duplicate_registration(client):
    data={'student_id':'SAME001','display_name':'Same user','dorm':'Dorm 6','password':'example-password-123'}
    assert race(*[lambda:client.post('/api/register',json=data) for _ in range(2)])==[201,409]


def image_bytes():
    buf=BytesIO(); Image.new('RGB',(10,10)).save(buf,format='PNG'); return buf.getvalue()


def test_receipt_private_and_attachment_ownership(client,people):
    a,b=people('OWNER001'),people('OTHER001')
    r=client.post('/api/uploads?purpose=receipt',files={'file':('receipt.png',image_bytes(),'image/png')},headers=a['headers'])
    assert r.status_code==201
    url=r.json()['url']; assert url.startswith('/api/receipts/')
    assert client.get(url).status_code==401
    assert client.get(url,headers=b['headers']).status_code==404
    assert client.get(url,headers=a['headers']).status_code==200
    assert client.get('/uploads/'+url.split('/')[-1]).status_code==404
    payload={'mode':'sale','title':'Bicycle','category':'Transport','condition':'good','price_cents':19000,'receipt_url':url}
    assert client.post('/api/listings',json=payload,headers=b['headers']).status_code==422
    assert client.post('/api/listings',json=payload,headers=a['headers']).status_code==201
    assert client.post('/api/listings',json={**payload,'receipt_url':None,'image_url':url},headers=a['headers']).status_code==422


def test_photo_type_and_ownership(client,people):
    a,b=people('OWNER001'),people('OTHER001')
    assert client.post('/api/uploads',files={'file':('wrong.jpg',image_bytes(),'image/jpeg')},headers=a['headers']).status_code==422
    r=client.post('/api/uploads',files={'file':('photo.png',image_bytes(),'image/png')},headers=a['headers'])
    url=r.json()['url']; assert client.get(url).status_code==200
    payload={'mode':'sale','title':'Bicycle','category':'Transport','condition':'good','price_cents':19000,'image_url':url}
    assert client.post('/api/listings',json=payload,headers=b['headers']).status_code==422
    assert client.post('/api/listings',json=payload,headers=a['headers']).status_code==201
    assert client.post('/api/listings',json={**payload,'image_url':'/uploads/'+'0'*32+'.png'},headers=a['headers']).status_code==422


def test_login_limit_and_recovery(client,people,monkeypatch):
    from app import main
    people('OWNER001')
    for _ in range(5): assert client.post('/api/login',json={'student_id':'OWNER001','password':'wrong'}).status_code==401
    assert client.post('/api/login',json={'student_id':'OWNER001','password':'example-password-123'}).status_code==429
    original=main.monotonic
    monkeypatch.setattr(main,'monotonic',lambda:original()+61)
    assert client.post('/api/login',json={'student_id':'OWNER001','password':'example-password-123'}).status_code==200


def test_token_requires_expiry(client,people):
    import jwt
    from app.auth import SECRET_KEY
    a=people('OWNER001')
    token=jwt.encode({'sub':str(a['id'])},SECRET_KEY,algorithm='HS256')
    assert client.get('/api/me',headers={'Authorization':'Bearer '+token}).status_code==401


def test_seconds_not_truncated(client,people,listing):
    a,b=people('OWNER001'),people('RENTER01')
    s=slot(); s['start']=datetime.fromisoformat(s['start']).replace(second=20).isoformat();s['end']=datetime.fromisoformat(s['end']).replace(second=20).isoformat()
    assert client.post(f'/api/listings/{listing(a,"rent",500)["id"]}/book',json=s,headers=b['headers']).status_code==422


def test_forced_failure_rolls_back(client,people,listing,monkeypatch):
    from app import services
    from fastapi import HTTPException
    a,b=people('OWNER001'),people('BUYER001')
    path=f'/api/listings/{listing(a)["id"]}'
    def fail_credit(*args,**kwargs): raise HTTPException(409,'Synthetic failure after debit')
    monkeypatch.setattr(services,'credit',fail_credit)
    assert client.post(path+'/buy',headers=b['headers']).status_code==409
    assert client.get(path).json()['status']=='active'
    assert balance(client,a)==balance(client,b)==50000
    reconciled(client,a,b)
