{{ config(alias='claim_line') }}

-- De-identified gold.claim_line (22.1): keyed pseudonyms for the claim line, claim and
-- member ids (the member's the same as in member_eligibility), the service date moved by
-- the member's shift. Codes, amounts and the payer as gold has them. No file dates or
-- file hashes.
select
    {{ deid_id('c.claim_line_id', 'claim_line') }} as claim_line_id,
    {{ deid_id('c.claim_id', 'claim') }} as claim_id,
    c.line_number,
    m.pseudo_member_id as member_id,
    {{ shift_date('c.service_date') }} as service_date,
    c.place_of_service,
    c.procedure_code,
    c.procedure_system,
    c.billed_amount,
    c.allowed_amount,
    c.paid_amount,
    c.coinsurance_amount,
    c.deductible_amount,
    c.payer
from {{ ref('claim_line') }} as c
inner join {{ ref('deid_member_map') }} as m on m.member_id = c.member_id
