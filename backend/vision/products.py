"""The products the detector is trained to recognize, and the category of each one.

A product's position in PRODUCTS is its YOLO class id, so the dataset labels (SR-57) and the
trained model (SR-59) depend on this order. Only append new products at the end: inserting,
reordering or removing one shifts the ids and silently breaks an already-trained model.
"""
from dataclasses import dataclass
from enum import Enum


class Category(str, Enum):
    # The value is what gets stored in Inventory.category
    DAIRY = "Dairy"
    VEGETABLES = "Vegetables"
    FRUIT = "Fruit"
    MEAT = "Meat"
    DRINKS = "Drinks"
    SPREADS_AND_SAUCES = "Spreads & Sauces"
    BAKERY = "Bakery"


@dataclass(frozen=True)
class Product:
    # YOLO class name and Inventory.product_name: lowercase English, no spaces
    name: str
    # Display name in the app
    name_he: str
    category: Category
    # Typical days in a home fridge from when it is put in, for its estimated expiration date (SR-127).
    # A guess: the cameras can't tell when it was bought or opened, so the app shows it with "≈"
    shelf_life_days: int


PRODUCTS: tuple[Product, ...] = (
    # Eggs are under Dairy, the same as in Israeli supermarkets
    Product("milk", "חלב", Category.DAIRY, 7),
    Product("white_cheese", "גבינה לבנה", Category.DAIRY, 10),
    Product("cream_cheese", "גבינת שמנת", Category.DAIRY, 14),
    Product("butter", "חמאה", Category.DAIRY, 60),
    Product("yellow_cheese", "גבינה צהובה", Category.DAIRY, 21),
    Product("eggs", "ביצים", Category.DAIRY, 28),
    # Rich's non-dairy whipping cream: parve, but sold and stored next to the dairy creams
    Product("rich_cream", "ריץ'", Category.DAIRY, 14),
    Product("whipping_cream", "שמנת מתוקה", Category.DAIRY, 7),
    Product("yogurt", "יוגורט", Category.DAIRY, 14),
    Product("tomato", "עגבנייה", Category.VEGETABLES, 7),
    Product("cucumber", "מלפפון", Category.VEGETABLES, 7),
    Product("bell_pepper", "גמבה", Category.VEGETABLES, 10),
    Product("carrot", "גזר", Category.VEGETABLES, 21),
    Product("lemon", "לימון", Category.FRUIT, 21),
    Product("grape_juice", "מיץ ענבים", Category.DRINKS, 10),
    Product("garlic_sauce", "רוטב שום", Category.SPREADS_AND_SAUCES, 30),
    Product("ketchup", "קטשופ", Category.SPREADS_AND_SAUCES, 180),
    Product("mayonnaise", "מיונז", Category.SPREADS_AND_SAUCES, 60),
    Product("mustard", "חרדל", Category.SPREADS_AND_SAUCES, 180),
    Product("soy_sauce", "רוטב סויה", Category.SPREADS_AND_SAUCES, 180),
    Product("teriyaki", "רוטב טריאקי", Category.SPREADS_AND_SAUCES, 90),
    Product("sweet_chili", "רוטב צ'ילי מתוק", Category.SPREADS_AND_SAUCES, 180),
)

PRODUCTS_BY_NAME: dict[str, Product] = {product.name: product for product in PRODUCTS}
# A duplicate name would give two class ids the same label
assert len(PRODUCTS_BY_NAME) == len(PRODUCTS), "duplicate product name in PRODUCTS"


def yolo_class_names() -> list[str]:
    """Class names in class-id order, for the `names` list of the YOLO dataset's data.yaml."""
    return [product.name for product in PRODUCTS]


def category_of(name: str) -> Category | None:
    """The category of a detected product label, or None if the label is unknown."""
    product = PRODUCTS_BY_NAME.get(name)
    return product.category if product else None
