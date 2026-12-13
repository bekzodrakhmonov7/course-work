# Runbook: rill

rill is the service that receives meter readings. This runbook says what to do when one of its alerts fires. The alerts are posted in #alerts-ingest and page the engineer on call.

## RillBacklogHigh

Fires when more than 50,000 readings have been waiting in sluice for 10 minutes.

1. Open the dashboard "rill / overview" and check whether the consumers are running.
2. If the consumers are down or stuck, restart them:
   `kubectl rollout restart deployment/rill-consumer -n ingest`
3. Never purge the queue. Purged readings are lost for billing and cannot be sent again by the meters.
4. If the backlog does not start to fall within 15 minutes of the restart, page the Ingest squad lead.

## RillGatewaySilent

Fires when a gateway has sent nothing for 45 minutes between 6:00 and 22:00.

1. Check the status page of the radio network partner. If the partner reports the gateway as down, note the partner's incident number in the alert and wait.
2. If three or more gateways of the same utility are silent, open a Sev2 incident.
3. A single silent gateway at night is not an incident: the alert does not fire between 22:00 and 6:00.

## RillImplausibleSpike

Fires when more than 2% of the readings of one hour fail the plausibility check.

1. Look at the table "rejected readings" on the dashboard: is it one utility, one meter model or everything?
2. One meter model: it may be a firmware problem. Tell Customer Support and the Ingest squad lead; do not change the plausibility rules yourself.
3. Everything: a recent release of rill is the likely cause. Roll it back as the release checklist describes.

## Useful commands

- Show the consumers: `kubectl get pods -n ingest -l app=rill-consumer`
- Show the queue length: `sluice-admin depth readings.incoming`
## RillDuplicateFlood

Fires when more than 10% of the readings of one hour are duplicates.

1. Find the gateway that sends the duplicates in the panel "duplicates by gateway".
2. A single gateway resending is usually a fault on the partner's side: report it to the radio network partner with the gateway's identifier.
3. Duplicates are dropped by rill, so no reading is counted twice; there is no need to act at night.

## After an incident with rill

Check the next morning that the readings of the affected hours have arrived in the portal for a sample of meters of each affected utility, and note the result in the incident channel.
