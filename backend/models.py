from enum import Enum
from sqlalchemy import Column, Integer, BigInteger, String, Boolean, Date, DateTime, Float
from sqlalchemy.dialects.postgresql import JSONB
from datetime import datetime
from database import Base

class InventorySource(str, Enum):
    # Detected by the camera pipeline, or added by the user in the app
    AI = "ai"
    MANUAL = "manual"

class ExpirationSource(str, Enum):
    # Read from the package, estimated from the product's shelf life (inventory/expiration.py), or entered by the user
    OCR = "ocr"
    ESTIMATED = "estimated"
    MANUAL = "manual"

class AnalysisStatus(str, Enum):
    PENDING = "pending"
    PROCESSING = "processing"
    DONE = "done"
    FAILED = "failed"

class Inventory(Base):
    __tablename__ = "inventory"

    id = Column(Integer, primary_key=True, index=True)
    product_name = Column(String, index=True, nullable=False)
    category = Column(String, index=True)
    expiration_date = Column(Date)
    added_at = Column(DateTime, default=datetime.utcnow)
    quantity = Column(Integer, nullable=False, default=1, server_default="1")
    # Detection confidence (0-1) from the last door event that saw it. None for manual entries
    confidence = Column(Float, nullable=True)
    # The last door event in which the cameras saw it
    last_seen_at = Column(DateTime, nullable=True)
    # An InventorySource value. Rows from before this column existed were added by hand
    source = Column(String, nullable=False, default=InventorySource.MANUAL.value,
                    server_default=InventorySource.MANUAL.value)
    # An ExpirationSource value, or None when there is no expiration_date
    expiration_source = Column(String, nullable=True)
    # Set when the product is taken out. Removed rows are kept for history and not shown as inventory
    removed_at = Column(DateTime, nullable=True, index=True)
    # Door events in a row in which the cameras did not see this product. Back to 0 when it is seen;
    # the product is removed only after several misses, since it may just be hidden behind another one
    missed_events = Column(Integer, nullable=False, default=0, server_default="0")
    # The cameras that saw it last time it was seen. A miss is only counted when one of them sent an
    # image: if their images are missing, not seeing the product says nothing about it
    last_seen_by = Column(JSONB, nullable=True)

class ImageAnalysis(Base):
    """One row per uploaded camera image and the result of running the vision pipeline on it."""
    __tablename__ = "image_analysis"

    id = Column(Integer, primary_key=True, index=True)
    # Path under storage/images, e.g. "0007_a3f09c1e7b2d4410/cam1.jpg". Unique: a camera that re-sends
    # an image (its upload queue retries when no response arrived) overwrites the same file
    filename = Column(String, nullable=False, unique=True)
    camera_id = Column(Integer, nullable=False)
    # Groups the images of all cameras from one door-close event
    event_id = Column(String, nullable=False, index=True)
    # An AnalysisStatus value
    status = Column(String, nullable=False, default=AnalysisStatus.PENDING.value,
                    server_default=AnalysisStatus.PENDING.value, index=True)
    processing_time_ms = Column(Integer, nullable=True)
    # The vision.detector.Detection list as JSON objects (dataclasses.asdict):
    # [{"class_name": "milk", "category": "Dairy", "confidence": 0.93, "bbox": [x1, y1, x2, y2]}, ...]
    detections = Column(JSONB, nullable=True)
    # Why the analysis failed, for status = failed (e.g. a black or corrupted image)
    error = Column(String, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow, index=True)

class EventAnalysis(Base):
    """One row per door-close event: the merged snapshot and what it changed in the inventory."""
    __tablename__ = "event_analysis"

    id = Column(Integer, primary_key=True, index=True)
    event_id = Column(String, nullable=False, unique=True)
    # The cameras whose image was analyzed before the event was merged
    camera_ids = Column(JSONB, nullable=False)
    # True when merged after the timeout instead of with all cameras
    timed_out = Column(Boolean, nullable=False, default=False)
    # inventory.merge.SnapshotItem list: [{"product_name", "category", "quantity", "confidence", "camera_ids"}]
    snapshot = Column(JSONB, nullable=False)
    # [{"product_name", "change", "old_quantity", "new_quantity"}], change being added, quantity_changed,
    # removed (taken out of the inventory) or missing (not seen, kept for now: it may be hidden)
    changes = Column(JSONB, nullable=False)
    # Set when updating the inventory failed; the inventory was left unchanged and snapshot/changes are empty
    error = Column(String, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow, index=True)

class ActivityLog(Base):
    """Things that happened in the fridge, for the app's notification history: the door opened or closed,
    which cameras sent photos, what changed in the inventory (alerts.Activity)."""
    __tablename__ = "activity_log"

    id = Column(Integer, primary_key=True, index=True)
    # door_opened | door_closed | photos | inventory
    kind = Column(String, nullable=False)
    message = Column(String, nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow, index=True)
    # The door event it is about (photos, inventory); None for door opened/closed (SR-128)
    event_id = Column(String, nullable=True)

class CorrectionKind(str, Enum):
    # The detected product is really another one (correct_product)
    WRONG = "wrong"
    # What was detected is not a product at all: a false detection
    NOT_A_PRODUCT = "not_a_product"
    # A product the model did not detect on a photo; its box is drawn later in Roboflow
    MISSING = "missing"

class DetectionCorrection(Base):
    """The user's fix of what the cameras detected in a door event, from the app (SR-128). Kept to train the
    next model version; it does not change the inventory.

    A correction is either of one box on one photo (analysis_id and bbox set; correcting the box again replaces
    it), of a product on the whole event (analysis_id empty; made before boxes could be tapped), or a product
    missing on a photo (kind missing, analysis_id set, no box)."""
    __tablename__ = "detection_corrections"

    id = Column(Integer, primary_key=True, index=True)
    event_id = Column(String, nullable=False, index=True)
    # A CorrectionKind value
    kind = Column(String, nullable=False)
    # The catalog name the model gave it, e.g. "yogurt"; None for missing
    detected_product = Column(String, nullable=True)
    # The catalog name of what it really is; None for not_a_product, and for a missing product that is not in
    # the catalog
    correct_product = Column(String, nullable=True)
    # The ImageAnalysis (photo) the correction is on
    analysis_id = Column(Integer, nullable=True, index=True)
    # A copy of the corrected detection's box, [x1, y1, x2, y2] pixels: re-analyzing the photo
    # (scripts/reanalyze_events.py) replaces its detections, and the correction must keep its box
    bbox = Column(JSONB, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)

class FridgeState(Base):
    __tablename__ = "fridge_state"

    id = Column(Integer, primary_key=True, index=True)
    is_online = Column(Boolean, default=True)
    last_heartbeat = Column(DateTime, default=datetime.utcnow)
    last_image_taken = Column(DateTime, nullable=True)

class DoorEvent(Base):
    __tablename__ = "door_events"

    id = Column(Integer, primary_key=True, index=True)
    door_open = Column(Boolean, nullable=False)
    # millis() on the ESP32 is an unsigned 32-bit value, which overflows a signed Integer
    uptime_ms = Column(BigInteger, nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow, index=True)

class ShoppingItemSource(str, Enum):
    # Typed by the user, or added because a product they keep buying ran out (SR-94)
    MANUAL = "manual"
    AUTO = "auto"

class ShoppingItem(Base):
    """One line of the shopping list (SR-94)."""
    __tablename__ = "shopping_list"

    id = Column(Integer, primary_key=True, index=True)
    # What the app shows, e.g. "Cottage cheese" or anything the user typed
    name = Column(String, nullable=False)
    # The catalog name (vision/products.py) when the item is a known product, e.g. "cottage_cheese".
    # Lets an auto-added product be matched to the inventory and not be added twice
    product_name = Column(String, nullable=True, index=True)
    # A ShoppingItemSource value
    source = Column(String, nullable=False, default=ShoppingItemSource.MANUAL.value,
                    server_default=ShoppingItemSource.MANUAL.value)
    # Checked off as bought; kept in a "Bought" section until the user clears it
    checked = Column(Boolean, nullable=False, default=False, server_default="false")
    created_at = Column(DateTime, default=datetime.utcnow)

class FavoriteItem(Base):
    """An item the user starred, to add to the shopping list with one tap (SR-129)."""
    __tablename__ = "shopping_favorites"

    id = Column(Integer, primary_key=True, index=True)
    # What the app shows, as on the shopping list item it was starred from
    name = Column(String, nullable=False)
    # The catalog name when it is a known product, the same as ShoppingItem.product_name
    product_name = Column(String, nullable=True, index=True)
    created_at = Column(DateTime, default=datetime.utcnow)
