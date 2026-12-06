# HubSpot Deal Workflow Not Enrolling Deals

*Completed October 12, 2026*

| Ticket | Status | Location | System |
|---|---|---|---|
| Lead routing workflow | Resolved | Corporate | HubSpot |

## Ticket Summary
The sales team reported that new event leads were not being assigned to reps. The deal-based round robin workflow showed zero enrollments for three days even though new deals were being created by the booking platform sync.

## Findings
- The workflow enrollment trigger required "Deal pipeline is Events" AND "Lead source is known".
- The booking platform sync had started writing the lead source to a new custom property after a connector update, so "Lead source" stayed empty on new deals.
- Re-enrollment was turned off, so deals that later got a lead source never entered the workflow.

## Actions Completed
- Changed the trigger to use the new custom property the sync now populates.
- Turned on re-enrollment for the lead source property change.
- Used "Enroll existing records" to enroll the 14 deals created in the last three days.
- Created a test deal and confirmed it enrolled and got an owner within one minute.

## Final State
New event deals enroll and are assigned by round robin. The 14 missed deals were assigned.

## User Communication
Let the VP of Sales know the routing was fixed and that the 14 leads from the last three days now have owners.

## Operational Notes
- After any connector update, check which properties the sync writes to. Workflows keyed to the old property fail silently.
- Check a workflow's enrollment history first when routing stops. Zero enrollments means a trigger problem, not an assignment problem.
