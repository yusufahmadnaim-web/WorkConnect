import hashlib
import secrets
from datetime import datetime, timezone, timedelta
from urllib.parse import urlencode

from flask import request, current_app

from flask_restful import Resource
from sqlalchemy.exc import IntegrityError

from flask_jwt_extended import (
    create_access_token,
    create_refresh_token,
    jwt_required,
    get_jwt_identity,
    get_jwt,
)

from app.extensions import db
from app.models.user import User
from app.models.token_blocklist import TokenBlocklist
from app.models.password_reset_token import PasswordResetToken
from app.services.email import send_password_reset_email

def revoke_token(jwt_payload, user_id):
    revoked_token = TokenBlocklist(
        jti=jwt_payload["jti"],
        token_type=jwt_payload["type"],
        user_id=int(user_id),
        expires_at=datetime.fromtimestamp(
            jwt_payload["exp"],
            timezone.utc,
        ),
    )

    db.session.add(revoked_token)


class ForgotPasswordResource(Resource):

    def post(self):
        data = request.get_json(silent=True)

        if not isinstance(data, dict):
            data = {}

        email = data.get("email")

        if not isinstance(email, str) or not email.strip():
            return {
                "message": (
                    "If an account exists for this email, "
                    "password reset instructions will be sent."
                )
            }, 200

        email = email.strip().lower()

        user = User.query.filter_by(email=email).first()

        # Always return the same response to prevent account enumeration.
        response = {
            "message": (
                "If an account exists for this email, "
                "password reset instructions will be sent."
            )
        }

        if not user:
            return response, 200

        now = datetime.now(timezone.utc)

        # Prevent repeated reset requests within 60 seconds.
        recent_token = PasswordResetToken.query.filter(
            PasswordResetToken.user_id == user.id,
            PasswordResetToken.created_at >= now - timedelta(seconds=60),
            PasswordResetToken.used_at.is_(None),
            PasswordResetToken.expires_at > now,
        ).first()
        if recent_token:
            return response, 200

        # Invalidate previous unused reset tokens.
        PasswordResetToken.query.filter_by(
            user_id=user.id,
            used_at=None,
        ).update(
            {"used_at": now},
            synchronize_session=False,
        )

        # Generate a secure, unpredictable reset token.
        raw_token = secrets.token_urlsafe(32)

        # Store only the SHA-256 hash in the database.
        token_hash = hashlib.sha256(
            raw_token.encode("utf-8")
        ).hexdigest()

        reset_token = PasswordResetToken(
            user_id=user.id,
            token_hash=token_hash,
            expires_at=now + timedelta(minutes=15),
        )

        db.session.add(reset_token)
        db.session.commit()

        # Build the frontend reset URL.
        reset_url = (
            current_app.config["PASSWORD_RESET_URL"]
            + "?"
            + urlencode({"token": raw_token})
        )

        reset_token_id = reset_token.id

        try:
            email_sent = send_password_reset_email(
                user.email,
                reset_url,
            )

            if not email_sent:
                reset_token.used_at = datetime.now(timezone.utc)
                db.session.commit()

        except Exception:
            db.session.rollback()

            current_app.logger.exception(
                "Password reset email delivery failed."
            )

            failed_token = db.session.get(
                PasswordResetToken,
                reset_token_id,
            )

            if failed_token is not None and failed_token.used_at is None:
                failed_token.used_at = datetime.now(timezone.utc)
                db.session.commit()
        return response, 200


class ResetPasswordResource(Resource):
    def post(self):
        data = request.get_json(silent=True)

        if not isinstance(data, dict):
            data = {}

        raw_token = data.get("token")
        new_password = data.get("new_password")

        if not isinstance(raw_token, str) or not raw_token:
            return {"message": "Reset token is required"}, 400

        if not isinstance(new_password, str) or len(new_password) < 12:
            return {
                "message": "Password must be at least 12 characters long"
            }, 400

        token_hash = hashlib.sha256(
            raw_token.encode("utf-8")
        ).hexdigest()

        reset_token = (
            PasswordResetToken.query
            .filter_by(
                token_hash=token_hash,
                used_at=None,
            )
            .with_for_update()
            .first()
        )

        if not reset_token:
            return {
                "message": "Invalid or expired password reset token"
            }, 400

        now = datetime.now(timezone.utc)

        expires_at = reset_token.expires_at

        if expires_at.tzinfo is None:
            expires_at = expires_at.replace(tzinfo=timezone.utc)

        if expires_at <= now:
            reset_token.used_at = now
            db.session.commit()

            return {
                "message": "Invalid or expired password reset token"
            }, 400

        user = db.session.get(User, reset_token.user_id)

        if not user:
            return {
                "message": "Invalid or expired password reset token"
            }, 400

        # Update the password.
        try:
            user.set_password(new_password)

            # Invalidate every previously issued JWT.
            user.token_version += 1

            # Consume all outstanding reset tokens for this user.
            PasswordResetToken.query.filter_by(
                user_id=user.id,
                used_at=None,
            ).update(
                {"used_at": now},
                synchronize_session=False,
            )

            db.session.commit()

        except Exception:
            db.session.rollback()

            current_app.logger.exception(
                "Password reset transaction failed."
            )

            return {
                "message": "Unable to reset password. Please try again."
            }, 500

        return {
            "message": "Password reset successfully"
        }, 200


class RegisterResource(Resource):
    def post(self):
        data = request.get_json() or {}

        full_name = data.get("full_name")
        email = data.get("email")
        password = data.get("password")
        role = data.get("role", "customer")

        if not full_name or not email or not password:
            return {
                "message": "full_name, email and password are required"
            }, 400

        email = email.strip().lower()

        existing_user = User.query.filter_by(email=email).first()

        if existing_user:
            return {
                "message": "A user with this email already exists"
            }, 409

        allowed_roles = {"customer", "worker"}

        if role not in allowed_roles:
            return {
                "message": "Invalid role"
            }, 400

        user = User(
            full_name=full_name.strip(),
            email=email,
            role=role,
        )

        user.set_password(password)

        db.session.add(user)
        db.session.commit()

        return {
            "message": "User registered successfully",
            "user": {
                "id": user.id,
                "full_name": user.full_name,
                "email": user.email,
                "role": user.role,
            },
        }, 201


class LoginResource(Resource):
    def post(self):
        data = request.get_json() or {}

        email = data.get("email")
        password = data.get("password")

        if not email or not password:
            return {
                "message": "email and password are required"
            }, 400

        email = email.strip().lower()

        user = User.query.filter_by(email=email).first()

        if not user or not user.check_password(password):
            return {
                "message": "Invalid email or password"
            }, 401

        access_token = create_access_token(
            identity=str(user.id),
            additional_claims={
                "role": user.role,
                "token_version": user.token_version,
            },
        )
        refresh_token = create_refresh_token(
            identity=str(user.id),
            additional_claims={
                "role": user.role,
                "token_version": user.token_version,
            },
        )

        return {
            "message": "Login successful",
            "access_token": access_token,
            "refresh_token": refresh_token,
            "user": {
                "id": user.id,
                "full_name": user.full_name,
                "email": user.email,
                "role": user.role,
            },
        }, 200

 
class MeResource(Resource):
    @jwt_required()
    def get(self):
        user_id = get_jwt_identity()

        user = db.session.get(User, int(user_id))

        if not user:
            return {
                "message": "User not found"
            }, 404

        return {
            "user": {
                "id": user.id,
                "full_name": user.full_name,
                "email": user.email,
                "role": user.role,
            }
        }, 200


class RefreshTokenResource(Resource):
    @jwt_required(refresh=True)
    def post(self):
        token_data = get_jwt()
        user_id = get_jwt_identity()

        user = db.session.get(User, int(user_id))

        if not user:
            return {
                "message": "User not found"
            }, 404

        revoke_token(token_data, user.id)

        try:
            # Save the old refresh token's revocation.
            # The unique JTI constraint prevents reuse.
            db.session.flush()

            # Issue a new access token.
            access_token = create_access_token(
                identity=str(user.id),
                additional_claims={
                    "role": user.role,
                    "token_version": user.token_version,
                },
            )

            # Issue a new refresh token.
            refresh_token = create_refresh_token(
                identity=str(user.id),
                additional_claims={
                    "role": user.role,
                    "token_version": user.token_version,
                },
            )

            db.session.commit()

        except IntegrityError:
            db.session.rollback()

            return {
                "message": "Refresh token has already been used"
            }, 401

        return {
            "message": "Token refreshed successfully",
            "access_token": access_token,
            "refresh_token": refresh_token,
        }, 200


class LogoutResource(Resource):
    @jwt_required(refresh=True)
    def post(self):
        token_data = get_jwt()
        user_id = get_jwt_identity()

        revoke_token(token_data, user_id)

        try:
            db.session.commit()

        except IntegrityError:
            db.session.rollback()

            return {
                "message": "Refresh token has already been revoked"
            }, 401

        return {
            "message": "Logout successful"
        }, 200
