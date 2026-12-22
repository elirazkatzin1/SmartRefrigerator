"""The estimated expiration date of a product the cameras added (SR-127).

The cameras can't read the date on the package, so it is estimated from the day the product was put in the
fridge and its typical shelf life (vision.products.Product.shelf_life_days). It is stored with
expiration_source "estimated": the alerts say "probably expires" and the app shows "≈", since the product
may have been bought or opened days before. A date the user enters replaces it, and no estimate overwrites
it again.
"""
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from vision.products import PRODUCTS_BY_NAME

# The fridge is in Israel: the day it was put in is an Israel calendar day
LOCAL_TZ = ZoneInfo("Asia/Jerusalem")


def local_day(utc: datetime) -> date:
    """The Israel calendar day of a naive UTC time, like Inventory.added_at."""
    return utc.replace(tzinfo=timezone.utc).astimezone(LOCAL_TZ).date()


def estimated_expiration(product_name: str, added_at: datetime) -> date | None:
    """added_at's day plus the product's shelf life; None for a product that is not in the catalog."""
    product = PRODUCTS_BY_NAME.get(product_name)
    if product is None:
        return None
    return local_day(added_at) + timedelta(days=product.shelf_life_days)
