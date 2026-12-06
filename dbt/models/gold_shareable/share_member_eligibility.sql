{{ config(alias='member_eligibility') }}

-- De-identified gold.member_eligibility (22.1): a keyed pseudonym for the member id, year
-- of birth only (from the shifted birth date, ages 90 and over top-coded). No names, birth
-- date, patient_ref, file dates or file hashes, and no coverage dates: the payer generators
-- start coverage at max(birth date, 2020-01-01) and end it at death, so a shifted coverage
-- date would give away the member's shift (and with it every real service date), their
-- birth date or their death date (docs/exports.md).
{% set ref_date = "date '" ~ var('deid_reference_date') ~ "'" %}
select
    m.pseudo_member_id as member_id,
    case
        -- timestamp, not timestamptz (which age() would pick for dates): no time zone or
        -- DST hour can move a birthday across the 90-year line.
        when extract(year from age({{ ref_date }}::timestamp, {{ shift_date('e.dob') }}::timestamp)) >= 90
            then extract(year from {{ ref_date }})::integer - 90
        else extract(year from {{ shift_date('e.dob') }})::integer
    end as year_of_birth,
    e.sex,
    e.plan_code,
    e.in_latest_file
from {{ ref('member_eligibility') }} as e
inner join {{ ref('deid_member_map') }} as m on m.member_id = e.member_id
