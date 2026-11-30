"""Independent SQLite databases keep tests deterministic and isolated."""
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker
from app.db import Base, get_db
from app.main import app

@pytest.fixture
def client(tmp_path, monkeypatch):
    from app import main
    monkeypatch.setattr(main, "UPLOAD_DIR", tmp_path / "uploads")
    monkeypatch.setattr(main, "RECEIPT_DIR", tmp_path / "receipts")
    engine = create_engine(f"sqlite:///{tmp_path / 'test.db'}", connect_args={"check_same_thread": False, "timeout": 10})
    @event.listens_for(engine, "connect")
    def fk_on(conn, _):
        conn.execute("PRAGMA foreign_keys=ON")
        conn.execute("PRAGMA busy_timeout=10000")
    Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    def test_db():
        with Session() as db:
            yield db
    app.dependency_overrides[get_db] = test_db
    with TestClient(app) as c:
        yield c
    app.dependency_overrides.clear()
    engine.dispose()

@pytest.fixture
def people(client):
    def make(student_id):
        data={"student_id":student_id,"display_name":student_id,"dorm":"Friendship Apartments","password":"example-password-123"}
        r=client.post("/api/register",json=data)
        assert r.status_code==201, r.text
        return {"headers":{"Authorization":"Bearer "+r.json()["token"]},"id":r.json()["user"]["id"]}
    return make

@pytest.fixture
def listing(client):
    def make(owner, mode="sale", price=19000, deposit=0, category="Transport"):
        payload={"mode":mode,"title":"Giant campus bicycle" if mode=="sale" else "Air fryer for rent",
                 "description":"Clean, working and available", "category":category,
                 "condition":"good","price_cents":price,"deposit_cents":deposit,
                 "rules":"Clean and dry before returning" if mode=="rent" else "",
                 "daily_start":"09:00", "daily_end":"20:00"}
        r=client.post("/api/listings",json=payload,headers=owner["headers"])
        assert r.status_code==201,r.text
        return r.json()
    return make
