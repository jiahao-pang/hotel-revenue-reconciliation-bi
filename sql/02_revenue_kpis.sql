-- sql/02_revenue_kpis.sql
-- Step 1: Deduplicate bookings, exclude Cancelled stays, and calculate length of stay.
-- Step 2: Pre-aggregate POS dining spend per booking_id and join 1-to-1 with active stays.
-- Step 3: Aggregate by month and room_type to compute Occupancy, ADR, and RevPAR.

-- Monthly & room-type hospitality KPIs (Occupancy, ADR, RevPAR, Dining Attach, MoM Growth).
-- Demonstrates fan-out prevention via pre-aggregation and analytical window functions.

WITH ranked_pms AS (
    SELECT
        booking_id,
        room_type,
        check_in,
        check_out,
        total_amount,
        status,
        ROW_NUMBER() OVER (PARTITION BY booking_id ORDER BY check_in) AS rn
    FROM pms_bookings
),
clean_active_stays AS (
    SELECT
        booking_id,
        room_type,
        STRFTIME('%Y-%m', check_in) AS booking_month,
        check_in,
        CAST(JULIANDAY(check_out) - JULIANDAY(check_in) AS INTEGER) AS nights,
        total_amount
    FROM ranked_pms
    WHERE rn = 1
      AND status IN ('Checked-out', 'Confirmed')
),
pos_by_booking AS (
    SELECT
        booking_id,
        ROUND(SUM(total_charge), 2) AS dining_revenue
    FROM pos_dining
    WHERE booking_id IS NOT NULL
    GROUP BY booking_id
),
-- Step 3a: Property room inventory assumption (55 total rooms)
room_inventory AS (
    SELECT 'Standard' AS room_type, 22 AS total_rooms
    UNION ALL SELECT 'Deluxe', 16
    UNION ALL SELECT 'Fallsview', 11
    UNION ALL SELECT 'Suite', 6
),
-- Step 3b: Explicit reporting calendar days (mimicking dim_date for partial months)
month_window AS (
    SELECT '2026-09' AS booking_month, 16 AS active_days
    UNION ALL SELECT '2026-10', 31
    UNION ALL SELECT '2026-11', 30
    UNION ALL SELECT '2026-12', 11
),
monthly_room_agg AS (
    SELECT
        s.booking_month,
        s.room_type,
        COUNT(*) AS total_bookings,
        SUM(s.nights) AS room_nights_sold,
        ROUND(SUM(s.total_amount), 2) AS room_revenue,
        ROUND(SUM(COALESCE(pos.dining_revenue, 0.0)), 2) AS linked_dining_revenue,
        ROUND(SUM(s.total_amount + COALESCE(pos.dining_revenue, 0.0)), 2) AS total_revenue
    FROM clean_active_stays s
    LEFT JOIN pos_by_booking pos
        ON s.booking_id = pos.booking_id
    GROUP BY s.booking_month, s.room_type
)
SELECT
    m.booking_month,
    m.room_type,
    m.total_bookings,
    m.room_nights_sold,
    (inv.total_rooms * mw.active_days) AS available_room_nights,
    ROUND(m.room_nights_sold * 100.0 / NULLIF(inv.total_rooms * mw.active_days, 0), 2) AS occupancy_pct,
    ROUND(m.room_revenue * 1.0 / NULLIF(m.room_nights_sold, 0), 2) AS adr,
    ROUND(m.room_revenue * 1.0 / NULLIF(inv.total_rooms * mw.active_days, 0), 2) AS revpar,
    m.room_revenue,
    m.linked_dining_revenue,
    m.total_revenue,
    
    -- Window Function 1: Room type's share of total room revenue within that month
    ROUND(
        m.room_revenue * 100.0 / NULLIF(SUM(m.room_revenue) OVER (PARTITION BY m.booking_month), 0),
        2
    ) AS monthly_rev_share_pct,
    
    -- Window Function 2: Month-over-Month (MoM) room revenue growth per room type
    ROUND(
        (m.room_revenue - LAG(m.room_revenue) OVER (PARTITION BY m.room_type ORDER BY m.booking_month))
        * 100.0 / NULLIF(LAG(m.room_revenue) OVER (PARTITION BY m.room_type ORDER BY m.booking_month), 0),
        2
    ) AS mom_room_rev_growth_pct

FROM monthly_room_agg m
INNER JOIN room_inventory inv
    ON m.room_type = inv.room_type
INNER JOIN month_window mw
    ON m.booking_month = mw.booking_month
ORDER BY m.booking_month, m.room_type;