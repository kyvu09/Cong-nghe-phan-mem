import hashlib
from datetime import date
from sqlalchemy import func, extract
from RestaurantApp import db, utils
from RestaurantApp.models import User, Notification, Invoice


def auth_user(username, password):
    pw = hashlib.md5(password.strip().encode("utf-8")).hexdigest()
    return User.query.filter(
        User.username == username.strip(),
        User.password == pw,
        User.active == True
    ).first()


def get_user_by_id(user_id):
    return db.session.get(User, int(user_id))

from RestaurantApp.models import (
    Category, Dish, DiningTable, TableStatus,
    Order, OrderStatus, OrderDetail, ItemStatus
)


def load_categories():
    return Category.query.order_by(Category.name).all()


def load_dishes(q=None, cate_id=None):
    query = Dish.query.filter(Dish.active == True)
    if q:
        query = query.filter(Dish.name.contains(q.strip()))
    if cate_id:
        query = query.filter(Dish.category_id == int(cate_id))
    return query.order_by(Dish.category_id, Dish.name).all()


def load_tables():
    return DiningTable.query.order_by(DiningTable.table_number).all()


def get_table_by_id(table_id):
    return db.session.get(DiningTable, int(table_id))


def get_open_order_by_table(table_id):
    return Order.query.filter(
        Order.table_id == table_id,
        Order.status == OrderStatus.OPEN
    ).first()


def get_or_create_open_order(table_id, waiter_id):
    order = get_open_order_by_table(table_id)
    if not order:
        table = get_table_by_id(table_id)
        order = Order(table_id=table.id, waiter_id=waiter_id, status=OrderStatus.OPEN)
        table.status = TableStatus.OCCUPIED
        db.session.add(order)
        db.session.flush()
    return order


def add_item_to_table_order(table_id, waiter_id, dish_id, quantity=1, note=""):
    quantity = int(quantity)
    if quantity <= 0:
        return None

    dish = db.session.get(Dish, int(dish_id))
    if not dish or not dish.active:
        return None

    order = get_or_create_open_order(table_id, waiter_id)
    note = (note or "").strip()

    detail = OrderDetail.query.filter(
        OrderDetail.order_id == order.id,
        OrderDetail.dish_id == dish.id
    ).first()

    if detail:

        detail.quantity += quantity
        if note:
            detail.note = f"{detail.note}; {note}" if detail.note else note

        if detail.status == ItemStatus.COMPLETED:
            detail.status = ItemStatus.PENDING
    else:
        detail = OrderDetail(
            order_id=order.id,
            dish_id=dish.id,
            quantity=quantity,
            served_quantity=0,
            unit_price=dish.price,
            note=note,
            status=ItemStatus.PENDING,
        )
        db.session.add(detail)

    db.session.commit()
    return order

def get_pending_kitchen_items():
    items = (
        OrderDetail.query.join(Order)
        .filter(
            Order.status == OrderStatus.OPEN,
            OrderDetail.status != ItemStatus.COMPLETED,
        )
        .order_by(OrderDetail.updated_at.asc())
        .all()
    )
    return [d for d in items if d.pending_quantity > 0]


def update_kitchen_item_status(detail_id, new_status_str):
    detail = db.session.get(OrderDetail, int(detail_id))
    if not detail:
        return None

    new_status = ItemStatus[new_status_str]
    detail.status = new_status

    if new_status == ItemStatus.COMPLETED:
        cooked = detail.pending_quantity or detail.quantity
        detail.served_quantity = detail.quantity
        msg = f"Bàn {detail.order.table.table_number} - {detail.dish.name} (x{cooked}) đã chế biến xong!"
        db.session.add(Notification(order_detail_id=detail.id, message=msg))

    db.session.commit()
    return detail


def get_unread_notifications():
    return Notification.query.filter_by(is_read=False).order_by(Notification.created_at.desc()).all()


def mark_notification_read(noti_id):
    noti = db.session.get(Notification, int(noti_id))
    if noti:
        noti.is_read = True
        db.session.commit()


def load_open_orders():
    return Order.query.filter_by(status=OrderStatus.OPEN).order_by(Order.created_at.asc()).all()


def load_recent_invoices(limit=10):
    return Invoice.query.order_by(Invoice.created_at.desc()).limit(limit).all()


def get_order_by_id(order_id):
    return db.session.get(Order, int(order_id))


def pay_order(order_id, cashier_id):
    order = get_order_by_id(order_id)
    if not order or not order.details:
        return None
    if order.status == OrderStatus.PAID:
        return order.invoice

    bill = utils.calculate_bill(order.details)
    invoice = Invoice(
        order_id=order.id,
        cashier_id=cashier_id,
        subtotal=bill["subtotal"],
        discount=bill["discount"],
        vat=bill["vat"],
        total_amount=bill["total_amount"],
    )
    order.status = OrderStatus.PAID
    order.table.status = TableStatus.AVAILABLE  # Trả bàn về trạng thái Trống

    db.session.add(invoice)
    db.session.commit()
    return invoice


def get_revenue_stats(mode="day", date_str=None, month_str=None):
    today = date.today()

    inv_query = db.session.query(
        func.coalesce(func.sum(Invoice.total_amount), 0),
        func.count(Invoice.id),
    )

    dish_query = (
        db.session.query(
            Dish.code,
            Dish.name,
            func.sum(OrderDetail.quantity).label("total_qty"),
            func.sum(OrderDetail.quantity * OrderDetail.unit_price).label("total_rev"),
        )
        .join(OrderDetail, OrderDetail.dish_id == Dish.id)
        .join(Order, Order.id == OrderDetail.order_id)
        .join(Invoice, Invoice.order_id == Order.id)
    )

    if mode == "month":
        year, month = map(int, month_str.split("-")) if month_str else (today.year, today.month)
        inv_query = inv_query.filter(
            extract("year", Invoice.created_at) == year,
            extract("month", Invoice.created_at) == month,
        )
        dish_query = dish_query.filter(
            extract("year", Invoice.created_at) == year,
            extract("month", Invoice.created_at) == month,
        )
    else:
        target = date_str or today.isoformat()
        inv_query = inv_query.filter(func.date(Invoice.created_at) == target)
        dish_query = dish_query.filter(func.date(Invoice.created_at) == target)

    total_revenue, total_invoices = inv_query.first()
    top_dishes = (
        dish_query.group_by(Dish.id, Dish.code, Dish.name)
        .order_by(func.sum(OrderDetail.quantity).desc())
        .all()
    )

    return {
        "total_revenue": float(total_revenue or 0),
        "total_invoices": int(total_invoices or 0),
        "top_dishes": top_dishes,
    }