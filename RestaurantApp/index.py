from flask import render_template, request, redirect, url_for
from flask_login import login_user, logout_user, current_user
from RestaurantApp import app, db, login, dao, utils
from RestaurantApp.models import UserRole
from RestaurantApp.utils import role_required

STATUS_LABELS = {
    "PENDING": "Chờ nấu",
    "COOKING": "Đang nấu",
    "COMPLETED": "Hoàn tất",
}


@login.user_loader
def load_user(user_id):
    return dao.get_user_by_id(user_id)


@app.context_processor
def common_attributes():
    notis = []
    if current_user.is_authenticated and current_user.role in (UserRole.WAITER, UserRole.ADMIN):
        notis = dao.get_unread_notifications()
    return {
        "status_labels": STATUS_LABELS,
        "unread_notis": notis,
    }


def redirect_by_role(user):
    if user.role == UserRole.ADMIN:
        return redirect("/admin")
    if user.role == UserRole.WAITER:
        return redirect(url_for("waiter_tables"))
    if user.role == UserRole.KITCHEN:
        return redirect(url_for("kitchen_dashboard"))
    if user.role == UserRole.CASHIER:
        return redirect(url_for("cashier_dashboard"))
    return redirect(url_for("login_my_user"))


@app.route("/")
def home():
    if current_user.is_authenticated:
        return redirect_by_role(current_user)
    return redirect(url_for("login_my_user"))


@app.route("/login", methods=["GET", "POST"])
def login_my_user():
    if current_user.is_authenticated:
        return redirect_by_role(current_user)

    err_msg = None
    if request.method == "POST":
        u = dao.auth_user(
            username=request.form.get("username", ""),
            password=request.form.get("password", ""),
        )
        if u:
            login_user(u)
            return redirect_by_role(u)
        err_msg = "Tài khoản hoặc mật khẩu chưa đúng!"

    return render_template("login.html", err_msg=err_msg)


@app.route("/logout")
def logout_my_user():
    logout_user()
    return redirect(url_for("login_my_user"))

@app.route("/waiter")
@role_required(UserRole.WAITER, UserRole.ADMIN)
def waiter_tables():
    return render_template("waiter/tables.html", tables=dao.load_tables())


@app.route("/waiter/table/<int:table_id>")
@role_required(UserRole.WAITER, UserRole.ADMIN)
def waiter_order_page(table_id):
    table = dao.get_table_by_id(table_id)
    if not table:
        return redirect(url_for("waiter_tables"))

    q = request.args.get("q")
    cate_id = request.args.get("cate_id")
    order = dao.get_open_order_by_table(table_id)
    return render_template(
        "waiter/order.html",
        table=table,
        order=order,
        categories=dao.load_categories(),
        dishes=dao.load_dishes(q=q, cate_id=cate_id),
    )


@app.route("/waiter/table/<int:table_id>/add", methods=["POST"])
@role_required(UserRole.WAITER, UserRole.ADMIN)
def waiter_add_item(table_id):
    dish_id = request.form.get("dish_id")
    quantity = request.form.get("quantity", 1)
    note = request.form.get("note", "")
    dao.add_item_to_table_order(
        table_id=table_id,
        waiter_id=current_user.id,
        dish_id=dish_id,
        quantity=quantity,
        note=note,
    )
    return redirect(url_for("waiter_order_page", table_id=table_id))


@app.route("/kitchen")
@role_required(UserRole.KITCHEN, UserRole.ADMIN)
def kitchen_dashboard():
    items = dao.get_pending_kitchen_items()
    return render_template("kitchen/index.html", items=items)


@app.route("/kitchen/update/<int:detail_id>", methods=["POST"])
@role_required(UserRole.KITCHEN, UserRole.ADMIN)
def kitchen_update_status(detail_id):
    new_status = request.form.get("status")
    if new_status in ("COOKING", "COMPLETED"):
        dao.update_kitchen_item_status(detail_id, new_status)
    return redirect(url_for("kitchen_dashboard"))


@app.route("/notifications/<int:noti_id>/read", methods=["POST"])
@role_required(UserRole.WAITER, UserRole.ADMIN)
def read_notification(noti_id):
    dao.mark_notification_read(noti_id)
    return redirect(request.referrer or url_for("waiter_tables"))


@app.route("/cashier")
@role_required(UserRole.CASHIER, UserRole.ADMIN)
def cashier_dashboard():
    return render_template(
        "cashier/index.html",
        open_orders=dao.load_open_orders(),
        recent_invoices=dao.load_recent_invoices(10),
    )


@app.route("/cashier/order/<int:order_id>", methods=["GET", "POST"])
@role_required(UserRole.CASHIER, UserRole.ADMIN)
def cashier_checkout(order_id):
    order = dao.get_order_by_id(order_id)
    if not order:
        return redirect(url_for("cashier_dashboard"))

    if request.method == "POST":
        dao.pay_order(order.id, current_user.id)
        return redirect(url_for("cashier_checkout", order_id=order.id))

    bill = utils.calculate_bill(order.details)
    return render_template("cashier/invoice.html", order=order, bill=bill)

@app.route("/login-admin", methods=["POST"])
def admin_login_process():
    u = dao.auth_user(
        username=request.form.get("username", ""),
        password=request.form.get("password", ""),
    )
    if u and u.role == UserRole.ADMIN:
        login_user(u)
        return redirect("/admin")
    return render_template("admin/index.html", err_msg="Tài khoản không đúng hoặc không có quyền quản trị!")

