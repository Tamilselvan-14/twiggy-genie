from datetime import datetime, timedelta, timezone
from typing import Dict, List
from sqlalchemy.orm import Session

from backend.app.config import get_settings
from backend.app.models.models import Order, OrderStatusHistory

ORDER_FLOW: List[str] = [
    "PLACED",
    "ACCEPTED",
    "PREPARING",
    "OUT_FOR_DELIVERY",
    "DELIVERED",
]

CANCELLABLE_STATUSES = {"PLACED", "ACCEPTED"}

STATUS_NOTES: Dict[str, str] = {
    "PLACED": "Order placed and awaiting restaurant confirmation (simulated).",
    "ACCEPTED": "Restaurant accepted your order (simulated).",
    "PREPARING": "Kitchen is preparing your dishes (simulated).",
    "OUT_FOR_DELIVERY": "Delivery partner picked up your order (simulated).",
    "DELIVERED": "Order delivered! Enjoy your meal (simulated).",
    "CANCELLED": "Order was cancelled by user.",
}


def _ensure_aware(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt


def advance_order_status_if_due(db: Session, order: Order) -> Order:
    """
    Deterministic, restart-safe order status simulator.
    Advances order status based on elapsed time since order.created_at
    using ORDER_SIMULATOR_STEP_SECONDS per stage.
    """
    if order.status in ("DELIVERED", "CANCELLED"):
        return order

    settings = get_settings()
    step_seconds = max(5, settings.ORDER_SIMULATOR_STEP_SECONDS)
    now = datetime.now(timezone.utc)
    created = _ensure_aware(order.created_at)
    elapsed = (now - created).total_seconds()

    target_idx = min(len(ORDER_FLOW) - 1, int(elapsed // step_seconds))
    current_idx = ORDER_FLOW.index(order.status) if order.status in ORDER_FLOW else 0

    if target_idx > current_idx:
        for idx in range(current_idx + 1, target_idx + 1):
            new_status = ORDER_FLOW[idx]
            stage_time = created + timedelta(seconds=idx * step_seconds)
            order.status = new_status
            order.updated_at = stage_time
            db.add(
                OrderStatusHistory(
                    order_id=order.id,
                    status=new_status,
                    note=STATUS_NOTES[new_status],
                    timestamp=stage_time,
                )
            )
        db.commit()
        db.refresh(order)

    return order
