from flask import Flask
from app.routes.bookings import CustomerBookingConfirmResource
from sqlalchemy import text
from app.routes.reviews import CustomerReviewResource
from app.routes.availability import WorkerAvailabilityResource



from app.config import Config
from app.extensions import db, migrate, jwt, cors
from app.models.user import User
from app.models.booking import Booking
from flask_restful import Api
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
    WorkerBookingCompleteResource,
    WorkerBookingDetailResource,
    CustomerBookingConfirmResource,
    WorkerBookingListResource,
    WorkerBookingStatusResource,
)
from app.models import User, Worker, Category, WorkerCategory
from app.routes.auth import (
    RegisterResource,
    LoginResource,
    MeResource,
)

from app.routes.categories import (
    CategoryListResource,
    WorkerCategoriesResource,
)



from app.routes.workers import (
    WorkerProfileResource,
    WorkerListResource,
    WorkerReviewsResource,
)



from app.routes.admin_workers import (
    PendingWorkersResource,
    WorkerVerificationResource,
)

def create_app():
    app = Flask(__name__)

    app.config.from_object(Config)

    db.init_app(app)
    migrate.init_app(app, db)
    jwt.init_app(app)
    cors.init_app(app)


    api = Api(app)

    api.add_resource(RegisterResource, "/api/auth/register")
    api.add_resource(LoginResource, "/api/auth/login")
    api.add_resource(MeResource, "/api/auth/me")
    api.add_resource(
    WorkerProfileResource,
    "/api/workers/profile",
)

    api.add_resource(
    CategoryListResource,
    "/api/categories",
)
    api.add_resource(
    WorkerAvailabilityResource,
    "/api/worker/availability",
    "/api/worker/availability/<int:availability_id>",
)

    api.add_resource(
    WorkerCategoriesResource,
    "/api/workers/categories",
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
    WorkerBookingListResource,
    "/api/worker/bookings",
)

    api.add_resource(
    WorkerBookingStatusResource,
    "/api/worker/bookings/<int:booking_id>",
)
    api.add_resource(
    CustomerReviewResource,
    "/api/bookings/<int:booking_id>/reviews",
)


    api.add_resource(
    BookingListResource,
    "/api/bookings",
)

    api.add_resource(
    PendingWorkersResource,
    "/api/admin/workers/pending",
)
    api.add_resource(
    WorkerReviewsResource,
    "/api/workers/<int:worker_id>/reviews",
)

    api.add_resource(
    WorkerVerificationResource,
    "/api/admin/workers/<int:worker_id>/verification",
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
    WorkerBookingDetailResource,
    "/api/worker/bookings/<int:booking_id>",
)
    api.add_resource(
    WorkerBookingCompleteResource,
    "/api/worker/bookings/<int:booking_id>/complete",
)
    api.add_resource(
    CustomerBookingConfirmResource,
    "/api/bookings/<int:booking_id>/confirm",
)



    @app.route("/")
    def home():
        return {"message": "WorkConnect API is running"}

    @app.route("/health/db")
    def database_health():
        db.session.execute(text("SELECT 1"))
        return {"message": "Database connection successful"}

    return app