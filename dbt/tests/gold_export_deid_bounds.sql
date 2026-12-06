{{ config(tags=['file_feed', 'healthcare.gold_export']) }}

-- 22.1: the healthcare gold export's de-identification stays inside its bounds. Fails on
-- any row returned:
--   - a year of birth before the top-coding year (reference year - 90), i.e. an age over
--     90 that should have been top-coded;
--   - a member's date shift that is 0 or outside 1 to 180 days either way.
-- Counts and reasons only, never a member id.
{% set ref_year = var('deid_reference_date')[:4] | int %}

select 'year_of_birth before ' || {{ ref_year - 90 }} as reason, count(*) as members
from {{ ref('share_member_eligibility') }}
where year_of_birth < {{ ref_year - 90 }}
having count(*) > 0

union all

select 'shift_days 0 or beyond 180' as reason, count(*) as members
from {{ ref('deid_member_map') }}
where shift_days = 0 or abs(shift_days) > 180
having count(*) > 0
