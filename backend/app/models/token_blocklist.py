from datetime import datetime, timezone

from app.extensions import db


class TokenBlocklist(db.Model):
    __tablename__ = "token_blocklist"

    id = db.Column(
        db.Integer,
        primary_key=True,
    )

    jti = db.Column(
        db.String(36),
        unique=True,
        nullable=False,
        index=True,
    )

    token_type = db.Column(
        db.String(20),
        nullable=False,
    )

    user_id = db.Column(
        db.Integer,
        db.ForeignKey("users.id"),
        nullable=False,
        index=True,
    )

    created_at = db.Column(
        db.DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        nullable=False,
    )

    expires_at = db.Column(
        db.DateTime(timezone=True),
        nullable=False,
        index=True,
    )

    def __repr__(self):
        return (
            f"<TokenBlocklist user_id={self.user_id} "
            f"type={self.token_type}>"
        )
