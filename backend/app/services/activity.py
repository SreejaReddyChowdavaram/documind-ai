import uuid

from sqlalchemy.orm import Session

from app.db.models import Activity


def record(session: Session, user_id: uuid.UUID, action: str, subject: str, link: str | None = None) -> None:
    session.add(Activity(user_id=user_id, action=action, subject=subject[:255], link=link))
