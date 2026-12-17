 
from flask import Flask
from flask_restful import Api
from sqlalchemy import text
from flask_jwt_extended.exceptions import (
    RevokedTokenError,
    WrongTokenError,
)

from app.config import Config
from app.extensions import db, migrate, jwt, cors

from app.models import (
    User,
    Worker,
    Category,
    WorkerCategory,
    TokenBlocklist,
    PasswordResetToken,
)
from app.models.booking import Booking

from app.routes.auth import (
    RegisterResource,
    LoginResource,
    MeResource,
    RefreshTokenResource,
    LogoutResource,
    ForgotPasswordResource,
    ResetPasswordResource,
)

from app.routes.categories import (
    CategoryListResource,
    WorkerCategoriesResource,
)

from app.routes.availability import WorkerAvailabilityResource

from app.routes.workers import (
    WorkerProfileResource,
    WorkerListResource,
    WorkerReviewsResource,
    WorkerDetailResource,
)

from app.routes.bookings import (
    BookingListResource,
    CustomerBookingCancelResource,
    CustomerBookingDetailResource,
    CustomerBookingConfirmResource,
    WorkerBookingCompleteResource,
    WorkerBookingDetailResource,
    WorkerBookingListResource,
    WorkerBookingStatusResource,
)

from app.routes.reviews import CustomerReviewResource

from app.routes.admin_workers import (
    PendingWorkersResource,
    WorkerVerificationResource,
)

from app.routes.notifications import (
    NotificationListResource,
    UnreadNotificationCountResource,
    MarkNotificationReadResource,
    MarkAllNotificationsReadResource,
)


def create_app():
    app = Flask(__name__)

    app.config.from_object(Config)

    # Initialize extensions
    db.init_app(app)
    migrate.init_app(app, db)
    jwt.init_app(app)
    cors.init_app(app)
    # JWT token revocation and version check
    @jwt.token_in_blocklist_loader
    def check_if_token_revoked(jwt_header, jwt_payload):
        jti = jwt_payload["jti"]

        # Check whether this specific token has been revoked.
        token = TokenBlocklist.query.filter_by(jti=jti).first()

        if token is not None:
            return True

        # Check whether the token belongs to an existing user.
        user_id = jwt_payload["sub"]
        user = db.session.get(User, int(user_id))

        if user is None:
            return True

        # Reject tokens issued before a password reset.
        token_version = jwt_payload.get("token_version")

        return token_version != user.token_version
    # JWT error handlers
    @jwt.unauthorized_loader
    def handle_missing_token(error):
        return {
            "message": "Authorization token is required"
        }, 401

    @jwt.invalid_token_loader
    def handle_invalid_token(error):
        return {
            "message": "Invalid authorization token"
        }, 422

    @jwt.expired_token_loader
    def handle_expired_token(jwt_header, jwt_payload):
        return {
            "message": "Authorization token has expired"
        }, 401

    # Flask-RESTful JWT exception handling
    api = Api(
        app,
        errors={
            "NoAuthorizationError": {
                "message": "Authorization token is required",
                "status": 401,
            },
            "ExpiredSignatureError": {
                "message": "Authorization token has expired",
                "status": 401,
            },
            "DecodeError": {
                "message": "Invalid authorization token",
                "status": 422,
            },
            "RevokedTokenError": {
                "message": "Token has been revoked",
                "status": 401,
            },
            "WrongTokenError": {
                "message": "A refresh token is required",
                "status": 401,
            },
        },
    )

    # Authentication
    api.add_resource(RegisterResource, "/api/auth/register")
    api.add_resource(LoginResource, "/api/auth/login")
    api.add_resource(MeResource, "/api/auth/me")
    api.add_resource(RefreshTokenResource, "/api/auth/refresh")
    api.add_resource(LogoutResource, "/api/auth/logout")
    api.add_resource(
        ForgotPasswordResource,
        "/api/auth/forgot-password",
    )
    api.add_resource(
        ResetPasswordResource,
        "/api/auth/reset-password",
    )

    # Categories
    api.add_resource(CategoryListResource, "/api/categories")
    api.add_resource(
        WorkerCategoriesResource,
        "/api/workers/categories",
    )

    # Worker profile and discovery
    api.add_resource(
        WorkerProfileResource,
        "/api/workers/profile",
    )
    api.add_resource(
        WorkerListResource,
        "/api/workers",
    )
    api.add_resource(
        WorkerDetailResource,
        "/api/workers/<int:worker_id>",
    )
    api.add_resource(
        WorkerReviewsResource,
        "/api/workers/<int:worker_id>/reviews",
    )

    # Worker availability
    api.add_resource(
        WorkerAvailabilityResource,
        "/api/worker/availability",
        "/api/worker/availability/<int:availability_id>",
    )

    # Customer bookings
    api.add_resource(
        BookingListResource,
        "/api/bookings",
    )
    api.add_resource(
        CustomerBookingCancelResource,
        "/api/bookings/<int:booking_id>",
    )
    api.add_resource(
        CustomerBookingDetailResource,
        "/api/bookings/<int:booking_id>",
    )
    api.add_resource(
        CustomerBookingConfirmResource,
        "/api/bookings/<int:booking_id>/confirm",
    )
    api.add_resource(
        CustomerReviewResource,
        "/api/bookings/<int:booking_id>/reviews",
    )

    # Worker bookings
    api.add_resource(
        WorkerBookingListResource,
        "/api/worker/bookings",
    )
    api.add_resource(
        WorkerBookingStatusResource,
        "/api/worker/bookings/<int:booking_id>",
    )
    api.add_resource(
        WorkerBookingDetailResource,
        "/api/worker/bookings/<int:booking_id>",
    )
    api.add_resource(
        WorkerBookingCompleteResource,
        "/api/worker/bookings/<int:booking_id>/complete",
    )

    # Admin worker management
    api.add_resource(
        PendingWorkersResource,
        "/api/admin/workers/pending",
    )
    api.add_resource(
        WorkerVerificationResource,
        "/api/admin/workers/<int:worker_id>/verification",
    )

    # Notifications
    api.add_resource(
        NotificationListResource,
        "/api/notifications",
    )
    api.add_resource(
        UnreadNotificationCountResource,
        "/api/notifications/unread-count",
    )
    api.add_resource(
        MarkNotificationReadResource,
        "/api/notifications/<int:notification_id>/read",
    )
    api.add_resource(
        MarkAllNotificationsReadResource,
        "/api/notifications/read-all",
    )

    # Root endpoint
    @app.route("/")
    def home():
        return {"message": "WorkConnect API is running"}

    # Database health check
    @app.route("/health/db")
    def database_health():
        db.session.execute(text("SELECT 1"))
        return {
            "message": "Database connection successful"
        }

    return app
