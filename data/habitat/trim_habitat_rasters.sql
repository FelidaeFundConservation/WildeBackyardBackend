-- Trim IUCN habitat rasters outside supported coverage.
--
-- US + Canada
-- Coverage area (WGS84 / SRID 4326):
--   west:  -180.0
--   south:   18.0
--   east:   -52.0
--   north:   84.0
--
-- Specifically, the script moves tiles outside the coverage area and
-- clips the ones that cross the bbox. Be careful, as this is destructive.
-- Make sure to backup beforehand in case something goes wrong.
--
-- Run with:
--   psql -h localhost -U jnovak -d wildebackyard \
--     -v ON_ERROR_STOP=1 -f data/habitat/trim_habitat_rasters.sql

BEGIN;

-- Drop constraints before clipping. Clipping changes a tile's dimensions
-- and bounds, so constraints will reject otherwise.
SELECT DropRasterConstraints(
    'public'::name,
    'iucn_habitat_lvl1'::name,
    'rast'::name,
    TRUE, TRUE, TRUE, TRUE, TRUE, TRUE, TRUE, TRUE, TRUE, TRUE, TRUE, TRUE
);

SELECT DropRasterConstraints(
    'public'::name,
    'iucn_habitat_lvl2'::name,
    'rast'::name,
    TRUE, TRUE, TRUE, TRUE, TRUE, TRUE, TRUE, TRUE, TRUE, TRUE, TRUE, TRUE
);

-- Remove tiles that do not intersect the supported bbox.
WITH bbox AS (
    SELECT ST_MakeEnvelope(-180.0, 18.0, -52.0, 84.0, 4326) AS geom
)
DELETE FROM public.iucn_habitat_lvl1 AS t
WHERE NOT ST_Intersects(ST_Envelope(t.rast), (SELECT geom FROM bbox))
   OR ST_Touches(ST_Envelope(t.rast), (SELECT geom FROM bbox));

WITH bbox AS (
    SELECT ST_MakeEnvelope(-180.0, 18.0, -52.0, 84.0, 4326) AS geom
)
DELETE FROM public.iucn_habitat_lvl2 AS t
WHERE NOT ST_Intersects(ST_Envelope(t.rast), (SELECT geom FROM bbox))
   OR ST_Touches(ST_Envelope(t.rast), (SELECT geom FROM bbox));

-- Clip boundary tiles that intersect the bbox but are not fully inside it.
WITH bbox AS (
    SELECT ST_MakeEnvelope(-180.0, 18.0, -52.0, 84.0, 4326) AS geom
)
UPDATE public.iucn_habitat_lvl1 AS t
SET rast = ST_Clip(t.rast, bbox.geom, TRUE)
FROM bbox
WHERE ST_Intersects(ST_Envelope(t.rast), bbox.geom)
  AND NOT ST_Touches(ST_Envelope(t.rast), bbox.geom)
  AND NOT ST_CoveredBy(ST_Envelope(t.rast), bbox.geom);

WITH bbox AS (
    SELECT ST_MakeEnvelope(-180.0, 18.0, -52.0, 84.0, 4326) AS geom
)
UPDATE public.iucn_habitat_lvl2 AS t
SET rast = ST_Clip(t.rast, bbox.geom, TRUE)
FROM bbox
WHERE ST_Intersects(ST_Envelope(t.rast), bbox.geom)
  AND NOT ST_Touches(ST_Envelope(t.rast), bbox.geom)
  AND NOT ST_CoveredBy(ST_Envelope(t.rast), bbox.geom);

-- Restore the constraints that still apply, not including block size
-- and regular blocking.
SELECT AddRasterConstraints(
    'public'::name,
    'iucn_habitat_lvl1'::name,
    'rast'::name,
    TRUE,  -- srid
    TRUE,  -- scale_x
    TRUE,  -- scale_y
    FALSE, -- blocksize_x
    FALSE, -- blocksize_y
    TRUE,  -- same_alignment
    FALSE, -- regular_blocking
    TRUE,  -- num_bands
    TRUE,  -- pixel_types
    TRUE,  -- nodata_values
    TRUE,  -- out_db
    TRUE   -- extent
);

SELECT AddRasterConstraints(
    'public'::name,
    'iucn_habitat_lvl2'::name,
    'rast'::name,
    TRUE,  -- srid
    TRUE,  -- scale_x
    TRUE,  -- scale_y
    FALSE, -- blocksize_x
    FALSE, -- blocksize_y
    TRUE,  -- same_alignment
    FALSE, -- regular_blocking
    TRUE,  -- num_bands
    TRUE,  -- pixel_types
    TRUE,  -- nodata_values
    TRUE,  -- out_db
    TRUE   -- extent
);

COMMIT;
