from functools import wraps
from flask import redirect, url_for, abort
from flask_login import current_user
from RestaurantApp import app

def role_required(*roles):
    def decorator(f):
        @wraps(f)
        def wrapped(*args, **kwargs):
            if not current_user.is_authenticated:
                return redirect(url_for("login_my_user"))
            if current_user.role not in roles:
                return abort(403)
            return f(*args, **kwargs)
        return wrapped
    return decorator


def calculate_bill(details):
    subtotal = sum(d.quantity * d.unit_price for d in details)

    discount_rate = app.config["DISCOUNT_RATE"]
    discount_threshold = app.config["DISCOUNT_THRESHOLD"]
    vat_rate = app.config["VAT_RATE"]

    discount = round(subtotal * discount_rate) if subtotal > discount_threshold else 0
    vat = round((subtotal - discount) * vat_rate)
    total_amount = round(subtotal - discount + vat)

    return {
        "subtotal": subtotal,
        "discount": discount,
        "vat": vat,
        "total_amount": total_amount,
    }