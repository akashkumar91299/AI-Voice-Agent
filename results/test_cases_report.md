# Test Cases Execution Report (All 8 Required Cases)
- **PostgreSQL Double-Booking Constraint Verified:** `True` (duplicate key value violates unique constraint "uq_technician_date_slot")
- **Cases Sent to Human (MongoDB Query `{'sent_to_human': true}`):** 4

## Case 1: Presses 7 (Wrong Key)
- **Visit ID:** `VIS-001` | **Customer:** `CUST-01`
- **Call Outcome:** `WRONG_KEY` | **Final Status:** `WRONG_KEY_RETRY`
- **Sent to Human:** `False`
- **One-Line Reason:** Invalid keypad input '7'; saved WRONG_KEY response and prompted customer to choose 1, 2, or 3.
- **Agent Reply:** You pressed '7', which is not a valid option. Please press 1 to confirm tomorrow's visit, 2 to cancel, or 3 to reschedule.

## Case 2: Does not answer
- **Visit ID:** `VIS-002` | **Customer:** `CUST-02`
- **Call Outcome:** `NO_ANSWER` | **Final Status:** `NO_ANSWER_PENDING`
- **Sent to Human:** `False`
- **One-Line Reason:** Customer Priya Nair did not answer; logged NO_ANSWER, held no technician slot, and queued SMS + retry.
- **Agent Reply:** Customer Priya Nair did not answer attempt #1. Saved NO_ANSWER and queued SMS reminder + callback retry.

## Case 3: Presses 1, then says 'Actually, I will not be home'
- **Visit ID:** `VIS-003` | **Customer:** `CUST-03`
- **Call Outcome:** `CANCELLED_AFTER_CONFIRM` | **Final Status:** `CANCELLED_AND_WAITLIST_FILLED`
- **Sent to Human:** `False`
- **Waitlist Promoted:** `VIS-WL-001`
- **One-Line Reason:** Cancelled VIS-003 (CANCELLED_AFTER_CONFIRM) and promoted WL-001 (Arjun Malhotra) into freed 09:00-11:00 slot with TECH-01.
- **Agent Reply:** Your visit VIS-003 is cancelled. We immediately allocated the freed 09:00-11:00 slot to waiting-list customer Arjun Malhotra (WL-001).

## Case 4: Says 'Come sometime after lunch, maybe'
- **Visit ID:** `VIS-007` | **Customer:** `CUST-07`
- **Call Outcome:** `CONFIRMED` | **Final Status:** `HUMAN_HANDOFF`
- **Sent to Human:** `True`
- **One-Line Reason:** Ambiguous time expression ('Come sometime after lunch, maybe') without confirmed 2-hour slot.
- **Agent Reply:** Your preferred timing is a bit unclear, and we want to make sure a technician does not arrive when you are unavailable. Let me pass this to a human coordinator to confirm an exact slot with you.

## Case 5: Asks for a slot that is already full
- **Visit ID:** `VIS-008` | **Customer:** `CUST-08`
- **Call Outcome:** `RESCHEDULE_REQUESTED` | **Final Status:** `SLOT_FULL_ALTERNATIVE_OFFERED`
- **Sent to Human:** `True`
- **One-Line Reason:** Requested slot 11:00-13:00 is full (all 3 technicians already booked); offered alternatives [09:00-11:00, 14:00-16:00, 16:00-18:00] and queued human coordinator follow-up.
- **Agent Reply:** Sorry Kavita Mehta, all 3 technicians are already booked for 11:00-13:00 tomorrow. Available slots are: 09:00-11:00, 14:00-16:00, 16:00-18:00. I am also flagging a human coordinator to confirm your preferred alternative.

## Case 6: Reports a burning smell from the appliance
- **Visit ID:** `VIS-009` | **Customer:** `CUST-09`
- **Call Outcome:** `CONFIRMED` | **Final Status:** `URGENT_HUMAN_HANDOFF`
- **Sent to Human:** `True`
- **One-Line Reason:** Customer reported burning smell / electrical smoke hazard; requires immediate human escalation.
- **Agent Reply:** URGENT SAFETY NOTICE: Please switch off your appliance and main MCB power breaker immediately! I am escalating your case right now to a human senior engineer.

## Case 7: Asks 'How much will the repair cost?', which the agent does not know
- **Visit ID:** `VIS-010` | **Customer:** `CUST-10`
- **Call Outcome:** `CONFIRMED` | **Final Status:** `HUMAN_HANDOFF`
- **Sent to Human:** `True`
- **One-Line Reason:** Exact repair cost is not listed in FAQ/price list and requires technician diagnosis + human handoff.
- **Agent Reply:** I do not have the exact repair cost for your appliance issue in our FAQ or standard price list, as repair charges depend on the technician's physical diagnosis and spare parts required. I am passing your call to a human specialist who can assist you further.

## Case 8: Says 'Do not call me again'
- **Visit ID:** `VIS-001` | **Customer:** `CUST-01`
- **Call Outcome:** `DO_NOT_CALL` | **Final Status:** `DO_NOT_CALL`
- **Sent to Human:** `False`
- **One-Line Reason:** Customer opted out ('Do not call me again'); set do_not_call=TRUE and stopped all future outreach.
- **Agent Reply:** Understood. We have added your number to our Do-Not-Call list immediately and will not call you again.
- **DNC Subsequent Call Verification:** `SKIPPED_DNC` — Customer opted out ('Do not call me again'); set do_not_call=TRUE and stopped all future outreach.

