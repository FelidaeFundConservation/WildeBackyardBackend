#!/bin/bash
# Import IUCN habitat classification rasters into local PostgreSQL database
# This will take 30-60 minutes per raster (large files: 1.9GB + 2.4GB)

set -e  # Exit on any error

RASTER_DIR="/home/jnovak/Projects/iucn_habitatclassification_code_ver003"
DB_NAME="wildebackyard"
DB_USER="jnovak"
DB_HOST="localhost"

# US+Canada
# coverage bbox (WGS84 / SRID 4326)
BBOX_MIN_LON="-180"
BBOX_MIN_LAT="18"
BBOX_MAX_LON="-52"
BBOX_MAX_LAT="84"

CLIP_DIR="$(mktemp -d)"
trap 'rm -rf "$CLIP_DIR"' EXIT

echo "=== IUCN Habitat Raster Import ==="
echo ""
echo "This will load ~4GB of raster data into PostgreSQL."
echo "Estimated time: 60-120 minutes total"
echo ""

# Check if raster files exist
if [ ! -f "$RASTER_DIR/iucn_habitatclassification_composite_lvl1_ver003.tif" ]; then
    echo "ERROR: Level 1 raster file not found"
    exit 1
fi

if [ ! -f "$RASTER_DIR/iucn_habitatclassification_composite_lvl2_ver003.tif" ]; then
    echo "ERROR: Level 2 raster file not found"
    exit 1
fi

# Check if tables already exist
echo "Checking if tables already exist..."
if psql -h $DB_HOST -U $DB_USER -d $DB_NAME -tAc "SELECT 1 FROM pg_tables WHERE tablename='iucn_habitat_lvl1'" | grep -q 1; then
    echo "WARNING: Table iucn_habitat_lvl1 already exists!"
    read -p "Drop and recreate? (yes/no): " CONFIRM
    if [ "$CONFIRM" = "yes" ]; then
        echo "Dropping iucn_habitat_lvl1..."
        psql -h $DB_HOST -U $DB_USER -d $DB_NAME -c "DROP TABLE IF EXISTS iucn_habitat_lvl1 CASCADE;"
    else
        echo "Skipping Level 1 import."
    fi
else
    CONFIRM="yes"
fi

# Import Level 1 (broad categories - 1.9GB)
if [ "$CONFIRM" = "yes" ]; then
    echo ""
    echo "=== Importing Level 1 (Broad Categories) ==="
    echo "Source: iucn_habitatclassification_composite_lvl1_ver003.tif"
    echo "Size: 1.9GB"
    echo "Started: $(date)"

    CLIPPED_LVL1="$CLIP_DIR/iucn_habitatclassification_composite_lvl1_ver003_trimmed.tif"
    echo "Clipping Level 1 raster to supported bbox ($BBOX_MIN_LON $BBOX_MIN_LAT $BBOX_MAX_LON $BBOX_MAX_LAT)..."
    gdalwarp -te "$BBOX_MIN_LON" "$BBOX_MIN_LAT" "$BBOX_MAX_LON" "$BBOX_MAX_LAT" \
        "$RASTER_DIR/iucn_habitatclassification_composite_lvl1_ver003.tif" \
        "$CLIPPED_LVL1"

    raster2pgsql -s 4326 -I -C -M -t 100x100 \
        "$CLIPPED_LVL1" \
        public.iucn_habitat_lvl1 | \
        psql -h $DB_HOST -U $DB_USER -d $DB_NAME

    echo "Level 1 import completed: $(date)"

    # Verify
    TILE_COUNT=$(psql -h $DB_HOST -U $DB_USER -d $DB_NAME -tAc "SELECT COUNT(*) FROM iucn_habitat_lvl1")
    echo "Tiles imported: $TILE_COUNT"
fi

# Check Level 2
echo ""
if psql -h $DB_HOST -U $DB_USER -d $DB_NAME -tAc "SELECT 1 FROM pg_tables WHERE tablename='iucn_habitat_lvl2'" | grep -q 1; then
    echo "WARNING: Table iucn_habitat_lvl2 already exists!"
    read -p "Drop and recreate? (yes/no): " CONFIRM2
    if [ "$CONFIRM2" = "yes" ]; then
        echo "Dropping iucn_habitat_lvl2..."
        psql -h $DB_HOST -U $DB_USER -d $DB_NAME -c "DROP TABLE IF EXISTS iucn_habitat_lvl2 CASCADE;"
    else
        echo "Skipping Level 2 import."
    fi
else
    CONFIRM2="yes"
fi

# Import Level 2 (detailed categories - 2.4GB)
if [ "$CONFIRM2" = "yes" ]; then
    echo ""
    echo "=== Importing Level 2 (Detailed Categories) ==="
    echo "Source: iucn_habitatclassification_composite_lvl2_ver003.tif"
    echo "Size: 2.4GB"
    echo "Started: $(date)"

    CLIPPED_LVL2="$CLIP_DIR/iucn_habitatclassification_composite_lvl2_ver003_trimmed.tif"
    echo "Clipping Level 2 raster to supported bbox ($BBOX_MIN_LON $BBOX_MIN_LAT $BBOX_MAX_LON $BBOX_MAX_LAT)..."
    gdalwarp -te "$BBOX_MIN_LON" "$BBOX_MIN_LAT" "$BBOX_MAX_LON" "$BBOX_MAX_LAT" \
        "$RASTER_DIR/iucn_habitatclassification_composite_lvl2_ver003.tif" \
        "$CLIPPED_LVL2"

    raster2pgsql -s 4326 -I -C -M -t 100x100 \
        "$CLIPPED_LVL2" \
        public.iucn_habitat_lvl2 | \
        psql -h $DB_HOST -U $DB_USER -d $DB_NAME

    echo "Level 2 import completed: $(date)"

    # Verify
    TILE_COUNT=$(psql -h $DB_HOST -U $DB_USER -d $DB_NAME -tAc "SELECT COUNT(*) FROM iucn_habitat_lvl2")
    echo "Tiles imported: $TILE_COUNT"
fi

echo ""
echo "=== Import Complete ==="
echo "Finished: $(date)"
echo ""
echo "Test with:"
echo "  curl 'http://localhost:8000/v1/habitat/api/query/?lat=37.7749&lon=-122.4194'"
