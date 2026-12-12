
from flask_jwt_extended import jwt_required, get_jwt_identity
from flask_restful import Resource

from app.extensions import db
from app.models.notification import Notification


class NotificationListResource(Resource):
    @jwt_required()
    def get(self):
        user_id = int(get_jwt_identity())

        notifications = (
            Notification.query
            .filter_by(user_id=user_id)
            .order_by(Notification.created_at.desc())
            .all()
        )

        return {
            "notifications": [
                {
                    "id": notification.id,
                    "booking_id": notification.booking_id,
                    "title": notification.title,
                    "message": notification.message,
                    "notification_type": notification.notification_type,
                    "is_read": notification.is_read,
                    "created_at": notification.created_at.isoformat(),
                }
                for notification in notifications
            ],
            "total": len(notifications),
        }, 200


class UnreadNotificationCountResource(Resource):
    @jwt_required()
    def get(self):
        user_id = int(get_jwt_identity())

        unread_count = Notification.query.filter_by(
            user_id=user_id,
            is_read=False,
        ).count()

        return {"unread_count": unread_count}, 200


class MarkNotificationReadResource(Resource):
    @jwt_required()
    def patch(self, notification_id):
        user_id = int(get_jwt_identity())

        notification = Notification.query.filter_by(
            id=notification_id,
            user_id=user_id,
        ).first()

        if not notification:
            return {"message": "Notification not found"}, 404

        notification.is_read = True
        db.session.commit()

        return {
            "message": "Notification marked as read",
            "notification_id": notification.id,
            "is_read": notification.is_read,
        }, 200


class MarkAllNotificationsReadResource(Resource):
    @jwt_required()
    def patch(self):
        user_id = int(get_jwt_identity())

        Notification.query.filter_by(
            user_id=user_id,
            is_read=False,
        ).update(
            {"is_read": True},
            synchronize_session=False,
        )

        db.session.commit()

        return {
            "message": "All notifications marked as read"
        }, 200
