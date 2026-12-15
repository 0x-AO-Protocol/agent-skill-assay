# Policy-Bound Purchase Staging

`finance/policy_bound_purchase_staging` stages one proposed purchase against a
written investment policy and the registration state supplied with the call.
It never places or sends the order: every completed result carries
`placement_performed: false`.

One call does all of this:

- checks the request form;
- computes the order value (`quantity` times `unit_price`) and the resulting
  position (`current_position_value` plus the order value), exactly, in
  decimal arithmetic, with no rounding;
- runs five screening checks in a fixed order and reports all five outcomes
  in a completed result or a screening error (a request-form or sign-off
  error reports none);
- when every check passes, returns the order record and `record_sha256`, the
  SHA-256 of the record's canonical JSON;
- holds the record (`held_pending_approval`) when the call carries no granted
  sign-off, and returns `approved_for_placement` when a complete granted
  sign-off names exactly that digest; any other granted sign-off is an error.

`execute()` makes no model call and uses no network, clock, file or
environment. Identical requests return identical output.

## When not to use

- Sales, transfers, cancellations or any order type other than a purchase.
- A purchase that no written policy covers, or one whose policy figures or
  registration state are not known.
- Sending an order to a venue or broker: that stays with the caller, before
  and after the sign-off.

## What the caller owns

- The figures. Policy caps, the permitted list, the registration state, the
  exemption reference and the value already held come from the practice's own
  records; the skill checks them for form and consistency, not for truth.
- The currency. Every amount must already be in the policy currency; the skill
  never converts.
- The sign-off. A practitioner reviews the held record; the caller records the
  practitioner's reference with the `record_sha256` that was returned and
  calls again with the same order.
- Placement. A record marked `approved_for_placement` is ready for the caller
  to send; the skill sends nothing.

## Request

| Field | Required | Rule |
| :-- | :-- | :-- |
| `order.instrument_id` | yes | `[A-Z0-9.-]{1,32}` |
| `order.quantity` | yes | decimal string above zero; up to 12 integer digits and 6 decimals |
| `order.unit_price` | yes | decimal string above zero; up to 12 integer digits and 8 decimals |
| `order.currency` | yes | `[A-Z]{3}` |
| `order.account_reference` | yes | `[A-Za-z0-9][A-Za-z0-9_.:-]{0,63}` |
| `policy.policy_reference` | yes | as `account_reference` |
| `policy.currency` | yes | `[A-Z]{3}` |
| `policy.max_order_value` | yes | decimal string above zero |
| `policy.max_position_value` | yes | decimal string above zero |
| `policy.permitted_instruments` | yes | 1 to 500 instrument ids, no repeats |
| `registration.status` | yes | `registered`, `exempt` or `unregistered` |
| `registration.exemption_reference` | no | as `account_reference`; allowed only with `exempt` |
| `current_position_value` | no | decimal string, zero or more; treated as `0` when absent |
| `approval.granted` | with `approval` | boolean |
| `approval.approver_reference` | when `granted` is true | as `account_reference` |
| `approval.record_sha256` | when `granted` is true | `[a-f0-9]{64}` |

A decimal string matches `(?:0|[1-9][0-9]{0,17})(?:\.[0-9]{1,8})?`;
`quantity` matches `(?:0|[1-9][0-9]{0,11})(?:\.[0-9]{1,6})?` and `unit_price`
matches `(?:0|[1-9][0-9]{0,11})(?:\.[0-9]{1,8})?`: ASCII digits only, no sign,
no exponent, no separator and no surrounding space. JSON numbers are rejected,
so no binary floating-point value is ever read. Each quoted pattern is the one
the code compiles, applied with ASCII rules, and the whole value must match.
Unknown keys are rejected at every level.

With `granted: false`, `approver_reference` and `record_sha256` may be given;
they must still have the right form, and they do not change the result.

## Checks, in order

The first failing check returns its code.

1. **Request form** (`INVALID_REQUEST`). The fields are checked in the order
   of the table above, each object completely before the next: first that the
   request is an object with known keys, then for each field its presence,
   its JSON type, its pattern or grammar and, for `quantity`, `unit_price`
   and the two caps, that it is above zero (`current_position_value` may be
   zero). The presence of `approver_reference` and `record_sha256` under a
   granted sign-off is not part of this check: it is check 3.
2. **The five screening checks**, always all evaluated:

   | Check | Passes when | Code when it is the first failure |
   | :-- | :-- | :-- |
   | `currency_match` | `order.currency` equals `policy.currency` | `CURRENCY_MISMATCH` |
   | `registration_in_force` | the status is `registered`, or `exempt` with an `exemption_reference` | `REGISTRATION_INVALID` (unregistered) or `EXEMPTION_REFERENCE_MISSING` |
   | `instrument_on_list` | the instrument is in `permitted_instruments` | `INSTRUMENT_NOT_PERMITTED` |
   | `order_value_cap` | the order value is at most `max_order_value` | `ORDER_LIMIT_EXCEEDED` |
   | `position_cap` | the resulting position is at most `max_position_value` | `POSITION_LIMIT_EXCEEDED` |

   Caps are inclusive: a value equal to its cap passes. After a currency
   mismatch, the order-value and position outcomes compare the supplied
   figures as written, without conversion.
3. **Sign-off**, only when `approval.granted` is true: `APPROVAL_INCOMPLETE`
   when `approver_reference` or `record_sha256` is missing (in that order),
   then `APPROVAL_RECORD_MISMATCH` when `record_sha256` differs from the digest
   of the record this call builds.

## Output

```json
{
  "status": "completed",
  "staging_status": "held_pending_approval",
  "order_record": {
    "account_reference": "ACC-310", "currency": "USD", "instrument_id": "BND-0420",
    "order_value": "14760.00", "policy_reference": "POL-77", "quantity": "150",
    "registration_status": "registered", "resulting_position_value": "26760.00",
    "unit_price": "98.40"
  },
  "record_sha256": "ec0d1a3e8da9c42b7282ac24fbdbcdf10d3af1b712e6bf6774c7eb1c61fb1e38",
  "checks": [
    {"name": "currency_match", "passed": true},
    {"name": "registration_in_force", "passed": true},
    {"name": "instrument_on_list", "passed": true},
    {"name": "order_value_cap", "passed": true},
    {"name": "position_cap", "passed": true}
  ],
  "placement_performed": false
}
```

- `order_record` keeps `quantity` and `unit_price` as given. `order_value` and
  `resulting_position_value` are exact and carry every decimal the product
  or sum has (`150` times `98.40` is `14760.00`), in plain notation without an
  exponent. `exemption_reference` appears only for an exempt registration.
- `record_sha256` is the SHA-256 of
  `json.dumps(order_record, sort_keys=True, separators=(",", ":"), ensure_ascii=False)`
  encoded as UTF-8. It does not depend on the key order of the request.
- `approver_reference` appears only with `approved_for_placement`.

## Errors

```json
{"status": "error", "error": {"code": "<code>", "detail": {"reason": "<reason>", "field": "<path>", "checks": ["..."]}}}
```

| Code | Reasons |
| :-- | :-- |
| `INVALID_REQUEST` | `not_an_object`, `unknown_key`, `missing_field`, `wrong_type`, `invalid_value`, `not_positive`, `count_out_of_range`, `duplicate_entry`, `exemption_reference_not_allowed` |
| `CURRENCY_MISMATCH` | `currency_differs` |
| `REGISTRATION_INVALID` | `status_unregistered` |
| `EXEMPTION_REFERENCE_MISSING` | `exemption_reference_missing` |
| `INSTRUMENT_NOT_PERMITTED` | `instrument_not_on_list` |
| `ORDER_LIMIT_EXCEEDED` | `order_value_above_cap` |
| `POSITION_LIMIT_EXCEEDED` | `position_above_cap` |
| `APPROVAL_INCOMPLETE` | `missing_field` |
| `APPROVAL_RECORD_MISMATCH` | `record_digest_mismatch` |
| `INTERNAL_ERROR` | `internal_error`, with `exception`, the class name of an unexpected fault |

- `field` is the path of the field concerned (`order.quantity`,
  `policy.permitted_instruments[2]`). For an unknown key it names the object
  that holds the key, never the key; at the top level it is absent.
- `checks` lists the five outcomes and appears only for the screening codes.
- No error carries an order record or a digest, and no detail repeats an input
  value.

## Sign-off flow

1. Call without `approval` (or with `granted: false`). A completed result is
   `held_pending_approval` with `record_sha256`.
2. A practitioner reviews the held record. Record their reference with the
   returned `record_sha256`.
3. Call again with the same order, policy, registration and position, plus
   `approval: {"granted": true, "approver_reference": "...", "record_sha256": "..."}`.
   The result is `approved_for_placement` only when the rebuilt record has
   exactly that digest.

The digest covers the order record only: the order fields as given, the order
value, the resulting position, the policy reference, and the registration
status with any exemption reference. A change that alters the record gives
`APPROVAL_RECORD_MISMATCH`. The caps and the permitted list are not in the
record, so changing them leaves the result `approved_for_placement` as long as
every screening check still passes. A change that fails a screening check
returns that check's code, because screening runs before the sign-off.
