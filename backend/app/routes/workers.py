
from decimal import Decimal, InvalidOperation
import math

from flask import request
from flask_jwt_extended import get_jwt_identity
from flask_restful import Resource

from app.extensions import db
from app.models.worker import Worker
from app.models.category import Category
from app.models.user import User
from app.models.review import Review
from app.utils.auth import roles_required


class WorkerProfileResource(Resource):
    @roles_required("worker")
    def post(self):
        data = request.get_json() or {}

        user_id = int(get_jwt_identity())

        existing_profile = Worker.query.filter_by(
            user_id=user_id
        ).first()

        if existing_profile:
            return {
                "message": "Worker profile already exists"
            }, 409

        worker = Worker(
            user_id=user_id,
            bio=data.get("bio"),
            phone=data.get("phone"),
            location=data.get("location"),
            experience_years=data.get("experience_years"),
            hourly_rate=data.get("hourly_rate"),
        )

        db.session.add(worker)
        db.session.commit()

        return {
            "message": "Worker profile created successfully",
            "worker": {
                "id": worker.id,
                "user_id": worker.user_id,
                "bio": worker.bio,
                "phone": worker.phone,
                "location": worker.location,
                "experience_years": worker.experience_years,
                "hourly_rate": (
                    str(worker.hourly_rate)
                    if worker.hourly_rate is not None
                    else None
                ),
                "verification_status": worker.verification_status,
            },
        }, 201

    @roles_required("worker")
    def get(self):
        user_id = int(get_jwt_identity())

        worker = Worker.query.filter_by(
            user_id=user_id
        ).first()

        if not worker:
            return {
                "message": "Worker profile not found"
            }, 404

        return {
            "worker": {
                "id": worker.id,
                "user_id": worker.user_id,
                "bio": worker.bio,
                "phone": worker.phone,
                "location": worker.location,
                "experience_years": worker.experience_years,
                "hourly_rate": (
                    str(worker.hourly_rate)
                    if worker.hourly_rate is not None
                    else None
                ),
                "verification_status": worker.verification_status,
            }
        }, 200


class WorkerListResource(Resource):
    def get(self):
        # Read search and filter parameters.
        search = request.args.get("search", "").strip()
        category_name = request.args.get("category", "").strip()
        location = request.args.get("location", "").strip()

        min_price_raw = request.args.get("min_price")
        max_price_raw = request.args.get("max_price")
        min_rating_raw = request.args.get("min_rating")

        sort_by = request.args.get("sort_by", "newest").strip().lower()

        # Validate pagination.
        try:
            page = int(request.args.get("page", 1))
            per_page = int(request.args.get("per_page", 10))
        except ValueError:
            return {
                "message": "Page and per_page must be integers"
            }, 400

        if page < 1 or per_page < 1 or per_page > 50:
            return {
                "message": "Page must be positive and per_page must be between 1 and 50"
            }, 400

        # Validate price filters.
        min_price = None
        max_price = None

        try:
            if min_price_raw is not None:
                min_price = Decimal(min_price_raw)

            if max_price_raw is not None:
                max_price = Decimal(max_price_raw)

        except (InvalidOperation, ValueError):
            return {
                "message": "Price filters must be valid numbers"
            }, 400

        if (
            (min_price is not None and (
                not min_price.is_finite() or min_price < 0
            ))
            or
            (max_price is not None and (
                not max_price.is_finite() or max_price < 0
            ))
        ):
            return {
                "message": "Price filters must be finite, non-negative numbers"
            }, 400

        if (
            min_price is not None
            and max_price is not None
            and min_price > max_price
        ):
            return {
                "message": "min_price cannot be greater than max_price"
            }, 400

        # Validate minimum rating.
        min_rating = None

        if min_rating_raw is not None:
            try:
                min_rating = float(min_rating_raw)
            except ValueError:
                return {
                    "message": "min_rating must be a valid number"
                }, 400

            if (
                not math.isfinite(min_rating)
                or min_rating < 0
                or min_rating > 5
            ):
                return {
                    "message": "min_rating must be between 0 and 5"
                }, 400

        # Validate sorting option.
        allowed_sorts = {
            "newest",
            "price_asc",
            "price_desc",
            "rating_desc",
            "experience_desc",
        }

        if sort_by not in allowed_sorts:
            return {
                "message": (
                    "Invalid sort_by. Choose: newest, price_asc, "
                    "price_desc, rating_desc, experience_desc"
                )
            }, 400

        # Calculate review statistics for each worker.
        review_stats = (
            db.session.query(
                Review.worker_id.label("worker_id"),
                db.func.avg(Review.rating).label("average_rating"),
                db.func.count(Review.id).label("total_reviews"),
            )
            .group_by(Review.worker_id)
            .subquery()
        )

        average_rating = db.func.coalesce(
            review_stats.c.average_rating,
            0.0,
        )

        total_reviews = db.func.coalesce(
            review_stats.c.total_reviews,
            0,
        )

        # Build the worker search query.
        query = (
            db.session.query(
                Worker,
                average_rating.label("average_rating"),
                total_reviews.label("total_reviews"),
            )
            .join(User, Worker.user_id == User.id)
            .outerjoin(
                review_stats,
                review_stats.c.worker_id == Worker.id,
            )
            .filter(Worker.verification_status == "approved")
        )

        # Search worker names and biographies.
        if search:
            search_pattern = f"%{search}%"

            query = query.filter(
                db.or_(
                    User.full_name.ilike(search_pattern),
                    Worker.bio.ilike(search_pattern),
                )
            )

        # Filter by service category.
        if category_name:
            query = query.filter(
                Worker.categories.any(
                    db.func.lower(Category.name)
                    == category_name.lower()
                )
            )

        # Filter by location.
        if location:
            query = query.filter(
                Worker.location.ilike(f"%{location}%")
            )

        # Filter by hourly rate.
        if min_price is not None:
            query = query.filter(
                Worker.hourly_rate >= min_price
            )

        if max_price is not None:
            query = query.filter(
                Worker.hourly_rate <= max_price
            )

        # Filter by minimum average rating.
        if min_rating is not None:
            query = query.filter(
                average_rating >= min_rating
            )

        # Calculate total matching workers before pagination.
        total = query.order_by(None).count()

        # Apply sorting.
        if sort_by == "price_asc":
            query = query.order_by(
                Worker.hourly_rate.is_(None).asc(),
                Worker.hourly_rate.asc(),
            )

        elif sort_by == "price_desc":
            query = query.order_by(
                Worker.hourly_rate.is_(None).asc(),
                Worker.hourly_rate.desc(),
            )

        elif sort_by == "rating_desc":
            query = query.order_by(
                average_rating.desc(),
                total_reviews.desc(),
            )

        elif sort_by == "experience_desc":
            query = query.order_by(
                Worker.experience_years.is_(None).asc(),
                Worker.experience_years.desc(),
            )

        else:
            query = query.order_by(
                Worker.created_at.desc()
            )

        # Apply pagination.
        results = (
            query
            .offset((page - 1) * per_page)
            .limit(per_page)
            .all()
        )

        workers = []

        for worker, rating, review_count in results:
            workers.append({
                "id": worker.id,
                "user_id": worker.user_id,
                "full_name": worker.user.full_name,
                "bio": worker.bio,
                "phone": worker.phone,
                "location": worker.location,
                "experience_years": worker.experience_years,
                "hourly_rate": (
                    str(worker.hourly_rate)
                    if worker.hourly_rate is not None
                    else None
                ),
                "verification_status": worker.verification_status,
                "average_rating": round(float(rating), 2),
                "total_reviews": int(review_count),
                "categories": [
                    {
                        "id": category.id,
                        "name": category.name,
                    }
                    for category in worker.categories
                ],
            })

        pages = math.ceil(total / per_page) if total else 0

        return {
            "workers": workers,
            "pagination": {
                "total": total,
                "page": page,
                "per_page": per_page,
                "pages": pages,
                "has_next": page < pages,
                "has_prev": page > 1 and pages > 0,
            },
        }, 200


class WorkerReviewsResource(Resource):
    def get(self, worker_id):
        worker = db.session.get(Worker, worker_id)

        if not worker:
            return {"message": "Worker not found"}, 404

        reviews = Review.query.filter_by(
            worker_id=worker_id
        ).order_by(
            Review.created_at.desc()
        ).all()

        total_reviews = len(reviews)

        average_rating = (
            round(
                sum(review.rating for review in reviews) / total_reviews,
                2,
            )
            if total_reviews > 0
            else 0
        )

        return {
            "worker": {
                "id": worker.id,
                "full_name": worker.user.full_name,
                "average_rating": average_rating,
                "total_reviews": total_reviews,
            },
            "reviews": [
                {
                    "id": review.id,
                    "booking_id": review.booking_id,
                    "customer_name": review.customer.full_name,
                    "rating": review.rating,
                    "comment": review.comment,
                    "created_at": review.created_at.isoformat(),
                }
                for review in reviews
            ],
        }, 200


class WorkerDetailResource(Resource):
    def get(self, worker_id):
        from app.models.worker_category import WorkerCategory
        from app.models.worker_availability import WorkerAvailability

        # Only approved workers are publicly accessible.
        worker = Worker.query.filter_by(
            id=worker_id,
            verification_status="approved",
        ).first()

        if not worker:
            return {
                "message": "Worker not found"
            }, 404

        # Calculate worker rating statistics.
        rating_stats = db.session.query(
            db.func.avg(Review.rating),
            db.func.count(Review.id),
        ).filter(
            Review.worker_id == worker.id
        ).first()

        average_rating = (
            round(float(rating_stats[0]), 2)
            if rating_stats[0] is not None
            else 0
        )

        total_reviews = rating_stats[1] or 0

        # Retrieve services and their expected durations.
        services = (
            db.session.query(WorkerCategory, Category)
            .join(
                Category,
                WorkerCategory.category_id == Category.id,
            )
            .filter(
                WorkerCategory.worker_id == worker.id
            )
            .all()
        )

        # Retrieve weekly availability.
        availability_records = WorkerAvailability.query.filter_by(
            worker_id=worker.id
        ).order_by(
            WorkerAvailability.day_of_week.asc()
        ).all()

        day_names = [
            "Monday",
            "Tuesday",
            "Wednesday",
            "Thursday",
            "Friday",
            "Saturday",
            "Sunday",
        ]

        # Retrieve the five most recent reviews.
        recent_reviews = Review.query.filter_by(
            worker_id=worker.id
        ).order_by(
            Review.created_at.desc()
        ).limit(5).all()

        return {
            "worker": {
                "id": worker.id,
                "full_name": worker.user.full_name,
                "bio": worker.bio,
                "location": worker.location,
                "experience_years": worker.experience_years,
                "hourly_rate": (
                    str(worker.hourly_rate)
                    if worker.hourly_rate is not None
                    else None
                ),
                "verification_status": worker.verification_status,

                "rating": {
                    "average_rating": average_rating,
                    "total_reviews": total_reviews,
                },

                "services": [
                    {
                        "category_id": category.id,
                        "category_name": category.name,
                        "description": category.description,
                        "duration_minutes": service.duration_minutes,
                    }
                    for service, category in services
                ],

                "availability": [
                    {
                        "day": day_names[item.day_of_week],
                        "day_of_week": item.day_of_week,
                        "start_time": item.start_time.strftime("%H:%M"),
                        "end_time": item.end_time.strftime("%H:%M"),
                        "is_available": item.is_available,
                    }
                    for item in availability_records
                ],

                "recent_reviews": [
                    {
                        "id": review.id,
                        "customer_name": review.customer.full_name,
                        "rating": review.rating,
                        "comment": review.comment,
                        "created_at": review.created_at.isoformat(),
                    }
                    for review in recent_reviews
                ],
            }
        }, 200
