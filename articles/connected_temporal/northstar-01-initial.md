# Northstar Transit: duplicate charges during the August ticket outage

Fictional source document created for local retrieval experiments. All organizations, products, people and events in this document are synthetic.

Published: 2026-08-03T09:25:00+07:00
Time zone: Asia/Bangkok (UTC+07:00).

## Initial customer notice

At 2026-08-03T09:10:00+07:00, Northstar Transit began investigating failed ticket purchases on its mobile ticketing service. The affected service is the ticket-payment backend in the Eastern Loop network; train operation and station power remain normal. Passengers with an existing valid ticket may continue to travel.

The incident desk's preliminary reconciliation indicates that 1,200 passengers were charged twice. This is an early estimate based on customer identifiers in retry logs, not a completed settlement-ledger audit. Support staff are asking customers to retain receipts. No refund completion time has been established.

Engineers suspect that a retry path in the payment adapter is issuing a second charge when the first acknowledgement is delayed. That is a working hypothesis, not a confirmed root cause. The team has disabled automatic retries for new mobile purchases while it investigates. Ticket sales have not yet been declared restored.

This notice describes the interruption that started on August 3. It does not describe a station-terminal hardware failure or a planned train timetable change.
