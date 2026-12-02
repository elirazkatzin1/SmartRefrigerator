"""The shopping list (SR-94): items the user adds, and products added automatically when they run out.

Automatic adding is a simple first rule, kept in one place so it can be replaced by smarter habit
learning later: when a product runs out of the fridge (the inventory sync removed its last row) and it
was bought at least MIN_PURCHASES_TO_SUGGEST times, it is added to the list as an "auto" item.

Favorites and suggestions (SR-129) are two more ways to fill the list with one tap: favorites are items
the user starred; suggestions are products bought at least MIN_PURCHASES_TO_SUGGEST times that are not
in the fridge or on the list right now.
"""
import logging
import re

from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from log import log
from models import FavoriteItem, Inventory, ShoppingItem, ShoppingItemSource
from vision.products import PRODUCTS, PRODUCTS_BY_NAME

logger = logging.getLogger(__name__)

# How many times a product must have been put in the fridge before its running out adds it to the list.
# Each purchase the cameras see is its own Inventory row (removed rows are kept as history)
MIN_PURCHASES_TO_SUGGEST = 2

_PRODUCTS_BY_HEBREW = {product.name_he: product for product in PRODUCTS}


class DuplicateItem(ValueError):
    """The item is already on the list and not checked off yet."""


def display_name(product_name: str) -> str:
    # "cottage_cheese" -> "Cottage cheese", like formatProductName in the app
    return product_name.replace("_", " ").strip().capitalize()


def clean_name(name: str) -> str:
    """The typed name with spaces trimmed and runs of spaces collapsed."""
    return re.sub(r"\s+", " ", name).strip()


def catalog_name(name: str) -> str | None:
    """The catalog product a typed name refers to, in English ("Cottage cheese") or Hebrew ("קוטג'"), if any."""
    cleaned = clean_name(name)
    key = cleaned.lower().replace(" ", "_")
    if key in PRODUCTS_BY_NAME:
        return key
    product = _PRODUCTS_BY_HEBREW.get(cleaned)
    return product.name if product else None


async def list_items(db: AsyncSession) -> list[ShoppingItem]:
    """Items still to buy first (oldest first, in the order they were added), then the bought ones."""
    result = await db.execute(select(ShoppingItem).order_by(ShoppingItem.checked, ShoppingItem.created_at, ShoppingItem.id))
    return list(result.scalars().all())


async def _open_duplicate(db: AsyncSession, name: str, product_name: str | None) -> ShoppingItem | None:
    """An item for the same thing that is still to buy: same product, or the same typed name."""
    same = (ShoppingItem.product_name == product_name) if product_name else (func.lower(ShoppingItem.name) == name.lower())
    result = await db.execute(select(ShoppingItem).where(same, ShoppingItem.checked.is_(False)).limit(1))
    return result.scalar_one_or_none()


async def add_manual(db: AsyncSession, name: str) -> ShoppingItem:
    """Add an item the user typed. Raises DuplicateItem when it is already on the list. Commits."""
    cleaned = clean_name(name)
    if not cleaned:
        raise ValueError("The name is empty")
    product_name = catalog_name(cleaned)
    if await _open_duplicate(db, cleaned, product_name) is not None:
        raise DuplicateItem(f"{cleaned} is already on the list")
    item = ShoppingItem(name=cleaned, product_name=product_name, source=ShoppingItemSource.MANUAL.value)
    db.add(item)
    await db.commit()
    await db.refresh(item)
    return item


async def add_ran_out_products(db: AsyncSession, product_names: set[str]) -> list[str]:
    """Add the products that just ran out and are bought regularly. Commits. Returns the names added."""
    added = []
    for product_name in sorted(product_names):
        # Another row of it is still in the fridge (e.g. a manual one): it hasn't run out
        still_in = await db.scalar(select(func.count()).select_from(Inventory).where(
            Inventory.product_name == product_name, Inventory.removed_at.is_(None)))
        if still_in:
            continue
        purchases = await db.scalar(select(func.count()).select_from(Inventory).where(
            Inventory.product_name == product_name))
        if purchases < MIN_PURCHASES_TO_SUGGEST:
            continue
        if await _open_duplicate(db, display_name(product_name), product_name) is not None:
            continue
        db.add(ShoppingItem(name=display_name(product_name), product_name=product_name,
                            source=ShoppingItemSource.AUTO.value))
        added.append(product_name)
    await db.commit()
    if added:
        log(logger, "added to the shopping list", products=added)
    return added


async def set_checked(db: AsyncSession, item: ShoppingItem, checked: bool) -> ShoppingItem:
    item.checked = checked
    await db.commit()
    await db.refresh(item)
    return item


async def clear_checked(db: AsyncSession) -> int:
    """Delete every bought item. Commits. Returns how many were deleted."""
    result = await db.execute(delete(ShoppingItem).where(ShoppingItem.checked.is_(True)))
    await db.commit()
    return result.rowcount


# Favorites (SR-129)

async def list_favorites(db: AsyncSession) -> list[FavoriteItem]:
    """The starred items, alphabetically."""
    result = await db.execute(select(FavoriteItem).order_by(func.lower(FavoriteItem.name), FavoriteItem.id))
    return list(result.scalars().all())


async def add_favorite(db: AsyncSession, name: str) -> FavoriteItem:
    """Star an item. Starring something already starred (the same product, or the same typed name)
    returns the existing favorite. Commits."""
    cleaned = clean_name(name)
    if not cleaned:
        raise ValueError("The name is empty")
    product_name = catalog_name(cleaned)
    same = (FavoriteItem.product_name == product_name) if product_name else (func.lower(FavoriteItem.name) == cleaned.lower())
    existing = (await db.execute(select(FavoriteItem).where(same).limit(1))).scalar_one_or_none()
    if existing is not None:
        return existing
    favorite = FavoriteItem(name=cleaned, product_name=product_name)
    db.add(favorite)
    await db.commit()
    await db.refresh(favorite)
    return favorite


# Suggestions (SR-129)

async def suggestions(db: AsyncSession, limit: int = 20) -> list[dict]:
    """Products bought at least MIN_PURCHASES_TO_SUGGEST times that are neither in the fridge nor on the
    list (to buy or just bought), most bought first."""
    in_fridge = select(Inventory.product_name).where(Inventory.removed_at.is_(None))
    on_list = select(ShoppingItem.product_name).where(ShoppingItem.product_name.is_not(None))
    purchases = func.count(Inventory.id)
    last_bought = func.max(Inventory.added_at)
    result = await db.execute(
        select(Inventory.product_name, purchases, last_bought)
        .where(Inventory.product_name.not_in(in_fridge), Inventory.product_name.not_in(on_list))
        .group_by(Inventory.product_name)
        .having(purchases >= MIN_PURCHASES_TO_SUGGEST)
        .order_by(purchases.desc(), last_bought.desc(), Inventory.product_name)
        .limit(limit))
    rows = []
    for product_name, count, last in result.all():
        product = PRODUCTS_BY_NAME.get(product_name)
        rows.append({"name": display_name(product_name), "product_name": product_name,
                     "name_he": product.name_he if product else None,
                     "purchases": count, "last_bought_at": last})
    return rows
