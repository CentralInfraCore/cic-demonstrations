<!-- SPDX-License-Identifier: CC-BY-NC-SA-4.0 -->
# Can the Relay's resolution mechanism be wired into the harness? (BB-F6, assessment only; nothing is built)

**Short answer.** The mechanism exists, is configured in the black-box release, and the harness can reach it. What is missing is one driver step, and the
faults the mock can inject are, by the mechanism's design, not the ones it resolves. Wiring it in is a harness-side change of moderate size; it is not a
production feature. Until a separate decision, the harness keeps the documented behaviour: after an uncertain write the target stays `TARGET_UNCERTAIN`.

## What exists (read in the pinned Relay tree, `500da2b`)

- `POST /v1/controlled-write/resolve` (`cmd/relay/controlled_write_create.go:381-`, authenticated, registered in `api_auth.go:217`). Body: `kind`, a resolution
  Decision, the resolver's Approval, and `evidence_base64` (the host's kept record of the request, as the Decision's `evidence_digest` names it).
- The Decision is a small document (`approval.KindResolutionDecision`): `uncertain_approval_digest`, `uncertain_decision_digest`, `target`, `outcome`
  (`EFFECTED` / `NOT_EFFECTED`), `evidence_digest`, validity window, `bundle_version`. The existing tests build it in `e2e_request_resolution_test.go:29-42`
  (`resolveWriteBody`) and fetch the evidence through the Relay's own evidence endpoint (`keptEvidence`).
- The black-box release configures what the handler needs: `CIC_CONTROLLED_WRITE_RESOLUTION_JUDGE=/demo/config/judge.json` in `relay.env`, and
  `request-pins.json` / `instance-request-pins.json` (create: accepted 200/201, refused 400/409 [instance: 400/404/409]; update: accepted 200, refused 412).

## What is missing

1. **A driver step.** `cmd/relay/demo_kinds_drive_test.go` (the only driver the harness has) has no `resolve` step and no code that builds a resolution Decision.
   The helpers are unexported test code of the Relay tree. Two ways, neither a production function: (a) a harness-owned `_test.go` overlaid on a scratch
   copy of the Relay tree when the driver is compiled (the tree stays unedited, the driver is built from the copy); (b) a step added to the Relay's own driver
   (a change in the Relay repository: a finding, not an edit here).
2. **An uncertain state the mechanism can resolve.** The resolution rests on the answer the *host* recorded, and only an answer the operation *pins*
   (`TestAnUpdateResolutionFollowsThePinnedAnswerOnly`, `TestAnUpdateThatGotNoAnswerStaysUncertainAndIsNotSentAgain`, `TestWithoutThePinsAnUncertainUpdateCannotBeResolved`).
   The existing tests create that state **inside** the Relay: the provider's answer is recorded by the host, then the engine loses it and restarts.
   The mock injects faults **at the provider**: a 500 is not a pinned answer and a dropped connection has no answer at all. So BB-08's write faults w1 (500),
   w3/w5 (connection dropped) and w4 (500 after applying) stay uncertain **by design**: the mechanism is not supposed to resolve them. Only a fault that makes
   the host record a pinned answer and then loses it inside the Relay resolves, and the black-box run has no way to inject that.

## Consequence

- What the harness can honestly show today: the uncertain state appears (`UNCERTAIN`, HTTP 202), the next attempt on the target is refused
  (`TARGET_UNCERTAIN`), the provider's own audit says whether the write was applied (w4, w5 applied; w1, w3 not) and a fresh observation judges the result.
  BB-08 grades exactly that. The mechanism's own tests (hermetic, in the Relay repository) cover the resolution.
- To exercise `resolve` end to end in the black box, the needed pieces are: the driver step (a), a way to restart the Relay between the host's record and the
  engine's commit (a Relay-internal fault hook, which does not exist in the release), and an Approval by the configured approver key (a release artifact).
  That is a separate piece of work with an owner decision on (a) versus (b); no production function has to be built for either.
