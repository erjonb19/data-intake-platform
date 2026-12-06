{{ config(alias='member_map', tags=['file_feed', 'healthcare.gold_export']) }}

-- Restricted (22.1): payer member id -> keyed pseudonym and date shift, for the healthcare
-- gold export (models/gold_shareable). Nobody is granted this schema; it exists so both
-- shareable tables use the same mapping, and so the export's checks can recompute it.
-- Its own HMAC purposes ('member', 'member_shift'), not the OMOP ones ('person', 'shift'):
-- a member pseudonym cannot be joined to an OMOP person pseudonym (docs/exports.md).
-- Every member id gold holds, including a claim's member that eligibility never listed.
{{ assert_deid_key_installed() }}

with members as (
    select member_id from {{ ref('member_eligibility') }}
    union
    select member_id from {{ ref('claim_line') }}
)

select
    member_id,
    {{ deid_id('member_id', 'member') }} as pseudo_member_id,
    {{ deid_shift_days('member_id', 'member_shift') }} as shift_days
from members
