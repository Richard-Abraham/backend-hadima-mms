from datetime import datetime
from sqlalchemy.orm import Session
from core.database import SessionLocal, init_db
from core.security import hash_password
from modules.identity.models import User, MemberProfile, UserRole, UserStatus
from modules.billing.models import Invoice


def seed_database():
    init_db()
    db = SessionLocal()
    try:
        existing = db.query(User).filter(User.email == "admin@hadimaafrica.or.ke").first()
        if existing:
            print("Database already seeded.")
            return

        admin = User(
            name="James Otieno",
            email="admin@hadimaafrica.or.ke",
            phone="+254700000000",
            password=hash_password("Hadima@2026!"),
            role=UserRole.SUPER_ADMIN.value,
            status=UserStatus.ACTIVE.value,
            member_number="HAD-ADMIN-00001",
            approved_at=datetime.now(),
        )
        db.add(admin)
        db.flush()
        db.add(MemberProfile(user_id=admin.id))

        treasurer = User(
            name="Mary Wanjiku",
            email="treasurer@hadima.org",
            phone="+254700000001",
            password=hash_password("Treasurer@123"),
            role=UserRole.TREASURER.value,
            status=UserStatus.ACTIVE.value,
            member_number="HAD-ADMIN-00002",
            approved_at=datetime.now(),
        )
        db.add(treasurer)
        db.flush()
        db.add(MemberProfile(user_id=treasurer.id))

        secretary = User(
            name="Peter Kamau",
            email="secretary@hadima.org",
            phone="+254700000002",
            password=hash_password("Secretary@123"),
            role=UserRole.SECRETARY.value,
            status=UserStatus.ACTIVE.value,
            member_number="HAD-ADMIN-00003",
            approved_at=datetime.now(),
        )
        db.add(secretary)
        db.flush()
        db.add(MemberProfile(user_id=secretary.id))

        chairperson = User(
            name="Alice Nyambura",
            email="chairperson@hadima.org",
            phone="+254700000003",
            password=hash_password("Chairperson@123"),
            role=UserRole.CHAIRPERSON.value,
            status=UserStatus.ACTIVE.value,
            member_number="HAD-ADMIN-00004",
            approved_at=datetime.now(),
        )
        db.add(chairperson)
        db.flush()
        db.add(MemberProfile(user_id=chairperson.id))

        db.commit()
        print("Database seeded successfully.")
        print("Admin: admin@hadimaafrica.or.ke / Hadima@2026!")
        print("Treasurer: treasurer@hadima.org / Treasurer@123")
        print("Secretary: secretary@hadima.org / Secretary@123")
        print("Chairperson: chairperson@hadima.org / Chairperson@123")
    finally:
        db.close()


if __name__ == "__main__":
    seed_database()
