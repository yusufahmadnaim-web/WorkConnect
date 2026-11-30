
from flask import request
from flask_jwt_extended import get_jwt_identity
from flask_restful import Resource

from app.extensions import db
from app.models.category import Category
from app.models.worker_category import WorkerCategory
from app.models.worker import Worker
from app.utils.auth import roles_required


class CategoryListResource(Resource):
    def get(self):
        categories = Category.query.order_by(Category.name.asc()).all()

        return {
            "categories": [
                {
                    "id": category.id,
                    "name": category.name,
                    "description": category.description,
                }
                for category in categories
            ]
        }, 200

    @roles_required("admin")
    def post(self):
        data = request.get_json() or {}

        name = data.get("name")
        description = data.get("description")

        if not name:
            return {
                "message": "Category name is required"
            }, 400

        name = name.strip()

        existing_category = Category.query.filter_by(
            name=name
        ).first()

        if existing_category:
            return {
                "message": "Category already exists"
            }, 409

        category = Category(
            name=name,
            description=description,
        )

        db.session.add(category)
        db.session.commit()

        return {
            "message": "Category created successfully",
            "category": {
                "id": category.id,
                "name": category.name,
                "description": category.description,
            },
        }, 201


class WorkerCategoriesResource(Resource):
    @roles_required("worker")
    def post(self):
        data = request.get_json() or {}

        services = data.get("services")

        if not isinstance(services, list) or not services:
            return {
                "message": "services must be a non-empty list"
            }, 400

        validated_services = []
        category_ids = set()

        for service in services:
            if not isinstance(service, dict):
                return {
                    "message": "Each service must be an object"
                }, 400

            category_id = service.get("category_id")
            duration_minutes = service.get("duration_minutes")

            if (
                isinstance(category_id, bool)
                or not isinstance(category_id, int)
                or category_id <= 0
            ):
                return {
                    "message": "Each category_id must be a positive integer"
                }, 400

            if category_id in category_ids:
                return {
                    "message": "Duplicate category IDs are not allowed"
                }, 400

            if (
                isinstance(duration_minutes, bool)
                or not isinstance(duration_minutes, int)
                or not 15 <= duration_minutes <= 1440
            ):
                return {
                    "message": (
                        "duration_minutes must be an integer "
                        "between 15 and 1440"
                    )
                }, 400

            category_ids.add(category_id)

            validated_services.append({
                "category_id": category_id,
                "duration_minutes": duration_minutes,
            })

        user_id = int(get_jwt_identity())

        worker = Worker.query.filter_by(
            user_id=user_id
        ).first()

        if not worker:
            return {
                "message": "Worker profile not found"
            }, 404

        categories = Category.query.filter(
            Category.id.in_(category_ids)
        ).all()

        if len(categories) != len(category_ids):
            return {
                "message": "One or more categories do not exist"
            }, 404

        category_map = {
            category.id: category
            for category in categories
        }

        existing_assignments = {
            assignment.category_id: assignment
            for assignment in WorkerCategory.query.filter_by(
                worker_id=worker.id
            ).all()
        }

        for service in validated_services:
            category_id = service["category_id"]
            duration_minutes = service["duration_minutes"]

            assignment = existing_assignments.get(category_id)

            if assignment:
                assignment.duration_minutes = duration_minutes
            else:
                assignment = WorkerCategory(
                    worker_id=worker.id,
                    category_id=category_id,
                    duration_minutes=duration_minutes,
                )

                db.session.add(assignment)

        db.session.commit()

        all_assignments = WorkerCategory.query.filter_by(
            worker_id=worker.id
        ).all()

        return {
            "message": "Worker services updated successfully",
            "services": [
                {
                    "category_id": assignment.category_id,
                    "name": (
                        category_map[assignment.category_id].name
                        if assignment.category_id in category_map
                        else Category.query.get(
                            assignment.category_id
                        ).name
                    ),
                    "duration_minutes": assignment.duration_minutes,
                }
                for assignment in all_assignments
            ],
        }, 200
