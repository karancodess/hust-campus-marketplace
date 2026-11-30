"""Transaction rules shared by HTTP endpoints. No real currency is transferred."""
from datetime import datetime, timezone
from zoneinfo import ZoneInfo
from fastapi import HTTPException
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session
from .models import Bid, Inquiry, Listing, RentalBooking, RentalCheckin, Sale, User, WalletLedger, utcnow

CHINA_TZ = ZoneInfo("Asia/Shanghai")

def fail(status: int, message: str):
    raise HTTPException(status_code=status, detail=message)

def view_listing(listing: Listing) -> dict:
    return {
        "id": listing.id, "seller_id": listing.seller_id, "seller_name": listing.seller.display_name,
        "mode": listing.mode, "title": listing.title, "description": listing.description,
        "category": listing.category, "condition": listing.condition, "dorm": listing.dorm,
        "status": listing.status, "price_cents": listing.price_cents, "deposit_cents": listing.deposit_cents,
        "rules": listing.rules, "daily_start": listing.daily_start, "daily_end": listing.daily_end,
        "image_url": listing.image_url, "receipt_url": listing.receipt_url if listing.receipt_url and listing.receipt_url.startswith("/api/receipts/") else None, "created_at": listing.created_at,
    }

def get_listing(db: Session, listing_id: int) -> Listing:
    listing = db.get(Listing, listing_id)
    if not listing:
        fail(404, "Listing not found")
    return listing

def lock_listing(db: Session, listing_id: int, mode: str | None) -> Listing:
    """A write acquires a row lock in PostgreSQL, and a writer lock in SQLite.

    Any concurrent writer of this listing waits and sees the latest committed state.
    This shared guard is used by sales, bids and rental bookings.
    """
    stmt = update(Listing).where(Listing.id == listing_id, Listing.status == "active")
    if mode is not None:
        stmt = stmt.where(Listing.mode == mode)
    stmt = stmt.values(version=Listing.version + 1)
    if db.execute(stmt).rowcount != 1:
        fail(409, "This listing is not available")
    db.expire_all()
    return get_listing(db, listing_id)

def lock_wallets(db: Session, *user_ids: int):
    """Take wallet locks in ID order to reduce deadlocks on PostgreSQL."""
    for user_id in sorted(set(user_ids)):
        db.execute(update(User).where(User.id == user_id).values(balance_cents=User.balance_cents))


def debit(db: Session, user_id: int, cents: int, kind: str, reference: str):
    if cents <= 0:
        fail(422, "Amount must be positive")
    count = db.execute(update(User).where(User.id == user_id, User.balance_cents >= cents)
                       .values(balance_cents=User.balance_cents - cents)).rowcount
    if count != 1:
        fail(409, "Insufficient demo wallet balance")
    db.add(WalletLedger(user_id=user_id, amount_cents=-cents, kind=kind, reference=reference))

def credit(db: Session, user_id: int, cents: int, kind: str, reference: str):
    if cents < 0:
        fail(422, "Credit must not be negative")
    if cents == 0:
        return
    db.execute(update(User).where(User.id == user_id).values(balance_cents=User.balance_cents + cents))
    db.add(WalletLedger(user_id=user_id, amount_cents=cents, kind=kind, reference=reference))

def sale(db: Session, listing_id: int, buyer_id: int, amount_cents: int | None = None) -> Sale:
    listing = lock_listing(db, listing_id, "sale")
    if listing.seller_id == buyer_id:
        fail(403, "You cannot buy your own listing")
    price = listing.price_cents if amount_cents is None else amount_cents
    if price <= 0 or price > listing.price_cents:
        fail(422, "Invalid sale price")
    # Closing state, wallet transfers, sale row and ledger entries commit together.
    listing.status = "sold"
    record = Sale(listing_id=listing_id, buyer_id=buyer_id, seller_id=listing.seller_id, price_cents=price)
    db.add(record)
    lock_wallets(db, buyer_id, listing.seller_id)
    debit(db, buyer_id, price, "sale_purchase", f"listing:{listing_id}")
    credit(db, listing.seller_id, price, "sale_income", f"listing:{listing_id}")
    db.commit()
    db.refresh(record)
    return record

def place_bid(db: Session, listing_id: int, bidder_id: int, cents: int) -> Bid:
    listing = lock_listing(db, listing_id, "sale")
    if bidder_id == listing.seller_id:
        fail(403, "You cannot bid on your own listing")
    top = db.scalar(select(func.max(Bid.amount_cents)).where(Bid.listing_id == listing_id)) or 0
    if cents <= top or cents >= listing.price_cents:
        fail(422, f"Bid must exceed {top} cents and remain below Buy Now price")
    bid = Bid(listing_id=listing_id, bidder_id=bidder_id, amount_cents=cents)
    db.add(bid)
    db.commit()
    db.refresh(bid)
    return bid

def accept_top_bid(db: Session, listing_id: int, seller_id: int) -> Sale:
    listing = lock_listing(db, listing_id, "sale")
    if listing.seller_id != seller_id:
        fail(403, "Only the listing owner can accept a bid")
    bid = db.scalar(select(Bid).where(Bid.listing_id == listing_id)
                    .order_by(Bid.amount_cents.desc(), Bid.created_at.asc()).limit(1))
    if not bid:
        fail(409, "This listing has no bids")
    listing.status = "sold"
    record = Sale(listing_id=listing_id, buyer_id=bid.bidder_id, seller_id=seller_id, price_cents=bid.amount_cents)
    db.add(record)
    lock_wallets(db, bid.bidder_id, seller_id)
    debit(db, bid.bidder_id, bid.amount_cents, "accepted_bid", f"listing:{listing_id}")
    credit(db, seller_id, bid.amount_cents, "sale_income", f"listing:{listing_id}")
    db.commit()
    db.refresh(record)
    return record

def book(db: Session, listing_id: int, renter_id: int, start: datetime, end: datetime,
         accept_rules: bool) -> RentalBooking:
    if not accept_rules:
        fail(422, "You must accept the owner's rules")
    if start.utcoffset() is None or end.utcoffset() is None:
        fail(422, "Start and end must include a time zone")
    if start.second or end.second or start.microsecond or end.microsecond:
        fail(422, "Use minute-aligned times")
    start_ts, end_ts = int(start.timestamp()), int(end.timestamp())
    if start_ts <= int(datetime.now(timezone.utc).timestamp()) or end_ts <= start_ts:
        fail(422, "Rental must start in the future and end afterwards")
    seconds = end_ts - start_ts
    if seconds % 3600 != 0:
        fail(422, "Academic demo supports whole-hour bookings only")
    start_local, end_local = start.astimezone(CHINA_TZ), end.astimezone(CHINA_TZ)
    if start_local.date() != end_local.date():
        fail(422, "This demo supports same-day bookings only")
    listing = lock_listing(db, listing_id, "rent")
    if listing.seller_id == renter_id:
        fail(403, "You cannot rent your own listing")
    if start_local.strftime("%H:%M") < listing.daily_start or end_local.strftime("%H:%M") > listing.daily_end:
        fail(409, "Requested time is outside the owner's daily availability")
    overlap = db.scalar(select(RentalBooking.id).where(
        RentalBooking.listing_id == listing_id, RentalBooking.status == "confirmed",
        RentalBooking.start_ts < end_ts, RentalBooking.end_ts > start_ts).limit(1))
    if overlap is not None:
        fail(409, "Another confirmed booking overlaps this time")
    fee = listing.price_cents * (seconds // 3600)
    deposit = listing.deposit_cents
    record = RentalBooking(listing_id=listing_id, renter_id=renter_id,
                           start_ts=start_ts, end_ts=end_ts, fee_cents=fee,
                           deposit_cents=deposit, status="confirmed")
    db.add(record)
    db.flush()
    debit(db, renter_id, fee + deposit, "rental_hold", f"booking:{record.id}")
    db.commit()
    db.refresh(record)
    return record

def complete_return(db: Session, booking_id: int, owner_id: int) -> RentalBooking:
    # Write first to protect settlement against double-refund/double-payout.
    changed = db.execute(update(RentalBooking).where(RentalBooking.id == booking_id,
        RentalBooking.status == "confirmed").values(status="returned", returned_at=utcnow())).rowcount
    if changed != 1:
        fail(409, "Booking not found or already settled")
    record = db.get(RentalBooking, booking_id)
    listing = get_listing(db, record.listing_id)
    if listing.seller_id != owner_id:
        fail(403, "Only the owner can confirm return")
    if record.start_ts > int(datetime.now(timezone.utc).timestamp()):
        fail(409, "Rental has not started")
    # Demo financial rule: fee to owner, deposit back to renter; no platform commission.
    lock_wallets(db, record.renter_id, listing.seller_id)
    credit(db, record.renter_id, record.deposit_cents, "deposit_refund", f"booking:{booking_id}")
    credit(db, listing.seller_id, record.fee_cents, "rental_income", f"booking:{booking_id}")
    db.commit()
    db.refresh(record)
    return record

def cancel_booking(db: Session, booking_id: int, renter_id: int) -> RentalBooking:
    changed = db.execute(update(RentalBooking).where(RentalBooking.id == booking_id,
        RentalBooking.renter_id == renter_id, RentalBooking.status == "confirmed",
        RentalBooking.start_ts > int(datetime.now(timezone.utc).timestamp()))
        .values(status="cancelled")).rowcount
    if changed != 1:
        fail(409, "Only a future confirmed booking can be cancelled by its renter")
    record = db.get(RentalBooking, booking_id)
    credit(db, renter_id, record.fee_cents + record.deposit_cents,
           "rental_cancel_refund", f"booking:{booking_id}")
    db.commit()
    db.refresh(record)
    return record


def unlist(db: Session, listing_id: int, user_id: int, is_admin: bool):
    listing = lock_listing(db, listing_id, None)
    if listing.seller_id != user_id and not is_admin:
        fail(403, "You do not own this listing")
    if listing.mode == "rent" and db.scalar(select(RentalBooking.id).where(
        RentalBooking.listing_id == listing_id, RentalBooking.status == "confirmed").limit(1)):
        fail(409, "Cancel or settle bookings before unlisting")
    listing.status = "unlisted"
    db.commit()
