-- sql/01_reconciliation.sql
-- Cross-system revenue reconciliation and data quality audit across PMS, POS, and Finance Ledger.

WITH ranked_pms AS (
    -- Assign row numbers to isolate duplicate booking_ids before cross-table joins
    SELECT
        booking_id,
        guest_id,
        room_type,
        check_in,
        check_out,
        nightly_rate,
        total_amount,
        status,
        channel,
        ROW_NUMBER() OVER (PARTITION BY booking_id ORDER BY check_in) AS rn
    FROM pms_bookings
),
deduped_pms AS (
    -- Keep one canonical record per booking_id to prevent fan-out duplication during reconciliation
    SELECT
        booking_id,
        guest_id,
        room_type,
        check_in,
        check_out,
        nightly_rate,
        total_amount,
        status,
        channel
    FROM ranked_pms
    WHERE rn = 1
),
pms_ledger AS (
    -- Pre-aggregate finance ledger entries per booking to safely handle split/multiple payments
    SELECT
        ref_id,
        SUM(amount_posted) AS total_posted,
        COUNT(*) AS ledger_entries
    FROM finance_ledger
    WHERE source_system = 'PMS'
    GROUP BY ref_id
)

-- 1. Duplicate booking IDs in raw PMS export
SELECT
    'DUPLICATE_BOOKING' AS anomaly_type,
    'PMS' AS source_system,
    booking_id AS record_id,
    MAX(total_amount) AS expected_amount,
    NULL AS actual_amount,
    0.0 AS discrepancy_amount,
    'Duplicate booking_id appears ' || COUNT(*) || ' times in raw export' AS details
FROM pms_bookings
GROUP BY booking_id
HAVING COUNT(*) > 1

UNION ALL

-- 2. Checked-out stays missing from finance ledger (unposted revenue)
SELECT
    'UNPOSTED_STAY' AS anomaly_type,
    'PMS -> Finance' AS source_system,
    p.booking_id AS record_id,
    p.total_amount AS expected_amount,
    0.0 AS actual_amount,
    p.total_amount AS discrepancy_amount,
    'Guest checked out (' || p.check_out || ') with no matching PMS ledger entry' AS details
FROM deduped_pms p
LEFT JOIN pms_ledger l
    ON p.booking_id = l.ref_id
WHERE p.status = 'Checked-out'
  AND l.ref_id IS NULL

UNION ALL

-- 3. Cancelled bookings with positive payments still posted in finance ledger
SELECT
    'CANCELLED_BUT_POSTED' AS anomaly_type,
    'Finance' AS source_system,
    p.booking_id AS record_id,
    0.0 AS expected_amount,
    l.total_posted AS actual_amount,
    l.total_posted AS discrepancy_amount,
    'Booking is Cancelled in PMS but payment remains posted in ledger' AS details
FROM deduped_pms p
INNER JOIN pms_ledger l
    ON p.booking_id = l.ref_id
WHERE p.status = 'Cancelled'
  AND l.total_posted > 0

UNION ALL

-- 4. Amount discrepancies between PMS total and Finance posted amount
SELECT
    'AMOUNT_DISCREPANCY' AS anomaly_type,
    'PMS vs Finance' AS source_system,
    p.booking_id AS record_id,
    p.total_amount AS expected_amount,
    l.total_posted AS actual_amount,
    ROUND(p.total_amount - l.total_posted, 2) AS discrepancy_amount,
    'Channel: ' || COALESCE(p.channel, 'Unknown') || ' | Variance exceeds $0.01 tolerance' AS details
FROM deduped_pms p
INNER JOIN pms_ledger l
    ON p.booking_id = l.ref_id
WHERE p.status = 'Checked-out'
  AND ABS(p.total_amount - l.total_posted) > 0.01

UNION ALL

-- 5. Missing critical metadata fields (NULL nightly_rate or channel)
SELECT
    'MISSING_REQUIRED_FIELD' AS anomaly_type,
    'PMS' AS source_system,
    p.booking_id AS record_id,
    p.total_amount AS expected_amount,
    NULL AS actual_amount,
    0.0 AS discrepancy_amount,
    'Missing field(s): ' ||
        CASE
            WHEN p.nightly_rate IS NULL AND p.channel IS NULL THEN 'nightly_rate, channel'
            WHEN p.nightly_rate IS NULL THEN 'nightly_rate'
            ELSE 'channel'
        END AS details
FROM deduped_pms p
WHERE p.nightly_rate IS NULL
   OR p.channel IS NULL

UNION ALL

-- 6. Orphan POS dining orders linked to non-existent booking_ids (excluding walk-ins)
SELECT
    'ORPHAN_POS_BOOKING' AS anomaly_type,
    'POS -> PMS' AS source_system,
    pos.order_id AS record_id,
    pos.total_charge AS expected_amount,
    NULL AS actual_amount,
    pos.total_charge AS discrepancy_amount,
    'POS order references non-existent booking_id: ' || pos.booking_id AS details
FROM pos_dining pos
LEFT JOIN deduped_pms p
    ON pos.booking_id = p.booking_id
WHERE pos.booking_id IS NOT NULL
  AND p.booking_id IS NULL

ORDER BY anomaly_type, record_id;