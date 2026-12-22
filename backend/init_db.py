import asyncio
from sqlalchemy import text
from database import engine, Base
import models
from vision.products import PRODUCTS

async def init_db():
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
        # create_all does not add new columns to tables that already exist
        await conn.execute(text(
            "ALTER TABLE fridge_state ADD COLUMN IF NOT EXISTS last_image_taken TIMESTAMP"
        ))
        await conn.execute(text("""
            ALTER TABLE inventory
                ADD COLUMN IF NOT EXISTS quantity INTEGER NOT NULL DEFAULT 1,
                ADD COLUMN IF NOT EXISTS confidence DOUBLE PRECISION,
                ADD COLUMN IF NOT EXISTS last_seen_at TIMESTAMP,
                ADD COLUMN IF NOT EXISTS source VARCHAR NOT NULL DEFAULT 'manual',
                ADD COLUMN IF NOT EXISTS expiration_source VARCHAR,
                ADD COLUMN IF NOT EXISTS removed_at TIMESTAMP,
                ADD COLUMN IF NOT EXISTS missed_events INTEGER NOT NULL DEFAULT 0,
                ADD COLUMN IF NOT EXISTS last_seen_by JSONB
        """))
        await conn.execute(text(
            "CREATE INDEX IF NOT EXISTS ix_inventory_removed_at ON inventory (removed_at)"
        ))
        await conn.execute(text("ALTER TABLE event_analysis ADD COLUMN IF NOT EXISTS error VARCHAR"))
        await conn.execute(text("ALTER TABLE activity_log ADD COLUMN IF NOT EXISTS event_id VARCHAR"))
        # Corrections of one box on a photo, and missing products (SR-128 stage 2)
        await conn.execute(text("""
            ALTER TABLE detection_corrections
                ADD COLUMN IF NOT EXISTS analysis_id INTEGER,
                ADD COLUMN IF NOT EXISTS bbox JSONB,
                ALTER COLUMN detected_product DROP NOT NULL,
                DROP CONSTRAINT IF EXISTS detection_corrections_event_id_detected_product_key
        """))
        await conn.execute(text(
            "CREATE INDEX IF NOT EXISTS ix_detection_corrections_analysis_id ON detection_corrections (analysis_id)"
        ))
        # Link activity saved before activity_log.event_id existed to its door event: it was saved right after
        # the event was analyzed
        await conn.execute(text("""
            UPDATE activity_log a SET event_id = (
                SELECT e.event_id FROM event_analysis e
                WHERE e.created_at <= a.created_at AND e.created_at > a.created_at - interval '30 seconds'
                ORDER BY e.created_at DESC LIMIT 1)
            WHERE a.event_id IS NULL AND a.kind IN ('photos', 'inventory')
        """))
        # expiration_date used to be a string column; convert it so it can be compared as a date
        await conn.execute(text("""
            DO $$
            BEGIN
                IF (SELECT data_type FROM information_schema.columns
                    WHERE table_name = 'inventory' AND column_name = 'expiration_date') <> 'date' THEN
                    ALTER TABLE inventory ALTER COLUMN expiration_date TYPE DATE USING expiration_date::date;
                END IF;
            END $$;
        """))
        # Products the cameras added before their expiration was estimated (SR-127) get the estimate now: the
        # day they were put in (Israel time) plus the product's shelf life, as inventory/expiration.py does
        for product in PRODUCTS:
            await conn.execute(text("""
                UPDATE inventory
                SET expiration_date = ((added_at AT TIME ZONE 'UTC') AT TIME ZONE 'Asia/Jerusalem')::date + CAST(:days AS INTEGER),
                    expiration_source = 'estimated'
                WHERE product_name = :name AND source = 'ai' AND expiration_date IS NULL
            """), {"name": product.name, "days": product.shelf_life_days})
    print("Database tables created successfully.")

if __name__ == "__main__":
    asyncio.run(init_db())
