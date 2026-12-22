from datetime import date, datetime
from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, computed_field, model_validator

from vision.products import PRODUCTS_BY_NAME, Category


class DoorStatusCreate(BaseModel):
    # Matches the JSON body sent by the ESP32-CAM firmware (sendDoorStatus)
    event: Literal["door"] = "door"
    door_open: bool
    uptime_ms: int = Field(ge=0, description="Device uptime (millis()) when the event occurred")


class DoorStatusResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    door_open: bool
    uptime_ms: int
    created_at: datetime


class DetectionResponse(BaseModel):
    class_name: str
    category: Optional[str] = None
    confidence: float
    # Pixels: top-left (x1, y1), bottom-right (x2, y2)
    bbox: list[int]


class ImageAnalysisResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    camera_id: int
    filename: str
    status: Literal["pending", "processing", "done", "failed"]
    processing_time_ms: Optional[int] = None
    detections: Optional[list[DetectionResponse]] = None
    error: Optional[str] = None


class SnapshotItemResponse(BaseModel):
    product_name: str
    category: Optional[str] = None
    quantity: int
    confidence: float
    camera_ids: list[int]


class InventoryChangeResponse(BaseModel):
    product_name: str
    # removed: taken out of the inventory; missing: not seen this time, kept since it may be hidden
    change: Literal["added", "quantity_changed", "removed", "missing"]
    old_quantity: int
    new_quantity: int


class CorrectionCreate(BaseModel):
    """POST /api/v1/events/{event_id}/corrections, one of:
    - a box on a photo is another product, or not a product (correct_product null): analysis_id and bbox;
    - a product the model missed on a photo: kind "missing", analysis_id, and correct_product (null: a product
      that is not in the catalog);
    - a detected product of the whole event is another one: detected_product."""
    model_config = ConfigDict(extra="forbid")

    kind: Optional[Literal["missing"]] = None
    analysis_id: Optional[int] = None
    bbox: Optional[list[int]] = Field(default=None, min_length=4, max_length=4)
    detected_product: Optional[str] = None
    correct_product: Optional[str] = None

    @model_validator(mode="after")
    def one_kind_of_correction(self):
        if self.kind == "missing":
            if self.analysis_id is None or self.bbox is not None or self.detected_product is not None:
                raise ValueError("A missing product needs analysis_id only, besides correct_product")
        elif self.bbox is not None:
            if self.analysis_id is None or self.detected_product is not None:
                raise ValueError("A box correction needs analysis_id and bbox")
        elif self.detected_product is None or self.analysis_id is not None:
            raise ValueError("Give analysis_id and bbox, kind missing with analysis_id, or detected_product")
        return self


class CorrectionResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    kind: Literal["wrong", "not_a_product", "missing"]
    detected_product: Optional[str] = None
    correct_product: Optional[str] = None
    # Set for a correction of a box or a missing product on one photo; None for one of the whole event
    analysis_id: Optional[int] = None
    bbox: Optional[list[int]] = None


class ProductResponse(BaseModel):
    """GET /api/v1/products: one product of the catalog the detector knows (vision/products.py)."""
    name: str
    name_he: str
    category: str


class EventAnalysisResponse(BaseModel):
    event_id: str
    analyzed_at: datetime
    camera_ids: list[int]
    timed_out: bool
    images: list[ImageAnalysisResponse]
    # The merged detections of all cameras: one item per product
    detections: list[SnapshotItemResponse]
    changes: list[InventoryChangeResponse]
    # Set when updating the inventory failed: it was left unchanged, and detections/changes are empty
    error: Optional[str] = None
    # The user's fixes of the detections (SR-128)
    corrections: list[CorrectionResponse] = []


class InventoryItemResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    product_name: str
    category: Optional[str] = None
    expiration_date: Optional[date] = None
    added_at: datetime
    quantity: int
    confidence: Optional[float] = None
    last_seen_at: Optional[datetime] = None
    source: Literal["ai", "manual"]
    expiration_source: Optional[Literal["ocr", "estimated", "manual"]] = None
    removed_at: Optional[datetime] = None

    @computed_field
    @property
    def name_he(self) -> Optional[str]:
        """The product's Hebrew name from the catalog (vision/products.py), e.g. for searching in the app."""
        product = PRODUCTS_BY_NAME.get(self.product_name)
        return product.name_he if product else None


class InventoryItemUpdate(BaseModel):
    """PATCH /api/v1/inventory/{id}: the fields the user can fix in the app. Omitted fields stay as they are."""
    model_config = ConfigDict(extra="forbid")

    # The local (Israel) day the product was put in the fridge; the app shows "N days in fridge" from it
    added_on: Optional[date] = None
    # The date printed on the package. Stored as a manual expiration, which no estimate overwrites
    expiration_date: Optional[date] = None
    category: Optional[Category] = None
    quantity: Optional[int] = Field(default=None, ge=1)


class ShoppingItemCreate(BaseModel):
    """POST /api/v1/shopping-list: an item the user typed."""
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=60)


class ShoppingItemUpdate(BaseModel):
    """PATCH /api/v1/shopping-list/{id}: check an item off as bought, or back."""
    model_config = ConfigDict(extra="forbid")

    checked: bool


class ShoppingItemResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    product_name: Optional[str] = None
    source: Literal["manual", "auto"]
    checked: bool
    created_at: datetime


class FavoriteCreate(BaseModel):
    """POST /api/v1/shopping-list/favorites: star an item."""
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=60)


class FavoriteResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    product_name: Optional[str] = None
    created_at: datetime


class SuggestionResponse(BaseModel):
    """GET /api/v1/shopping-list/suggestions: a product bought before that is not in the fridge or on the list."""
    name: str
    product_name: str
    name_he: Optional[str] = None
    # How many times the cameras saw it put in the fridge
    purchases: int
    # When it was last put in the fridge (UTC)
    last_bought_at: datetime


class ActivityResponse(BaseModel):
    """GET /api/v1/activity: one thing that happened in the fridge, as the WebSocket's activity messages."""
    id: str
    kind: Literal["door_opened", "door_closed", "photos", "inventory"]
    message: str
    # UTC
    created_at: datetime
    # The door event it is about (photos, inventory), for opening its screen in the app (SR-128)
    event_id: Optional[str] = None


class FridgeStateResponse(BaseModel):
    """GET /api/v1/fridge/state: what the server last heard from the fridge, for the Settings screen (SR-95).
    The cameras send no heartbeat, so their latest activity is the best sign that they work."""
    # The latest door status the fridge sent, and when (UTC). None before the first one
    door_open: Optional[bool] = None
    last_door_event_at: Optional[datetime] = None
    # When the latest camera photo arrived (UTC)
    last_image_at: Optional[datetime] = None
    expected_cameras: int
    # Cameras whose photo was missing from the last door event
    offline_cameras: list[int]
