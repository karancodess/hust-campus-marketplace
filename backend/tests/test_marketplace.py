from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, time
from io import BytesIO
from zoneinfo import ZoneInfo
from PIL import Image

TZ=ZoneInfo("Asia/Shanghai")

def slot():
    day=(datetime.now(TZ)+timedelta(days=3)).date()
    return {"start":datetime.combine(day,time(10),tzinfo=TZ).isoformat(),
            "end":datetime.combine(day,time(12),tzinfo=TZ).isoformat(),
            "accept_rules": True}

def test_registration_login_and_private_account(client, people):
    a=people("STU0001")
    res=client.post("/api/login",json={"student_id":"STU0001","password":"example-password-123"})
    assert res.status_code==200
    assert res.json()["user"]["balance_cents"]==50000
    assert "password_hash" not in str(res.json())
    assert client.get("/api/me").status_code==401
    assert client.get("/api/me",headers=a["headers"]).status_code==200
    assert client.post("/api/login",json={"student_id":"STU0001","password":"wrong"}).status_code==401

def test_duplicate_registration_and_rejected_input(client, people):
    people("STU0001")
    res=client.post("/api/register",json={"student_id":"STU0001","display_name":"Same", "dorm":"Dorm 6", "password":"strongpass9"})
    assert res.status_code==409
    assert client.post("/api/register",json={"student_id":"a", "display_name":"A", "dorm":"6", "password":"short"}).status_code==422

def test_public_search_filters_only_active(client, people, listing):
    a=people("OWNER001")
    s=listing(a, price=15000)
    rental=listing(a,"rent",price=500,deposit=3000,category="Kitchen")
    assert [x["id"] for x in client.get("/api/listings?mode=rent&category=Kitchen&condition=good&sort=price_low").json()] == [rental["id"]]
    assert [x["id"] for x in client.get("/api/listings?q=bicycle&min_price=12000&max_price=20000").json()] == [s["id"]]
    assert client.get("/api/listings?sort=abc").status_code==422
    assert client.get("/api/listings?limit=1000").status_code==422

def test_sale_updates_status_balance_and_ledger(client, people, listing):
    owner,buyer=people("OWNER001"),people("BUYER001")
    item=listing(owner, price=19000)
    r=client.post(f'/api/listings/{item["id"]}/buy',headers=buyer["headers"])
    assert r.status_code==201,r.text
    assert client.get(f'/api/listings/{item["id"]}').json()["status"]=="sold"
    assert client.get("/api/listings").json()==[]
    assert client.get("/api/me",headers=owner["headers"]).json()["balance_cents"]==69000
    assert client.get("/api/me",headers=buyer["headers"]).json()["balance_cents"]==31000
    assert client.post(f'/api/listings/{item["id"]}/buy',headers=buyer["headers"]).status_code==409
    ledger=client.get("/api/wallet/ledger",headers=buyer["headers"]).json()
    assert [x["kind"] for x in ledger][:2]==["sale_purchase","demo_credit"]

def test_one_winner_when_two_students_buy_together(client, people, listing):
    owner,b1,b2=people("OWNER001"),people("BUYER001"),people("BUYER002")
    item=listing(owner,price=18000)
    def purchase(person):
        return client.post(f'/api/listings/{item["id"]}/buy',headers=person["headers"]).status_code
    with ThreadPoolExecutor(max_workers=2) as pool:
        codes=list(pool.map(purchase,[b1,b2]))
    assert sorted(codes)==[201,409]
    assert client.get("/api/me",headers=owner["headers"]).json()["balance_cents"]==68000

def test_insufficient_funds_rolls_back_sale(client, people, listing):
    owner,buyer=people("OWNER001"),people("BUYER001")
    item=listing(owner,price=60000)
    assert client.post(f'/api/listings/{item["id"]}/buy',headers=buyer["headers"]).status_code==409
    assert client.get(f'/api/listings/{item["id"]}').json()["status"]=="active"

def test_bid_highest_offer_and_acceptance(client, people, listing):
    owner,b1,b2=people("OWNER001"),people("BUYER001"),people("BUYER002")
    item=listing(owner,price=19000)
    path=f'/api/listings/{item["id"]}'
    assert client.post(path+"/bids",json={"amount_cents":10000},headers=b1["headers"]).status_code==201
    assert client.post(path+"/bids",json={"amount_cents":10000},headers=b2["headers"]).status_code==422
    assert client.post(path+"/bids",json={"amount_cents":15000},headers=b2["headers"]).status_code==201
    assert client.post(path+"/bids",json={"amount_cents":19000},headers=b1["headers"]).status_code==422
    assert client.post(path+"/accept-bid",headers=b1["headers"]).status_code==403
    r=client.post(path+"/accept-bid",headers=owner["headers"])
    assert r.status_code==201 and r.json()["price_cents"]==15000
    assert client.get("/api/me",headers=b2["headers"]).json()["balance_cents"]==35000
    assert client.post(path+"/bids",json={"amount_cents":16000},headers=b1["headers"]).status_code==409

def test_owner_cannot_buy_or_edit_someone_else_listing(client, people, listing):
    owner,other=people("OWNER001"),people("BUYER001")
    item=listing(owner)
    assert client.post(f'/api/listings/{item["id"]}/buy',headers=owner["headers"]).status_code==403
    assert client.delete(f'/api/listings/{item["id"]}',headers=other["headers"]).status_code==403
    assert client.delete(f'/api/listings/{item["id"]}',headers=owner["headers"]).status_code==200
    assert client.get(f'/api/listings/{item["id"]}').json()["status"]=="unlisted"

def test_rental_overlap_and_adjacent_slot(client, people, listing):
    owner,r1,r2=people("OWNER001"),people("RENTER01"),people("RENTER02")
    item=listing(owner,"rent",500,3000)
    path=f'/api/listings/{item["id"]}/book'
    s=slot()
    assert client.post(path,json={**s,"accept_rules":False},headers=r1["headers"]).status_code==422
    first=client.post(path,json=s,headers=r1["headers"])
    assert first.status_code==201, first.text
    assert first.json()["fee_cents"]==1000
    assert client.post(path,json=s,headers=r2["headers"]).status_code==409
    adjacent=dict(s)
    adjacent["start"]=s["end"]
    adjacent["end"]=datetime.fromisoformat(s["end"]).replace(hour=13).isoformat()
    assert client.post(path,json=adjacent,headers=r2["headers"]).status_code==201

def test_rental_return_refunds_once(client, people, listing, monkeypatch):
    owner,renter=people("OWNER001"),people("RENTER01")
    item=listing(owner,"rent",500,3000)
    booking=client.post(f'/api/listings/{item["id"]}/book',json=slot(),headers=renter["headers"]).json()
    assert client.get("/api/me",headers=renter["headers"]).json()["balance_cents"]==46000
    assert client.post(f'/api/bookings/{booking["id"]}/return',headers=renter["headers"]).status_code==403
    from app import services
    class Later(datetime):
        @classmethod
        def now(cls, tz=None):
            return datetime.fromisoformat(slot_start).astimezone(tz) + timedelta(hours=2)
    slot_start = slot()["start"]
    monkeypatch.setattr(services, "datetime", Later)
    returned=client.post(f'/api/bookings/{booking["id"]}/return',headers=owner["headers"])
    assert returned.status_code==200,returned.text
    assert client.get("/api/me",headers=renter["headers"]).json()["balance_cents"]==49000
    assert client.get("/api/me",headers=owner["headers"]).json()["balance_cents"]==51000
    assert client.post(f'/api/bookings/{booking["id"]}/return',headers=owner["headers"]).status_code==409

def test_cancellation_restores_entire_hold(client, people, listing):
    owner,renter=people("OWNER001"),people("RENTER01")
    item=listing(owner,"rent",500,3000)
    booking=client.post(f'/api/listings/{item["id"]}/book',json=slot(),headers=renter["headers"]).json()
    assert client.post(f'/api/bookings/{booking["id"]}/cancel',headers=renter["headers"]).status_code==200
    assert client.get("/api/me",headers=renter["headers"]).json()["balance_cents"]==50000
    assert client.post(f'/api/listings/{item["id"]}/book',json=slot(),headers=renter["headers"]).status_code==201

def test_rental_outside_hours_and_bad_intervals(client, people, listing):
    owner,renter=people("OWNER001"),people("RENTER01")
    item=listing(owner,"rent",500,3000)
    path=f'/api/listings/{item["id"]}/book'
    s=slot()
    assert client.post(path,json={**s,"end":s["start"]},headers=renter["headers"]).status_code==422
    at=datetime.fromisoformat(s["start"])
    assert client.post(path,json={**s,"start":at.replace(hour=7).isoformat()},headers=renter["headers"]).status_code==409
    assert client.post(path,json={**s,"start":at.replace(minute=30).isoformat()},headers=renter["headers"]).status_code==422

def test_inquiry_owner_inbox_privacy(client, people, listing):
    owner,buyer,third=people("OWNER001"),people("BUYER001"),people("THIRD001")
    item=listing(owner)
    path=f'/api/listings/{item["id"]}/inquiries'
    assert client.post(path,json={"message":"Is the bicycle available?"},headers=buyer["headers"]).status_code==201
    assert client.get(path,headers=buyer["headers"]).status_code==403
    assert client.get(path,headers=third["headers"]).status_code==403
    assert len(client.get(path,headers=owner["headers"]).json())==1

def test_checkin_participant_access(client, people, listing):
    owner,renter,third=people("OWNER001"),people("RENTER01"),people("THIRD001")
    item=listing(owner,"rent",500,3000)
    booking=client.post(f'/api/listings/{item["id"]}/book',json=slot(),headers=renter["headers"]).json()
    path=f'/api/bookings/{booking["id"]}/checkins'
    assert client.post(path,json={"note":"Item collected in good condition"},headers=renter["headers"]).status_code==201
    assert client.get(path,headers=third["headers"]).status_code==403
    assert len(client.get(path,headers=owner["headers"]).json())==1

def test_image_upload_validation(client, people):
    owner=people("OWNER001")
    assert client.post('/api/uploads',files={'file':('notes.txt',b'hello','text/plain')},headers=owner["headers"]).status_code==422
    assert client.post('/api/uploads',files={'file':('fake.png',b'broken','image/png')},headers=owner["headers"]).status_code==422
    image=Image.new('RGB',(8,8),(100,180,120)); bio=BytesIO(); image.save(bio,format='PNG')
    res=client.post('/api/uploads',files={'file':('item.png',bio.getvalue(),'image/png')},headers=owner["headers"])
    assert res.status_code==201,res.text
    assert res.json()['url'].startswith('/uploads/')

def test_concurrent_renters_do_not_double_book(client, people, listing):
    owner,r1,r2=people('OWNER100'),people('RENT001'),people('RENT002')
    item=listing(owner,'rent',500,3000)
    path=f'/api/listings/{item["id"]}/book'
    with ThreadPoolExecutor(max_workers=2) as pool:
        responses=list(pool.map(lambda renter:client.post(path,json=slot(),headers=renter['headers']).status_code,[r1,r2]))
    assert sorted(responses)==[201,409]

def test_missing_auth_and_invalid_prices(client, people):
    payload={'mode':'sale','title':'Bicycle','category':'Transport','condition':'good','price_cents':-10}
    assert client.post('/api/listings',json=payload).status_code==401
    owner=people('OWNER001')
    assert client.post('/api/listings',json=payload,headers=owner['headers']).status_code==422
    payload['mode']='rent';payload['price_cents']=500
    assert client.post('/api/listings',json=payload,headers=owner['headers']).status_code==422

def test_rental_owner_cannot_unlist_active_booking(client, people, listing):
    owner,renter=people('OWNER001'),people('RENT001')
    item=listing(owner,'rent',500,1000)
    res=client.post(f'/api/listings/{item["id"]}/book',json=slot(),headers=renter['headers'])
    assert res.status_code==201
    assert client.delete(f'/api/listings/{item["id"]}',headers=owner['headers']).status_code==409

def test_private_fields_do_not_appear_on_public_catalog(client, people, listing):
    owner=people('OWNER001')
    listing(owner)
    fields=str(client.get('/api/listings').json()).lower()
    assert 'password' not in fields
    assert 'student_id' not in fields
    assert 'balance_cents' not in fields

def test_seller_cannot_bid_and_buying_clears_listing(client, people, listing):
    owner,buyer=people('OWNER001'),people('BUYER001')
    item=listing(owner)
    path=f'/api/listings/{item["id"]}'
    assert client.post(path+'/bids',json={'amount_cents':10000},headers=owner['headers']).status_code==403
    assert client.post(path+'/buy',headers=buyer['headers']).status_code==201
    assert client.post(path+'/accept-bid',headers=owner['headers']).status_code==409


def test_future_return_rejected_without_financial_changes(client, people, listing):
    owner,renter=people("OWNER001"),people("RENTER01")
    item=listing(owner,"rent",500,3000)
    booking=client.post(f'/api/listings/{item["id"]}/book',json=slot(),headers=renter["headers"]).json()
    assert client.post(f'/api/bookings/{booking["id"]}/return',headers=owner["headers"]).status_code==409
    assert client.get("/api/me",headers=renter["headers"]).json()["balance_cents"]==46000
    assert client.get("/api/me",headers=owner["headers"]).json()["balance_cents"]==50000
    assert client.post(f'/api/bookings/{booking["id"]}/cancel',headers=renter["headers"]).status_code==200
