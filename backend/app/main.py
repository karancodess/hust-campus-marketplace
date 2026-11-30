"""REST API for the academic campus marketplace."""
import os
from contextlib import asynccontextmanager
from collections import OrderedDict
from threading import Lock
from time import monotonic
from pathlib import Path
from fastapi import Depends, FastAPI, File, HTTPException, Query, UploadFile, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from sqlalchemy import or_, select
from sqlalchemy.orm import Session
from sqlalchemy.exc import IntegrityError
from .auth import SECRET_KEY, check_password, current_user, hash_password, issue_token
from .db import get_db, init_db
from .models import Bid, Inquiry, Listing, RentalBooking, RentalCheckin, Sale, User, WalletLedger, UploadAsset
from .schemas import AccountCreate, BidCreate, BookingCreate, CheckinCreate, InquiryCreate, ListingCreate, ListingView, Login
from . import services

@asynccontextmanager
async def lifespan(app):
    init_db()
    with login_lock:
        login_attempts.clear()
    yield

app = FastAPI(title="HUST Maimai & Zuyong - Academic MVP", version="1.1.0", lifespan=lifespan,
    description="Simulated transactions only. Not a university-verified or real-money service.")
app.add_middleware(CORSMiddleware, allow_origins=os.getenv("CORS_ORIGINS", "http://localhost:5173").split(","),
    allow_credentials=True, allow_methods=["*"], allow_headers=["*"])
UPLOAD_DIR = Path(os.getenv("UPLOAD_DIR", "./uploads"))
UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
RECEIPT_DIR = UPLOAD_DIR / "private_receipts"
login_attempts = OrderedDict()
login_lock = Lock()
LOGIN_WINDOW = 60
LOGIN_LIMIT = 5

def reserve_login_attempt(key):
    now = monotonic()
    with login_lock:
        attempts = [t for t in login_attempts.pop(key, []) if now - t < LOGIN_WINDOW]
        if len(attempts) >= LOGIN_LIMIT:
            login_attempts[key] = attempts
            raise HTTPException(429, "Too many login attempts; try again in one minute", headers={"Retry-After": "60"})
        login_attempts[key] = attempts + [now]
        while len(login_attempts) > 4096:
            login_attempts.popitem(last=False)

@app.get("/api/health")
def health():
    return {"status": "ok", "payments": "simulated"}

@app.post("/api/register", status_code=201)
def register(body: AccountCreate, db: Session = Depends(get_db)):
    if db.scalar(select(User.id).where(User.student_id == body.student_id)):
        raise HTTPException(409, "Student ID already registered")
    user = User(student_id=body.student_id, display_name=body.display_name,
        dorm=body.dorm, password_hash=hash_password(body.password), balance_cents=50000)
    db.add(user)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "Student ID already registered") from None
    db.add(WalletLedger(user_id=user.id, amount_cents=50000, kind="demo_credit", reference="registration"))
    db.commit()
    return {"token": issue_token(user.id), "user": user_info(user)}

@app.post("/api/login")
def login(body: Login, request: Request, db: Session = Depends(get_db)):
    key = (request.client.host if request.client else "unknown", body.student_id.casefold())
    reserve_login_attempt(key)
    user = db.scalar(select(User).where(User.student_id == body.student_id))
    if not user or not check_password(body.password, user.password_hash):
        raise HTTPException(401, "Incorrect student ID or password")
    with login_lock:
        login_attempts.pop(key, None)
    return {"token": issue_token(user.id), "user": user_info(user)}

def user_info(user: User):
    return {"id": user.id, "display_name": user.display_name,
            "dorm": user.dorm, "balance_cents": user.balance_cents}

@app.get("/api/me")
def me(user: User = Depends(current_user), db: Session = Depends(get_db)):
    db.refresh(user)
    return user_info(user)

@app.get("/api/wallet/ledger")
def wallet_ledger(user: User = Depends(current_user), db: Session = Depends(get_db)):
    rows = db.scalars(select(WalletLedger).where(WalletLedger.user_id == user.id)
                      .order_by(WalletLedger.id.desc()).limit(100)).all()
    return [{"id": r.id, "kind": r.kind, "amount_cents": r.amount_cents,
             "reference": r.reference, "created_at": r.created_at} for r in rows]

@app.post("/api/uploads", status_code=201)
async def upload(file: UploadFile = File(...), purpose: str = Query("photo", pattern="^(photo|receipt)$"),
                 user: User = Depends(current_user), db: Session = Depends(get_db)):
    from uuid import uuid4
    from io import BytesIO
    from PIL import Image, UnidentifiedImageError
    allowed = {"image/jpeg": (".jpg", "JPEG"), "image/png": (".png", "PNG"), "image/webp": (".webp", "WEBP")}
    if file.content_type not in allowed:
        raise HTTPException(422, "Only JPEG, PNG and WebP images are accepted")
    raw = await file.read(5 * 1024 * 1024 + 1)
    if len(raw) > 5 * 1024 * 1024:
        raise HTTPException(413, "File limit: 5 MB")
    extension, fmt = allowed[file.content_type]
    try:
        with Image.open(BytesIO(raw)) as im:
            if im.format != fmt or im.width * im.height > 16000000:
                raise ValueError("Invalid format or size")
            im.load()
            # Re-encode instead of serving supplied bytes or metadata.
            clean = im.convert("RGB")
            out = BytesIO()
            clean.save(out, format=fmt)
    except (UnidentifiedImageError, OSError, ValueError, Image.DecompressionBombError):
        raise HTTPException(422, "Invalid image data") from None
    if len(out.getvalue()) > 5 * 1024 * 1024:
        raise HTTPException(413, "Processed image exceeds 5 MB")
    name = uuid4().hex + extension
    folder = RECEIPT_DIR if purpose == "receipt" else UPLOAD_DIR
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / name
    path.write_bytes(out.getvalue())
    try:
        db.add(UploadAsset(name=name, owner_id=user.id, purpose=purpose))
        db.commit()
    except Exception:
        path.unlink(missing_ok=True)
        raise
    prefix = "/api/receipts/" if purpose == "receipt" else "/uploads/"
    return {"url": prefix + name}


def asset_file(name, purpose, db, owner_id=None):
    asset = db.get(UploadAsset, name)
    if not asset or asset.purpose != purpose or (owner_id is not None and asset.owner_id != owner_id):
        raise HTTPException(404, "Image not found")
    folder = RECEIPT_DIR if purpose == "receipt" else UPLOAD_DIR
    path = folder / asset.name
    if not path.is_file():
        raise HTTPException(404, "Image not found")
    return FileResponse(path, headers={"X-Content-Type-Options": "nosniff", "Cache-Control": "private, no-store" if purpose == "receipt" else "public, max-age=3600"})

@app.get("/uploads/{name}")
def public_photo(name: str, db: Session = Depends(get_db)):
    return asset_file(name, "photo", db)

@app.get("/api/receipts/{name}")
def private_receipt(name: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    return asset_file(name, "receipt", db, user.id)


def validate_attachment(url, purpose, user_id, db):
    if url is None:
        return
    prefix = "/uploads/" if purpose == "photo" else "/api/receipts/"
    asset = db.get(UploadAsset, url.rsplit("/", 1)[-1])
    if not url.startswith(prefix) or not asset or asset.owner_id != user_id or asset.purpose != purpose:
        raise HTTPException(422, "Attachment must be your own uploaded image of the correct type")

@app.get("/api/listings", response_model=list[ListingView])
def listings(db: Session = Depends(get_db), mode: str | None = None,
             category: str | None = None, condition: str | None = None, q: str | None = None,
             min_price: int | None = Query(default=None, ge=0),
             max_price: int | None = Query(default=None, ge=0),
             sort: str = "newest", include_sold: bool = False,
             limit: int = Query(40, ge=1, le=100), offset: int = Query(0, ge=0)):
    stmt = select(Listing)
    if not include_sold:
        stmt = stmt.where(Listing.status == "active")
    if mode: stmt = stmt.where(Listing.mode == mode)
    if category: stmt = stmt.where(Listing.category == category)
    if condition: stmt = stmt.where(Listing.condition == condition)
    if q:
        needle = f"%{q.strip()}%"
        stmt = stmt.where(or_(Listing.title.ilike(needle), Listing.description.ilike(needle)))
    if min_price is not None: stmt = stmt.where(Listing.price_cents >= min_price)
    if max_price is not None: stmt = stmt.where(Listing.price_cents <= max_price)
    if sort == "price_low": stmt = stmt.order_by(Listing.price_cents.asc(), Listing.id.desc())
    elif sort == "price_high": stmt = stmt.order_by(Listing.price_cents.desc(), Listing.id.desc())
    elif sort == "newest": stmt = stmt.order_by(Listing.id.desc())
    else: raise HTTPException(422, "Unknown sorting option")
    records = db.scalars(stmt.offset(offset).limit(limit)).all()
    return [services.view_listing(r) for r in records]

@app.get("/api/listings/{listing_id}", response_model=ListingView)
def listing_detail(listing_id: int, db: Session = Depends(get_db)):
    return services.view_listing(services.get_listing(db, listing_id))

@app.post("/api/listings", status_code=201, response_model=ListingView)
def create_listing(body: ListingCreate, user: User = Depends(current_user), db: Session = Depends(get_db)):
    validate_attachment(body.image_url, "photo", user.id, db)
    validate_attachment(body.receipt_url, "receipt", user.id, db)
    listing = Listing(seller_id=user.id, dorm=user.dorm, **body.model_dump())
    db.add(listing)
    db.commit()
    db.refresh(listing)
    return services.view_listing(listing)

@app.delete("/api/listings/{listing_id}")
def unlist(listing_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    services.unlist(db, listing_id, user.id, user.is_admin)
    return {"status": "unlisted"}

@app.post("/api/listings/{listing_id}/buy", status_code=201)
def buy(listing_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    record = services.sale(db, listing_id, user.id)
    return {"sale_id": record.id, "price_cents": record.price_cents, "status": "sold"}

@app.post("/api/listings/{listing_id}/bids", status_code=201)
def bid(listing_id: int, body: BidCreate, user: User = Depends(current_user), db: Session = Depends(get_db)):
    record = services.place_bid(db, listing_id, user.id, body.amount_cents)
    return {"bid_id": record.id, "amount_cents": record.amount_cents}

@app.get("/api/listings/{listing_id}/bids")
def bids(listing_id: int, db: Session = Depends(get_db)):
    services.get_listing(db, listing_id)
    records = db.scalars(select(Bid).where(Bid.listing_id == listing_id)
                          .order_by(Bid.amount_cents.desc()).limit(100)).all()
    return [{"id": r.id, "amount_cents": r.amount_cents, "bidder_id": r.bidder_id} for r in records]

@app.post("/api/listings/{listing_id}/accept-bid", status_code=201)
def accept_bid(listing_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    record = services.accept_top_bid(db, listing_id, user.id)
    return {"sale_id": record.id, "price_cents": record.price_cents, "status": "sold"}

@app.post("/api/listings/{listing_id}/inquiries", status_code=201)
def ask(listing_id: int, body: InquiryCreate, user: User = Depends(current_user), db: Session = Depends(get_db)):
    listing = services.get_listing(db, listing_id)
    if listing.seller_id == user.id: raise HTTPException(403, "Ask from a different account")
    record = Inquiry(listing_id=listing_id, sender_id=user.id, buyer_id=user.id, message=body.message)
    db.add(record); db.commit()
    return {"id": record.id, "message": record.message}

@app.get("/api/listings/{listing_id}/inquiries")
def inquiries(listing_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    listing = services.get_listing(db, listing_id)
    if listing.seller_id != user.id:
        raise HTTPException(403, "Only the owner can view this listing's inquiry inbox")
    records = db.scalars(select(Inquiry).where(Inquiry.listing_id == listing_id)
                         .order_by(Inquiry.id.desc()).limit(100)).all()
    return [{"id": r.id, "sender_id": r.sender_id, "message": r.message} for r in records]

@app.post("/api/listings/{listing_id}/book", status_code=201)
def book(listing_id: int, body: BookingCreate, user: User = Depends(current_user), db: Session = Depends(get_db)):
    record = services.book(db, listing_id, user.id, body.start, body.end, body.accept_rules)
    return booking_info(record)

def booking_info(record: RentalBooking):
    return {"id": record.id, "listing_id": record.listing_id, "renter_id": record.renter_id,
        "start_ts": record.start_ts, "end_ts": record.end_ts, "fee_cents": record.fee_cents,
        "deposit_cents": record.deposit_cents, "status": record.status}

@app.get("/api/bookings")
def bookings(user: User = Depends(current_user), db: Session = Depends(get_db)):
    owned = select(Listing.id).where(Listing.seller_id == user.id)
    records = db.scalars(select(RentalBooking).where(or_(RentalBooking.renter_id == user.id,
        RentalBooking.listing_id.in_(owned))).order_by(RentalBooking.id.desc()).limit(100)).all()
    return [booking_info(r) for r in records]

@app.post("/api/bookings/{booking_id}/return")
def confirm_return(booking_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    return booking_info(services.complete_return(db, booking_id, user.id))

@app.post("/api/bookings/{booking_id}/cancel")
def cancel_booking(booking_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    return booking_info(services.cancel_booking(db, booking_id, user.id))

@app.post("/api/bookings/{booking_id}/checkins", status_code=201)
def checkin(booking_id: int, body: CheckinCreate,
            user: User = Depends(current_user), db: Session = Depends(get_db)):
    booking = db.get(RentalBooking, booking_id)
    if not booking: raise HTTPException(404, "Booking not found")
    listing = services.get_listing(db, booking.listing_id)
    if user.id not in (booking.renter_id, listing.seller_id):
        raise HTTPException(403, "Not a participant")
    note = RentalCheckin(booking_id=booking_id, author_id=user.id, note=body.note)
    db.add(note); db.commit()
    return {"id": note.id, "note": note.note}

@app.get("/api/bookings/{booking_id}/checkins")
def checkins(booking_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    booking = db.get(RentalBooking, booking_id)
    if not booking: raise HTTPException(404, "Booking not found")
    listing = services.get_listing(db, booking.listing_id)
    if user.id not in (booking.renter_id, listing.seller_id):
        raise HTTPException(403, "Not a participant")
    records = db.scalars(select(RentalCheckin).where(RentalCheckin.booking_id == booking_id)
                         .order_by(RentalCheckin.id.asc())).all()
    return [{"id": r.id, "author_id": r.author_id, "note": r.note,
             "created_at": r.created_at} for r in records]

# Working no-build browser client. The optional React source lives in frontend/src.
from fastapi.staticfiles import StaticFiles as _StaticFiles
FRONTEND_DIR = Path(__file__).resolve().parents[2] / "frontend" / "standalone"
if FRONTEND_DIR.exists():
    app.mount("/", _StaticFiles(directory=FRONTEND_DIR, html=True), name="website")
