
from datetime import datetime, timedelta, timezone

from flask import request
from flask_jwt_extended import get_jwt_identity
from flask_restful import Resource

from app.extensions import db
from app.models.booking import Booking
from app.models.category import Category
from app.models.worker import Worker
from app.models.worker_availability import WorkerAvailability
from app.models.worker_category import WorkerCategory
from app.models.notification import Notification
from app.utils.auth import roles_required



LEGACY_BOOKING_DURATION_MINUTES = 60
BLOCKING_BOOKING_STATUSES = {"pending", "accepted"}


def booking_details(booking, worker_name=None, customer_name=None):
    scheduled_at = booking.scheduled_at

    details = {
        "id": booking.id,
        "customer_id": booking.customer_id,
        "worker_id": booking.worker_id,
        "service_description": booking.service_description,
        "scheduled_at": scheduled_at.isoformat(),
        "duration_minutes": booking.duration_minutes,
        "end_at": (
            (
                scheduled_at
                + timedelta(minutes=booking.duration_minutes)
            ).isoformat()
            if booking.duration_minutes is not None
            else None
        ),
        "agreed_price": (
            str(booking.agreed_price)
            if booking.agreed_price is not None
            else None
        ),
        "status": booking.status,
        "created_at": booking.created_at.isoformat(),
    }

    if worker_name is not None:
        details["worker_name"] = worker_name

    if customer_name is not None:
        details["customer_name"] = customer_name

    return details


class BookingListResource(Resource):
    @roles_required("customer")
    def post(self):
        data = request.get_json(silent=True) or {}

        worker_id = data.get("worker_id")
        category_id = data.get("category_id")
        scheduled_at_value = data.get("scheduled_at")
        agreed_price = data.get("agreed_price")

        if not all(
            value is not None
            for value in (worker_id, category_id, scheduled_at_value)
        ):
            return {
                "message": (
                    "worker_id, category_id and scheduled_at are required"
                )
            }, 400

        if (
            isinstance(worker_id, bool)
            or not isinstance(worker_id, int)
            or worker_id <= 0
        ):
            return {"message": "worker_id must be a positive integer"}, 400

        if (
            isinstance(category_id, bool)
            or not isinstance(category_id, int)
            or category_id <= 0
        ):
            return {
                "message": "category_id must be a positive integer"
            }, 400

        if not isinstance(scheduled_at_value, str):
            return {"message": "scheduled_at must be an ISO 8601 string"}, 400

        try:
            scheduled_at = datetime.fromisoformat(
                scheduled_at_value.replace("Z", "+00:00")
            )
        except ValueError:
            return {
                "message": "scheduled_at must be a valid ISO 8601 datetime"
            }, 400

        if (
            scheduled_at.tzinfo is None
            or scheduled_at.utcoffset() is None
        ):
            return {
                "message": (
                    "scheduled_at must include a timezone offset, "
                    "for example +03:00"
                )
            }, 400

        worker = db.session.get(Worker, worker_id)

        if not worker:
            return {"message": "Worker not found"}, 404

        if worker.verification_status != "approved":
            return {
                "message": "This worker is not available for booking"
            }, 400

        category = db.session.get(Category, category_id)

        if not category:
            return {"message": "Service category not found"}, 404

        worker_service = WorkerCategory.query.filter_by(
            worker_id=worker.id,
            category_id=category.id,
        ).first()

        if not worker_service:
            return {
                "message": "This worker does not offer the selected service"
            }, 400

        duration_minutes = worker_service.duration_minutes

        if (
            isinstance(duration_minutes, bool)
            or not isinstance(duration_minutes, int)
            or duration_minutes <= 0
        ):
            return {
                "message": (
                    "This service does not have a valid duration configured"
                )
            }, 400

        booking_end = scheduled_at + timedelta(
            minutes=duration_minutes
        )

        availability = WorkerAvailability.query.filter_by(
            worker_id=worker.id,
            day_of_week=scheduled_at.weekday(),
            is_available=True,
        ).first()

        if not availability:
            return {
                "message": "Worker is not available on the selected day"
            }, 400

        requested_start_time = scheduled_at.time().replace(tzinfo=None)
        requested_end_time = booking_end.time().replace(tzinfo=None)

        if (
            requested_start_time < availability.start_time
            or requested_end_time > availability.end_time
            or booking_end.date() != scheduled_at.date()
        ):
            return {
                "message": (
                    "The booking must fit completely within the "
                    "worker's available working hours"
                )
            }, 400

        requested_start_utc = scheduled_at.astimezone(timezone.utc)
        requested_end_utc = booking_end.astimezone(timezone.utc)

        existing_bookings = Booking.query.filter(
            Booking.worker_id == worker.id,
            Booking.status.in_(BLOCKING_BOOKING_STATUSES),
        ).all()

        for existing_booking in existing_bookings:
            existing_start = existing_booking.scheduled_at

            if existing_start.tzinfo is None:
                existing_start = existing_start.replace(
                    tzinfo=timezone.utc
                )

            existing_start_utc = existing_start.astimezone(timezone.utc)

            existing_duration = (
                existing_booking.duration_minutes
                if existing_booking.duration_minutes is not None
                else LEGACY_BOOKING_DURATION_MINUTES
            )

            existing_end_utc = existing_start_utc + timedelta(
                minutes=existing_duration
            )

            if (
                requested_start_utc < existing_end_utc
                and requested_end_utc > existing_start_utc
            ):
                return {
                    "message": (
                        "This time slot overlaps with another "
                        "pending or accepted booking"
                    )
                }, 409

        customer_id = int(get_jwt_identity())

        booking = Booking(
            customer_id=customer_id,
            worker_id=worker.id,
            service_description=category.name,
            scheduled_at=scheduled_at,
            duration_minutes=duration_minutes,
            agreed_price=agreed_price,
        )
        db.session.add(booking)
        db.session.flush()

        notification = Notification(
            user_id=worker.user_id,
            booking_id=booking.id,
            title="New booking request",
            message=(
                f"You have received a new booking request for "
                f"{category.name}."
            ),
            notification_type="booking_created",
        )

        db.session.add(notification)
        db.session.commit()
        return {
            "message": "Booking created successfully",
            "booking": booking_details(
                booking,
                worker_name=worker.user.full_name,
            ),
        }, 201

    @roles_required("customer")
    def get(self):
        customer_id = int(get_jwt_identity())

        bookings = Booking.query.filter_by(
            customer_id=customer_id
        ).order_by(
            Booking.created_at.desc()
        ).all()

        return {
            "bookings": [
                booking_details(
                    booking,
                    worker_name=booking.worker.user.full_name,
                )
                for booking in bookings
            ]
        }, 200


class WorkerBookingListResource(Resource):
    @roles_required("worker")
    def get(self):
        user_id = int(get_jwt_identity())

        worker = Worker.query.filter_by(
            user_id=user_id
        ).first()

        if not worker:
            return {"message": "Worker profile not found"}, 404

        bookings = Booking.query.filter_by(
            worker_id=worker.id
        ).order_by(
            Booking.created_at.desc()
        ).all()

        return {
            "bookings": [
                booking_details(
                    booking,
                    customer_name=booking.customer.full_name,
                )
                for booking in bookings
            ]
        }, 200


class WorkerBookingStatusResource(Resource):
    @roles_required("worker")
    def patch(self, booking_id):
        data = request.get_json() or {}
        status = data.get("status")

        if status not in {"accepted", "rejected"}:
            return {
                "message": "status must be accepted or rejected"
            }, 400

        user_id = int(get_jwt_identity())

        worker = Worker.query.filter_by(
            user_id=user_id
        ).first()

        if not worker:
            return {"message": "Worker profile not found"}, 404

        booking = db.session.get(Booking, booking_id)

        if not booking or booking.worker_id != worker.id:
            return {"message": "Booking not found"}, 404

        if booking.status != "pending":
            return {
                "message": "Only pending bookings can be updated"
            }, 400

        booking.status = status

        notification = Notification(
            user_id=booking.customer_id,
            booking_id=booking.id,
            title=(
                "Booking accepted"
                if status == "accepted"
                else "Booking declined"
            ),
            message=(
                f"Your booking for {booking.service_description} "
                f"has been {status} by the worker."
            ),
            notification_type=f"booking_{status}",
        )

        db.session.add(notification)
        db.session.commit()
        return {
            "message": f"Booking {status} successfully",
            "booking": {
                "id": booking.id,
                "status": booking.status,
            },
        }, 200


class CustomerBookingCancelResource(Resource):
    @roles_required("customer")
    def delete(self, booking_id):
        customer_id = int(get_jwt_identity())

        booking = db.session.get(Booking, booking_id)

        if not booking or booking.customer_id != customer_id:
            return {"message": "Booking not found"}, 404

        if booking.status != "pending":
            return {
                "message": "Only pending bookings can be cancelled"
            }, 400

        booking.status = "cancelled"
        db.session.commit()

        return {
            "message": "Booking cancelled successfully",
            "booking": {
                "id": booking.id,
                "status": booking.status,
            },
        }, 200


class CustomerBookingDetailResource(Resource):
    @roles_required("customer")
    def get(self, booking_id):
        customer_id = int(get_jwt_identity())

        booking = db.session.get(Booking, booking_id)

        if not booking or booking.customer_id != customer_id:
            return {"message": "Booking not found"}, 404

        return {
            "booking": booking_details(
                booking,
                worker_name=booking.worker.user.full_name,
            )
        }, 200


class WorkerBookingDetailResource(Resource):
    @roles_required("worker")
    def get(self, booking_id):
        user_id = int(get_jwt_identity())

        worker = Worker.query.filter_by(
            user_id=user_id
        ).first()

        if not worker:
            return {"message": "Worker profile not found"}, 404

        booking = db.session.get(Booking, booking_id)

        if not booking or booking.worker_id != worker.id:
            return {"message": "Booking not found"}, 404

        return {
            "booking": booking_details(
                booking,
                customer_name=booking.customer.full_name,
            )
        }, 200


class WorkerBookingCompleteResource(Resource):
    @roles_required("worker")
    def patch(self, booking_id):
        user_id = int(get_jwt_identity())

        worker = Worker.query.filter_by(
            user_id=user_id
        ).first()

        if not worker:
            return {"message": "Worker profile not found"}, 404

        booking = db.session.get(Booking, booking_id)

        if not booking or booking.worker_id != worker.id:
            return {"message": "Booking not found"}, 404

        if booking.status != "accepted":
            return {
                "message": "Only accepted bookings can be completed"
            }, 400

        booking.status = "completed"
        db.session.commit()

        return {
            "message": "Booking completed successfully",
            "booking": {
                "id": booking.id,
                "status": booking.status,
            },
        }, 200


class CustomerBookingConfirmResource(Resource):
    @roles_required("customer")
    def patch(self, booking_id):
        customer_id = int(get_jwt_identity())

        booking = db.session.get(Booking, booking_id)

        if not booking or booking.customer_id != customer_id:
            return {"message": "Booking not found"}, 404

        if booking.status != "completed":
            return {
                "message": "Only completed bookings can be confirmed"
            }, 400

        booking.status = "confirmed"
        db.session.commit()

        return {
            "message": "Booking confirmed successfully",
            "booking": {
                "id": booking.id,
                "status": booking.status,
            },
        }, 200
