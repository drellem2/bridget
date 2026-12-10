# Changelog

All notable changes to bridget will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

Thread-per-conversation UX and a transport-agnostic core. Every addition is
opt-in: with no new keys set, bridget behaves exactly as v1.x did.

### Fixed

- **Retracted: ~966 open threads were NOT what stopped Daniel's Discord client
  rendering `#log` (mg-2ab2).** mg-27e0 shipped that causal claim into the
  CHANGELOG, the README, two source comments, a design doc and the test suite.
  It is refuted, and the refutation is one API call: the guild held **971**
  active threads (re-derived for mg-2ab2) — up from the mayor's 966, with **zero**
  archived — at the moment the channel was readable again. A client that could
  not render 966 renders 971.
  The standing population is not the variable.

  What the measurements say instead — offered as the leading explanation, not as
  a proven cause, because the same adjacency reasoning is what produced the
  claim being retracted here. bridget was **not** down for the preceding
  three days, though its stdout log is silent for 71h28m and reads that way:
  `bridget.err.log` carries **40,449** `ClientConnectorDNSError: Cannot connect
  to host discord.com:443 ... nodename nor servname provided` lines from
  2026-08-16T06:41:09Z to 2026-08-19T06:48:43Z. The process was alive, unable to
  resolve DNS, and queueing. When connectivity returned at ~06:49Z the backlog
  drained as a **burst**: 122 threads created in the 06:00Z hour, peak **27 in
  the 06:56Z minute**, against 36 for the whole rest of the day, and
  `relay: 171 delivered in the last 262762s`. The rate had collapsed to ≤2/min
  by 07:00Z — before either of the restarts that were credited with the fix.

  **Daniel diagnosed this himself at 09:35:28Z**, twelve minutes before the
  forensics ticket was filed, in reply to the third request to authorise
  archiving the backlog: *"The fleet was down for a couple days so probably what
  happened was the bridge came up and a bunch of automated alerts blew up the
  server. Another instance of needing better deduplication in the bridge I bet."*
  Every clause checks out. It was read as a non-answer to the archive question
  rather than as evidence.

  One of the three symptoms mg-27e0 bundled was never a rendering failure: *"the
  bot has a grey status icon so it looks not active"* is the presence indicator
  working correctly, because for those 71 hours the bot genuinely could not
  reach Discord. It was evidence for the outage, and it was read as evidence for
  the render theory.

  Corrected in place rather than deleted, because the wrong cause is the useful
  part of the record: `README.md`, `docs/outstanding-ux.md`, `test.sh`,
  `tests/test_thread_cap.py`, `bridget_core/conversations.py` and two comments in
  `bridget`. The startup line's *"the backlog is archived separately"* was checked
  and is **true** — 958 threads created before the 09:08Z deploy still carry
  `auto_archive_duration=1440` and the 13 created after carry `60`, so the build
  never touched the backlog. The bound itself stays: an unbounded
  thread-per-conversation generator in one channel is a liability regardless. It
  is hygiene, not the remedy for this incident. Full measurements, including the
  ~2h45m between the burst decaying and Daniel reporting the channel readable
  that this evidence does **not** close, are in
  [`docs/thread-render-forensics.md`](docs/thread-render-forensics.md).

- **bridget's receiving half now has an instrument, and can recover a message
  the gateway never delivered (mg-8961).** Successor to mg-879c, which fixed the
  outbound instruments and left the inbound half with nothing to repair.
  `grep -n "print(" bridget`, restricted to `on_message` / `handle_command` /
  `reply_in_conversation` / `handle_channel_message`, returned **zero**: a
  message from Daniel that arrived, was handled, was refused, or was ignored all
  wrote the same nothing. The only receipt was the reaction on his own Discord
  message, and that exists solely on the thread path.

  What that cost, measured by a read-only REST sweep of every guild channel and
  the human DM on 2026-08-19:

  ```
  08-15T15:55:06Z  DM  "mail have pm-onethird mail me an update please"  -> mayor/
  08-19T07:37:05Z  DM  "Mail pause one third once the executive ..."     -> NOWHERE
  08-19T07:39:59Z  DM  "Mail pause one third once the executive ..."     -> NOWHERE
  ```

  Both 08-19 messages arrived inside the 07:30:00–07:38:10Z resolver wedge
  (mg-3f08). The verb parse is case-insensitive and `POGO_MAIL_RECIPIENT`
  defaults to `mayor`, so had `on_message` fired, mail would exist; none does, in
  any of the seven watched boxes, and no error was logged anywhere. The process
  was SIGTERMed at 07:43:06 and re-IDENTIFYed at 07:43:11, and Discord replays
  nothing across a fresh IDENTIFY. Daniel retried once, three minutes apart, got
  no answer either time, and reported the bridge as "flaky".

  Three things were missing and each fails differently, so each got its own fix:

  - **A receipt for every inbound branch.** One `inbound: recv` line as a message
    is accepted and one `inbound: done … route=… outcome=…` line once it is
    routed, under a grep token distinct from `relay:` / `relay-stall:` /
    `agent-mail:`. Two lines rather than the one the ticket asked for, because a
    line written after routing cannot record a message whose handler raised,
    hung, or was killed — which is this ticket's own failure class; a `recv` with
    no `done` is now itself the finding. An unrecognised command is visibly
    `outcome=unrecognised` rather than silence, and the unmapped-channel path
    that used to `return` with no trace now names the channel that refused to
    route. `BRIDGET_INBOUND_RECEIPTS=0` restores the old silence.
  - **Gateway state.** `client.run(TOKEN, log_handler=None)` suppresses
    discord.py's own connect/disconnect/resume logging, so nothing in either log
    said the gateway dropped on 08-16 or came back on 08-19 — the only evidence
    was a bare `logged in as` appearing mid-run. Four explicit handlers now
    journal it under a `gateway:` token, and the load-bearing distinction is
    RESUME versus IDENTIFY: a RESUME replays what the socket missed and says so,
    a re-IDENTIFY replays nothing and says *that*. Explicit handlers rather than
    a `log_handler`, so library noise stays out of the file people grep.
  - **Gap recovery.** A log can record what arrived; it cannot record what did
    not. On every `on_ready` bridget now sweeps the human DM, the log channel and
    each inbound-mapped channel by REST from the last message it finished
    routing (`~/.pogo/bridget.inbound-seen.json`), and replays anything new
    through **the same router** the gateway path uses. That would have recovered
    both lost messages. It is at-least-once by design — the resume point is
    written *after* routing, so a crash mid-handle replays rather than drops,
    because a duplicate mail is visible and a lost one is not. A surface with no
    state adopts its current head and replays nothing, so upgrading does not
    re-run months of DM history. `BRIDGET_INBOUND_CATCHUP_LIMIT` (50/surface) and
    `BRIDGET_INBOUND_CATCHUP_MAX_AGE` (86400s) bound it, and a sweep truncated by
    either says so and names the knob.

  Two things this deliberately does **not** cover, stated here rather than left
  to be discovered: messages from anyone other than the configured
  `DISCORD_USER_ID` are still dropped before the receipt, and **conversation
  threads are not swept** — a thread reply typed while the gateway is down is
  still lost. The startup line says the second one every time.

  Both halves are watched to fail. `tests/test_inbound_record.py` carries two
  pre-fix controls — receipts off, which reproduces the byte-identical silence
  between a handled message and a dropped one, and catch-up off, which
  reproduces the loss of the measured 08-19 messages — and reverting `bridget`
  to its pre-fix state fails 29 of its 39 assertions (the 10 survivors are the
  pure-core ones, which do not depend on the wiring). C9 is the remedy examined
  for its own defect: `on_ready` is dispatched as a task and fires on every
  reconnect, so two sweeps can overlap over one resume point; removing the lock
  makes that test replay the recovered message twice.

- **The open-thread population in the log channel is now bounded (mg-27e0).**
  *Corrected by mg-2ab2 — this entry originally read "so bridget cannot fill a
  channel past the point its client will render", and claimed the paragraph
  below. Both are refuted; see the mg-2ab2 entry above. The bound is good
  hygiene and is unchanged, but it did not fix the incident it was filed for.*
  bridget opened one Discord thread per conversation and closed none. On
  2026-08-19 the guild held **966 active threads, all 966 with the same parent**
  — the conversations root — every one carrying `auto_archive_duration=1440`.
  Threads auto-archive on 24h of *inactivity*, and this fleet touches enough
  conversations often enough that a large population never goes quiet for a full
  day, so creation outran archival indefinitely. bridget's own startup line said
  so three times in one morning — `1120`, `1139`, `1147 conversation(s)
  restored` — and nobody read a rising total as an alarm.

  ~~The consequence was user-visible and looked like something else: notifications
  fired because mail genuinely arrived, and opening one failed because the parent
  channel would not load. Daniel's "the server is still messed up and I get
  notifications but can't view them", the bot's grey status icon, and "it says no
  text channels" were all this — the client failing to populate a channel it
  cannot render, not channels being absent or the bot being down.~~ **Struck by
  mg-2ab2.** The thread population did not cause any of those symptoms.

  What changed:

  - `BRIDGET_MAX_LIVE_THREADS` (default **50**) caps how many threads bridget
    holds open at once. Past it, the **least recently used** open thread is
    archived to make room. Archiving is Discord's own retirement, not a delete:
    the thread and everything in it stay, and the conversation's next mail
    reopens it in place.
  - The cap is enforced at **admission**, before the thread that would breach it
    exists — not on a timer. A periodic sweep loses the race with exactly the
    burst that fills the channel. There are two admission points and both are
    covered: a fresh create, and a **wake out of the archive**. A long-running
    bridge wakes far more threads than it opens, so a bound on creation alone
    would have left the busier path unbounded.
  - Which threads are open is **persisted** (conversation store schema v3), so
    restore cannot re-inflate the population past a cap the last process
    enforced. Restore admits nothing; it only remembers.
  - `BRIDGET_THREAD_ARCHIVE_MINUTES` (default **60**) sets Discord's idle timer
    on new threads, down from the 1440 every one of the 966 carried. Daniel's
    read on seeing the flood was "threads should expire after 2 days of
    inactivity"; the instinct was right and the number inverted — a longer timer
    keeps each thread open longer and *grows* the population. It is a mitigation
    at any value: creation outruns archival while there is a thread per
    conversation, which is what the cap is for.
  - `BRIDGET_THREAD_EVICTION_BATCH` (default **8**) bounds how many threads one
    admission may archive, so lowering the cap drains the set instead of
    mass-archiving hundreds of the human's threads in a burst.
  - The startup line and `settings` now state the open count **against the cap**
    (`threads 12/50 open (24% of cap)`), warn near it, and say so distinctly when
    the bound is switched off. A total with nothing to measure it against is a
    statistic, which is why the old one was read three times and acted on none.

  **Not** included, deliberately: archiving the 966 threads already on the
  server. That is a one-time, reversible cleanup, it is a visible change to
  Daniel's server, and it is his call. This ticket fixed the generator. It was
  asked for three times and never authorised — and mg-2ab2 established it was
  never needed: the channel became readable with the backlog fully intact.

- **A delivery outage now escalates off this transport and restarts the process,
  instead of retrying forever into a log nobody reads (mg-3f08).** On 2026-08-19
  every send failed for eight minutes with the same line every ~35s:

  ```
  deliver failed for <msg-id>, will retry: Cannot connect to host
  discord.com:443 ssl:default [nodename nor servname provided, or not known]
  ```

  The host resolved `discord.com` 5/5 from a shell throughout, so this was
  resolver state *inside* the process. mg-879c then dated every failure line
  across 2026-08-04..19 and found the same aiohttp DNS failure **four times** —
  51 mail stuck over 08-04..10, 10 over 08-14, 164 over a 71.6-hour outage on
  08-16..19, and this one. Every occurrence ended in a process restart; none
  ended any other way.

  The resolver wedge is not the defect this fixes. **Nothing noticed.** Eight
  minutes of 100% delivery failure produced no alert, no mail to the mayor, no
  event, and no change in any health surface; `supervise` recorded the eventual
  exit as `rc=143 after 639957s (healthy run)`. The message stuck in the retry
  loop was pogod's own `AGENTS ARE FAILING EVERY TURN` escalation, whose only
  recipient is the human — so the fleet-health alarm and the only transport that
  alarm has failed together, and he found out by noticing that nothing had
  reacted. Inbound failed silently in the same window: a work instruction he
  sent never reached any mailbox and produced no bounce.

  Past `BRIDGET_WEDGE_ESCALATE_AFTER` (default 120s) of unbroken failure the
  outage is now reported to **two surfaces that are not Discord** — a
  `pogo events emit --type=bridget_delivery_wedged` record and a mail to the
  mayor's maildir — carrying the last error verbatim, the number of mail
  waiting, and an in-process resolver probe. Past
  `BRIDGET_WEDGE_SELFHEAL_AFTER` (300s) bridget exits `75`, which
  `bridget-supervise` names rather than logging as a crash, and respawns in 5s.
  Nothing is lost: a mail is committed to `bridget.seen` only once it has landed.

  The remedy is an artifact of the same kind as the defect, so:

  - **If both out-of-band surfaces refuse, that failure is itself reported** —
    `delivery-wedge-unreported:` to stdout *and* stderr, naming what each said.
    An escalation path that can fail silently is the defect one level up.
  - **The restart budget is a file** (`~/.pogo/bridget.selfheal.json`, 3 per
    hour). An in-memory cap on restarts is reset by the restart, which is a flap
    wearing a rate limiter's clothes. A restart that cannot be *recorded* is
    refused rather than taken — a budget that fails open is not a budget.
  - **A refused restart alarms exactly like a granted one**, so the first
    alarm's "will restart after 300s" cannot become a promise quietly broken.
  - **No self-heal is silent**, even with escalation switched off: a process
    that vanishes and returns with fresh counters leaves the same
    nothing-happened trace as the wedge.
  - **`send_startup_dm` no longer catches only `discord.HTTPException`.**
    aiohttp's `ClientConnectorDNSError` is an `OSError`, so a greeting sent into
    a wedged resolver raised out of `watch_mailbox` and killed the delivery
    watcher outright. The self-heal multiplies startups during exactly that
    outage, so without this the fix for the wedge would reliably produce a live
    bridget with no delivery loop.

  Off with `BRIDGET_WEDGE_ESCALATE_AFTER=0` and `BRIDGET_WEDGE_SELFHEAL_AFTER=0`,
  which restores the behaviour above; the setting is stated at every startup as
  `delivery wedge watch:` so an absence of `delivery-wedge:` lines is readable.

- **A delivery outage now writes itself down, instead of leaving a hole in
  `bridget.log` (mg-879c).** The `relay:` beat is gated on a delivery-healthy
  cycle — correctly, since a positive printed while sends are failing is the
  loop-liveness lie mg-e5b8 was about. But that gate left an outage saying
  *nothing at all*, and the shipped reasoning ("the stop IS the signal") was
  then measured against a real reader and failed:

  ```
  bridget.log  2026-08-16T07:26:41Z   <last line>
  bridget.log  2026-08-19T06:54:30Z   logged in as pogo-bridge#9730
  ```

  71.6 hours, 164 mail stuck, ~8,600 failed sends — and the agent who found the
  gap filed it as *"a 3-DAY hole nobody has explained"*, because a stop looks
  identical to a quiet fleet, a slept host, a rotated file or a killed process.
  The evidence was in `bridget.err.log` at a flat 120 lines/hour the whole time;
  nothing in the file people actually grep pointed at it. An unhealthy cycle now
  emits `relay-stall:` on the same cadence as the idle beat — immediately at the
  onset, then hourly — so the outage is dated at both ends from `bridget.log`
  alone. Deliberately a **different grep token**: `grep -c 'relay:'` still counts
  deliveries and only deliveries.

- **An agent whose channel never resolved says so, instead of parking its mail
  in silence (mg-879c).** `watch_agent_mailbox` is right not to poll a mailbox it
  has nowhere to put — polling would mark the mail seen and lose it — but it did
  that silently, and the branch is not only the transient "auto-create pending"
  it was written for. Without the guild's *Manage Channels* permission it is the
  **permanent** state: on the author's host it held for 35 days and 6,899 mail
  across six agent boxes reached no surface at all, while startup printed
  `per-channel routing: on — 6 channel(s)` and `bridget.channels.toml` promised a
  DM fallback that this path does not have. It now prints, hourly, per agent:

  ```
  agent-mail: no channel wired for mayor — its mail is NOT being relayed to any
  surface (no DM fallback on this path); 4121 mail waiting. Grant the bot Manage
  Channels, or set a `snowflake` for it in bridget.channels.toml.
  ```

  `bridget.channels.toml.example` is corrected too: the DM fallback covers
  task-transitions and idea-claims, not `mail` for a *configured but unresolved*
  entry. "Not configured" and "configured and never resolved" are different
  states with different outcomes, and only the first DMs you.

- **The test harness stops leaking temp directories into the shared `$TMPDIR`
  (mg-1f20).** Measured on this tree: one `./test.sh` left **444** directories
  behind in a pinned `$TMPDIR`, 209 of them `bridget-thread-test-*`. They are not
  a curiosity — the host reached 100% capacity with 204Mi free, and every merge
  gate on the box failed with `Errno 28`, which presents as a *random branch
  defect* because the gate that dies is whichever one happens to run when the
  disk crosses. pogo fixed its own side first (mg-de3c) and measured that the
  remainder was not pogo's; bridget's harness was among the named producers.

  The obvious repair — pair every `tempfile.mkdtemp()` with a teardown — does not
  hold, for three reasons that are the whole design:

  1. Cleanup hanging off the end of a run is skipped by a crash, a harness
     timeout or a kill, so it works on the success path and leaks exactly when
     tests fail — which is when they are run most.
  2. Helpers exit past their own cleanup on the failure arm, leaking every time
     they report the failure they exist to report.
  3. `shutil.rmtree(..., ignore_errors=True)`, which four teardowns said, stops
     at the first unremovable entry and reports success. A read-only *directory*
     (Go writes its module cache 0444 inside 0555, and a fake `$HOME` collects
     one the moment a test shells out to `go build`) is not removable that way at
     all — unlink is authorised by the parent's mode — so the largest thing in a
     nest was never reclaimed and nothing said so.

  So recovery cannot depend on the leaking process running any code. New
  `tests/testtmp.py` nests every harness directory under **one swept root**
  (`$TMPDIR/bridget-test-tmp`) and reaps it on the way IN, by **pid ownership**:
  a live owner's fixtures survive at any age, a dead owner's are reclaimed, and
  an unowned name ages out. Ownership rather than age because this box runs
  several agents at once, and a sweep that deleted a running suite's fixtures
  would be the same failure arriving by a new route. `testtmp.rmtree` removes
  read-only nests and **raises** rather than reporting a removal that did not
  happen.

  `tests/tmpdir-leak_test.sh` is the detector, and it is the acceptance criterion
  verbatim: count `$TMPDIR`, run a suite, count again, fail on growth — with a
  positive control that plants the pre-fix call and shows the count moving, plus
  ratchets that fail the build if any test reaches for `tempfile` directly or
  swallows a removal error again. A cold `$TMPDIR` now gains exactly one entry;
  a warm one gains nothing. This has no other detector: nothing on this host
  reported the disk at all until a build died.

- **The approval scan follows the mail root, not the recipient (mg-18bf).**
  `scan_pending_approvals` and the DM watcher were one variable, `POGO_MAIL_DIR`.
  Step 4 of the representative cutover re-points that at the representative's
  **output** box, and it has to: the watcher must move or bridget DMs Daniel
  every raw `human` queue mail and bypasses the relay entirely. The scan was
  dragged along — onto a box whose subjects the representative has **rewritten**,
  which is its job. `crew/representative.md` forbids holding or dropping an
  approval request but requires the rewrite, and forbids internal identifiers in
  a subject, so nothing in that box can match `^Subject: approval needed `.

  The `status` and `mine` views would then have reported

  > **Awaiting your approval:** *(nothing)*

  on a plate with approvals on it, indistinguishable from a genuinely empty one,
  at the moment Daniel started relying on the relay. Caught before the re-point
  landed — `POGO_MAIL_DIR` is absent from `bridget.env`, `bridget-supervise`, the
  plist and the running process's environment as of 2026-08-13 — so this is a
  precondition rather than a post-mortem.

  The scan now reads `<mail root>/<BRIDGET_APPROVAL_MAILBOX>/new`, default
  `human`. Moving the whole mail root carries it along; re-pointing the recipient
  does not. Leaving it on `human` reintroduces no noise — it is a pull view that
  fires no notification and moves no file out of `new/`, so the fail-open deadman
  watching that queue is untouched.

  And because a remedy is an artifact of the same kind as the defect, its zero
  now says **which** zero it is: no such directory, an empty directory, or *N*
  unread of which none matched — that last naming both knobs, since the scan can
  still be pointed at a box whose subjects it will never match. `settings` and
  the startup log print the box it resolved to and whether that differs from the
  delivery box.

  Not fixed here, and recorded in the code: `BRIDGET_DM_POLICY=curated` promotes
  an approval to a DM using the same regex on the **delivery** path, so behind a
  rewriting representative it will not fire either.

### Added

- **`hooks/pre-push`: the public-mirror word scan now runs at push, not only at
  merge (mg-b8074).** bridget had no tracked hooks, so a branch carrying a word
  from the box-local public-mirror word list reached public GitHub before the
  refinery's merge-time scan could see it, and GitHub keeps serving a pushed sha
  after the branch is deleted. The hook is a port of pogo's (mg-13ba5): it runs
  the box-local scanner over the commits being pushed and refuses on a hit, and
  is a silent no-op where the scanner is absent. Enabled with
  `git config core.hooksPath hooks`. Tests: `tests/test_prepush_hook.py`.

- **`bridget-prune`: a daily prune of the log channel (mg-eb78f).** Daniel,
  after the one-off cleanup of 1842 messages (mg-34438): "this is worth doing
  automatically". A standalone script plus its own LaunchAgent
  (`com.pogo.bridget-prune`, daily 04:41, `install.sh --prune-launchd`) rather
  than a bridget subcommand. It deletes messages older than 7 days from
  `BRIDGET_LOG_CHANNEL_ID` only, after checking that channel is in
  `DISCORD_SERVER_ID`. It logs deleted/kept counts to `~/.pogo/bridget-prune.log`,
  honours 429 `retry_after`, and has `--dry-run` plus a `--self-test` positive
  control (post a marker, prune it, verify 404). Thread pruning turns on by
  itself once the bot holds Manage Threads, and is skipped, not failed, until
  then.

- **A rate limit on thread CREATION, and coalescing for a drained backlog
  (mg-7dda).** mg-27e0 bounded how many threads bridget holds **open**. Nothing
  bounded how fast it opens them, and mg-2ab2 established that the rate — not
  the standing population — is what the 2026-08-19 incident exercised: the open
  count rose monotonically (966 → 968 → 967 → **971**, nothing archived) across
  the window in which the channel went from unreadable to readable, while
  `thread_metadata.create_timestamp` shows **122 threads created in the 06:00Z
  hour, peak 27 in the 06:56Z minute**, against 36 for the whole rest of that
  day, as a 71h28m DNS outage's backlog flushed. mg-879c measured the same flush
  on the DM side: 171 messages into one DM in under five minutes.

  **A cap on a standing count does not bound a burst. They are different
  quantities and only one of them had a control.**

  Three parts, all of them new keys with conservative defaults, and nothing
  changes at all below the threshold — the rest of that measured day ran
  ~0.03 creations/min against a default threshold of 12/60s:

  - **Coalescing.** Past `BRIDGET_THREAD_BURST_ABOVE` creations per window, a
    new conversation from a correspondent who already has a thread open in this
    episode is filed onto **that** thread, with a line on the card saying so.
    This is the deduplication Daniel actually named — *"another instance of
    needing better deduplication in the bridge"*. The duplication limit that
    already exists (mg-5521) folds repeats of one **condition**, and it was
    running and suppressing that morning; a drained backlog is many *different*
    subjects from the same correspondent, so the axis here is the correspondent.
  - **A ceiling.** Coalescing is a reduction, not a bound — N first-time
    correspondents in one window are N threads. Past
    `BRIDGET_THREAD_BURST_CEILING`, a new conversation gets **no thread** until
    the rate falls back; its mail is delivered by DM carrying the reason, and
    the conversation opens its thread on its next message. Nothing is dropped
    and nothing is delayed on any branch. The DM deliberately does **not** reuse
    the "log channel unreachable" wording of the other fallback: two controls
    with one message is an instrument that cannot tell them apart.
  - **The burst is said out loud.** A `thread-burst:` line at onset, one per
    window while it lasts, and one at the close with the episode's totals — its
    own grep token, sharing no prefix with `relay:` or `dedup:`. And the relay
    beat stops averaging a flush into invisibility: `relay: 171 delivered in the
    last 262762s` is true and reads as a trickle over three days, so a beat now
    also carries `span` (how long the deliveries actually took) and `peak` (the
    busiest clock minute), appended as a `— BURST: …` clause so `grep -c
    'relay:'` still counts deliveries and nothing else. A steady stream is not a
    burst however fast it runs: the test is whether reporting it over the window
    misleads, not how much of it there is.

  **This is hygiene, not a diagnosis, and the distinction is the point.**
  mg-27e0 shipped a causal claim — that the standing population made the channel
  unrenderable — which was false and had to be retracted from eight places.
  mg-2ab2 established that the burst happened and that the population did not
  move; it did **not** establish that the burst broke the client, and a ~2h45m
  gap between the burst decaying (~07:00Z) and Daniel reporting the channel
  readable (09:45Z) is unclosed, because server-side data cannot see a client
  reload. An unbounded creation rate is a liability whatever broke it. So no
  causal claim is made here, and
  `tests/test_thread_burst.py::TestItMakesNoCausalClaim` is a tripwire against
  the prose drifting back into one.

  The limiter's state is deliberately **not** persisted, which is the opposite
  of the standing bound's choice and for a stated reason: a population is what
  it was a second before the process died, so forgetting it re-inflates it,
  while a rate over a 60-second window rebuilds itself out of the next 60
  seconds of traffic. And `admit()` records as it decides rather than splitting
  decide/commit the way the duplication limit does — a split would open a
  check-then-act window across the thread-create `await`, and every concurrent
  delivery inside it would read "under the ceiling" and create, which is the
  unbounded burst this bounds arriving by the back door.

  New keys: `BRIDGET_THREAD_BURST_ABOVE` (12), `BRIDGET_THREAD_BURST_CEILING`
  (30), `BRIDGET_THREAD_BURST_WINDOW` (60), `BRIDGET_THREAD_BURST_ANCHOR_TTL`
  (900). Setting the first two to `0` restores the old behaviour, and bridget
  says so at startup.

- **A positive record for the delivery path, so silence is distinguishable from
  death (mg-7c1b).** `~/.pogo/bridget.log` recorded delivery **only when it went
  wrong**. A log that records only exceptions cannot be used to confirm the
  normal path ran: its silence is consistent with perfect health *and* with
  total death, and the reader cannot tell which without leaving the file.

  This was load-bearing twice in one night, in two different hands. One agent
  read `grep -c blackout ~/.pogo/bridget.log` → `0` as **"Discord carried
  NONE"** — false; bridget had relayed all 33 alarms within seconds, and the
  proof was in `bridget.conversations.json`, a file nobody thinks to open. The
  other reported *"the dedup has held zero repeats"* for roughly five cycles off
  the same shape of zero — true, and unjustified: since the previous restart the
  file held nothing but startup lines, so nothing in it established that the
  delivery path was running at all.

  bridget's mail watcher now beats a line into the log it is read from:

  ```
  [2026-08-11T21:41:12Z] relay: 3 delivered in the last 729s (7 total since 2026-08-11T20:29:03Z)
  [2026-08-11T22:41:12Z] relay: 0 delivered in the last 3600s (7 total since 2026-08-11T20:29:03Z)
  ```

  The `0 delivered` line is the one that matters, and it is why this is a
  heartbeat rather than one line per relayed mail. A per-mail line separates
  "delivered something" from "delivered nothing" — but an idle-and-healthy
  bridget still writes nothing, so silence stays ambiguous, which *is* the
  defect. Only a beat that fires with nothing to report makes silence mean
  death. The count rides along, so the per-mail line's information is not lost.

  It is gated, not merely periodic. A line appears **only** for a cycle that
  reached Discord with no send failure — the same gate as
  `bridget.delivery.heartbeat`. bridget already owns a heartbeat that ticked all
  the way through a 70-hour delivery wedge because it proved the loop was
  turning rather than that mail was moving (mg-e5b8); a positive record with
  that defect would be worse than no record, because it reads as health.

  Volume is bounded in both directions, because Daniel merged a duplication
  limit into this same release for exactly this reason: at most one line per
  hour when idle (`BRIDGET_RELAY_HEARTBEAT`, default `3600` — 24 lines a day),
  at most one per minute when mail is flowing, with the interval's deliveries
  folded into the count. The measured 33-alarm burst is **one** line reading
  `relay: 33 delivered`, not 33. (A log file is not a Discord DM and does not
  reach him; this is volume in the file people grep.) `0` switches the record
  off and restores the old, meaningless zero.

  Proven by watching it fail, not only by watching it work
  (`tests/test_relay_record.py`, 15 cases against the real `watch_mailbox`):
  the line appears on a real relay and on a healthy idle; it is **absent** when
  the loop is stopped (with a control showing the beat was due the whole time
  and lands the instant the loop restarts), absent when the loop turns while
  every send fails, and — the pre-fix control — with the record switched off a
  healthy run and a dead run write byte-identical delivery evidence, which is
  the defect reproduced. Assertions grep a real file with real `grep -c`,
  because `grep -c` on a real file is what both agents got wrong.

  Takes effect on the **next start** of the bridget process, like the log
  stamps: a bridget already up writes no `relay:` lines until it restarts.
- **A duplication limit for repeated alerts (mg-5521).** Daniel: *"stall-watch
  etc send me emails which becomes crazy annoying on discord … bc they duplicate
  a lot, if there was some sort of duplication limit that would be fine."* A
  measured snapshot of `~/.macguffin/mail/human/new/` held 1404 unread, in which
  one alert appeared 31 times and the eight loudest subjects accounted for 109
  messages. bridget now folds each alert to the **condition** it describes —
  `(sender, subject with digit runs replaced by N)` — and holds repeats.

  The folding is the part that does the work. The three loudest ack-watch rows
  in that snapshot were one condition whose fire count drifted (`90` / `91` /
  `92` fires), so a limit keyed on the literal subject would have caught almost
  none of the volume. mg-ids are deliberately **not** folded: `approval needed
  mg-4fc0` and `approval needed mg-9a13` are two decisions waiting on the human,
  and collapsing them would suppress the second — the mail this limit has least
  right to hold back.

  A **first occurrence is never delayed and never dropped**. Only repeats are
  held, and the gap between notices doubles (15 min → 30 → 60 → 120, capped at
  4 h), so a condition that is still firing keeps saying so at a decaying rate
  rather than going dark; a condition unseen for 24 h counts as new again.
  Nothing suppressed is untraceable: every held firing writes a `dedup:` line to
  the log, the next notice leads with `🔁 still happening — notice #N, M repeats
  suppressed since T`, the new `dupes` command shows the standing tally, and
  `status` carries the count. The maildir is untouched — bridget is still
  observe-only, so every copy remains in `new/` and `mg mail list human` still
  shows all of them.

  Replaying the measured counts through the delivery path turns **114 alerts
  into 10 DMs and 7 threads** — one thread per condition rather than one per
  firing, since a repeat notice is folded into the thread its first occurrence
  opened.

  The limit sits in the delivery path rather than in any sender's mailer because
  the senders are not one process: `hey-feed`, `doctor`, the watchdog scripts and
  `gh-intake-watch` write to the maildir directly, and a fix inside pogod would
  have covered only part of the traffic. `human/new/` is the one chokepoint they
  all cross.

  Two exclusions are deliberate. A **reply** is never rate-limited — it
  normalises to the same key as the mail it answers (`Re: ` is stripped), so
  limiting it would silence a live conversation rather than a repeating watcher;
  only mail that roots its own conversation and names no ancestor is eligible. A
  **failed send** is never counted as a notice — the limiter decides and records
  in two steps and writes nothing until the mail reaches a surface, because a
  limiter that counted a failed DM as the first occurrence would suppress its
  retry, converting a transient Discord outage into a dropped alert by way of
  the mechanism meant to stop alerts being lost.

  New keys, all optional: `BRIDGET_DEDUP_WINDOW` (default `900`; `0` switches the
  limit off entirely), `BRIDGET_DEDUP_MAX_WINDOW` (`14400`), `BRIDGET_DEDUP_TTL`
  (`86400`). State lives in `~/.pogo/bridget.dedup.json`; losing it costs one
  extra notification per live condition, never a silence.
- **Per-channel routing is now visible in `settings` and at startup.** The
  `settings` command and the startup log both report whether per-agent routing
  is on (`N channel(s); agent(s): …`) or off. When it is off because no
  `~/.pogo/bridget.channels.toml` exists, the line says so and names the file to
  create. Previously the DM-only fallback was silent, so a missing config file
  looked identical to a routing bug — "everything still lands in the log
  channel" was undiagnosable without reading the source (mg-8bff). Behavior is
  unchanged; this only surfaces the existing state.
- **`mine` — a read-only "what's on my plate" view.** DM `mine` (aliases
  `outstanding` / `plate`) to see the work items assigned to you, split into
  **outstanding** (anything not yet `done`, ordered pending → claimed →
  available) and a trailing count of the **recently resolved**, plus any
  approval requests awaiting your decision. Source of truth is `mg list
  --assignee=human`; the command mutates nothing — it marks no mail read,
  archives no thread. This is the first, always-safe slice of mg-3358 (surface
  resolved-vs-outstanding + assigned-to-me). The two mutating follow-ons —
  reflecting `done` onto a thread, and auto-archiving resolved/old threads — are
  designed in `docs/outstanding-ux.md` and gated on sign-off, not shipped,
  because the bridge is Daniel's live fleet-tracking surface and a wrong
  auto-archive would hide outstanding work.
- **Auto-create per-agent channels.** A `[channels.<name>]` entry may now omit
  `snowflake`: on startup bridget adopts an existing text channel of the target
  name or creates one (needs *Manage Channels*), wires it to the agent, and
  persists the resulting ID to `~/.pogo/bridget.channel-ids.json` so restarts
  resolve the same channel and never duplicate it. The registry ID wins over a
  later hand-typed snowflake for the same name, and an unresolvable snowflake
  now falls through to resolve-by-name (adopt-or-create) instead of retrying a
  dead ID forever. A new `channel` key overrides the created channel's name.
  Already-valid snowflakes are untouched — static routing is unchanged. Removes
  the manual snowflake hand-wiring that was the setup friction (mg-2fea, Slice
  A). Per-topic channels (Slice B) remain out of scope.
- **Conversation threads.** `BRIDGET_LOG_CHANNEL_ID` roots one Discord thread
  per mail conversation in a guild text channel. Conversations are keyed on the
  message that rooted them and matched by a message-id index over every message
  bridget has seen — including the replies it sends — so a whole reply chain
  resolves to one thread however many round-trips it runs. The map persists in
  `~/.pogo/bridget.conversations.json` and survives restarts, so threads are
  never orphaned. Unset = threading off.
- **The calm inbox.** `BRIDGET_DM_POLICY` = `all` (default) / `curated` /
  `none`. `curated` DMs only mail that wants a decision; everything else lands
  in the log channel. Refused without a log channel, so suppressed mail always
  has somewhere to go.
- **Reply in thread.** Type into a conversation thread and bridget mails it back
  to the agent on the other end, threaded onto the conversation.
- **Explicit acks.** Every inbound reply resolves to delivered ✅ / ambiguous ⚠️
  / undeliverable ❌. Silence is never an outcome.
- **Live mute/settings.** `settings`, `dm <policy>`, `mute all` / `unmute all`,
  and bare `mute` / `unmute` inside a thread. Persisted to
  `~/.pogo/bridget.settings.json` and hot-reloaded. Muting silences the DM but
  never the thread, so muting cannot lose mail.
- **`bridget_core`** — the transport-agnostic core (maildir watching, mg shim,
  conversation map, settings, acks, state-file writes), importing no chat
  library and rendering nothing. It returns outcomes and facts; the adapter
  turns them into emoji and `**bold**`. A Slack or Matrix port is a new adapter,
  not a rewrite. `tests/test_core.py` does not stub `discord`, and
  `TestCoreCarriesNoPresentation` fails the build if presentation drifts back
  in, so the split is enforced by the suite rather than merely intended.
- **`BRIDGET_CORRELATION_IDS`** (`auto` / `on` / `off`) — whether to thread
  replies with `mg mail send --in-reply-to` (macguffin gh#66). `auto` probes
  `mg mail send --help` once. Replies always deliver; without the flag they
  simply arrive as new top-level mail. A send rejected with `unknown flag`
  downgrades the capability and retries once, so an `mg` swapped underneath a
  running bridget never surfaces as a spurious undeliverable.
- **`install.sh --setup`** — masked prompts for the Discord credentials. Token
  entry has terminal echo off and **no part of the token is echoed back** (a
  partial token is still a leaked token); the installer validates its *shape*
  instead, so a paste error is still caught. The value never reaches `argv` or
  shell history.
- **`tests/test_secrets.py`** — fails the build if a Discord-token-shaped string
  or any real secret value is committed, if a config key is undocumented, or if
  `TOKEN` is referenced anywhere but `client.run`.
- **A launchd agent, and a supervisor that does the work `KeepAlive` claims to.**
  `install.sh --launchd` renders `com.pogo.bridget.plist.example`, bootstraps it,
  and kickstarts it. The job runs the new `bridget-supervise` wrapper, which
  restarts bridget when bridget exits.

  The kickstart and the wrapper both exist for the same measured reason: launchd
  defers *nondemand* spawns — `RunAtLoad`, `KeepAlive` restarts, `StartInterval`
  fires — reporting `pended nondemand spawn = inefficient` (or `speculative`). A
  `SIGTERM`ed job was observed still `not running` 115 seconds later; two sibling
  agents sat that way for ~4.8 hours until kickstarted by hand; and `bootstrap`
  alone leaves a fresh job at `runs = 0` indefinitely. Only `launchctl kickstart`,
  a demand spawn, is never pended. So the wrapper keeps launchd out of the restart
  path entirely. `StartInterval` and `ProcessType` are deliberately absent from
  the plist: both were tested, neither defeats the pending. See "Running as a
  service" in the README, which also documents the one residual case a plist
  cannot fix.
- **`tests/test_launchd.py`** — covers the wrapper's restart loop, backoff, and
  SIGTERM forwarding, plus the plist template: that it parses under a *strict*
  XML parser (`plutil -lint` accepts a `--` inside a comment; `plistlib` does
  not), carries no secrets, and still omits `StartInterval` / `ProcessType`.
- **`tests/test_task_transitions.py`** — covers the task-transition diff,
  including the duplicate-id regression below.

### Changed

- **The log is dated.** Every line bridget writes now carries the pogo fleet's
  `[2026-08-09T09:58:06Z] ` ISO-8601 UTC prefix, and `bridget-supervise`'s lines
  moved from `[supervise <stamp>]` to `[<stamp>] supervise:` so one anchored
  pattern (`^\[<date>`) dates the whole of `~/.pogo/bridget.log` — and matches
  how pogod.log, deadman.log, notify.log and pogo-deploy.log are already read.

  bridget carried **no** dates at all, which is not a missing nicety: it is an
  instrument that cannot return a negative. `grep -cE '2026-08-0[789]'
  ~/.pogo/bridget.log` answered `0` on a live file whose mtime was that same
  afternoon, with per-channel watchers actively spawning. The zero meant *this
  format has no dates* and read as *nothing happened in those three days*, with
  nothing in the output to tell the two apart — so an investigation into whether
  a dormant code path had cost any missed Discord replies could establish the
  exposure and had to report the cost as unknown (mg-35b1).

  The stamp is applied by wrapping the process's `sys.stdout`/`sys.stderr`
  (`bridget_core/logstamp.py`), not by converting the ~60 `print()` call sites:
  converting call sites dates the lines someone remembered and silently leaves
  every future `print()` and every uncaught traceback undated, which is the same
  defect with a smaller radius. Multi-line messages are stamped on every line —
  an undateable continuation line is that defect again in miniature — and the
  stamp is taken when a line is *written*, not when the block-buffered stream
  flushes, so it is the event's time. Blank lines stay blank.

  Two operational notes. It takes effect **on the next start of the bridget
  process**, not on deploy. And existing log content is **not** retro-stamped —
  the dates were never recorded and inventing them would be worse than their
  absence; the first `[`-prefixed line is an unambiguous boundary between the
  two eras. README's *Reading the log* covers rotating instead, and why a `mv`
  on a live log silently does nothing (launchd holds the descriptor).

### Security

- **Nothing bridget posts can ping anyone.** `discord.Client` was constructed
  without `allowed_mentions`, so a mail subject containing `@everyone` or `@here`
  pinged the server if the bot had Mention Everyone. Everything bridget renders
  is text somebody else wrote — mail subjects and bodies composed by agents, and
  `mg`'s own output — so mentions are now suppressed at the client, where it
  holds for every send rather than at each call site that has to remember.
- **State files are owner-only.** `~/.pogo/bridget.{conversations,settings,
  task-states,idea-claims}.json`, `bridget.seen`, and `quiet.json` were written
  at `0644` under the default umask. None hold the bot token, but they do hold
  mail subjects, agent names, and which conversations you muted. All six now go
  through one atomic writer that creates the temp file `0600` *before* it holds
  anything. `install.sh` tightens `~/.pogo` itself to `0700`.
- **`.gitignore` covers `*.env`.** The real env file lives at
  `~/.pogo/bridget.env`, out of tree — but `cp bridget.env.example bridget.env`
  in the checkout is the obvious thing to try, and the next `git add -A` would
  commit a bot token. (`bridget.env.example` is unaffected.)

### Fixed

- **A merge to main is no longer inert: the supervisor knows which revision it
  is running (mg-6ca7).** `bridget-supervise` execs the bridget file in the
  working checkout, on whatever branch that checkout is on. On 2026-08-11 it was
  on `representative-relay-mg-65d2`, two commits behind `origin/main`, so the
  duplication limit above was merged, mailed as MERGED, and **not running** —
  with a healthy process and a green `launchctl` the whole time. A human moved
  the branch by hand.

  Two properties make that worth code. It was **silent**: no log line anywhere
  named a revision, so a stale run and a current one read identically. And it
  **survived a restart**: restarting is the standard remedy for "the fix isn't
  live", and here it faithfully re-ran the old code and confirmed the wrong
  state.

  Every spawn now names the revision it started — `starting bridget (spawn #1)
  at 3a821ca on main (current with origin/main)` — and a checkout behind the
  deploy ref reports on stdout, on stderr, and by mailing `human`. The check is
  against `BRIDGET_DEPLOY_REF` (`origin/main`), **not** against the checkout's
  tracking branch: the branch this was found on had no upstream at all and every
  branch that had one was level with it, so a tracking-branch check would have
  printed nothing on the day it happened. Nothing fetches — a restart path is no
  place for a network call that can hang.

  Where the repair is provably lossless it is now made automatically
  (`git checkout main && git merge --ff-only origin/main`), and **only** when
  HEAD is a strict ancestor of the deploy ref (so the branch carries nothing main
  lacks, the branch ref is left pointing exactly where it was, and nothing is
  discarded), the tree has no modified or staged tracked file, and the checkout
  is not a polecat worktree someone opted into supervising. Otherwise nothing is
  touched — **loudly**, naming both commands that would fix it by hand. The
  defect here was silence, so a silent refusal would be the same defect with
  better manners. `BRIDGET_ACTIVATION=warn` keeps every report and touches
  nothing; `off` restores the previous behaviour.

  The one thing this cannot repair in place is itself: bridget is re-exec'd every
  spawn, but the supervisor is already running and bash reads its own source
  lazily. So a fast-forward that changes `bridget-supervise` says exactly that
  and names the `launchctl kickstart -k` that activates it, rather than
  re-execing an unverified copy into launchd's pended-nondemand-spawn machinery.

  Supervisor log lines are now stamped **per line** rather than per call, so the
  multi-line bodies this adds keep mg-35b1's anchored date on the continuation
  lines — which is where the remedy is written.

- **One mail no longer becomes N Discord threads after N gateway reconnects.**
  `on_ready` is fired by discord.py on every gateway RECONNECT, not just at
  process start, and it spawned a fresh set of maildir watchers each time with
  nothing retiring the previous set. Each set carries its own in-memory seen-set,
  so each independently treated a new mail as unseen and delivered it: after N
  reconnects, one mail produced N+1 root cards and N+1 threads. In the reported
  incident seven sets had accumulated inside a single process — the observed
  duplicate count in the log channel climbed x2 → x3 → x4 → x5 → x7 across the
  day and topped out at exactly the number of watcher sets (mg-dc94, reported by
  Daniel as "a bunch of dup discord threads for each mail").

  The existing `was_posted` idempotency guard did not catch this. `resolve_thread`
  runs *before* the guard and is itself a check-then-act across an `await`, so
  every concurrent watcher saw `thread_id is None`, every one created a thread,
  and `bind_thread` cleared `posted_ids` as it re-rooted — resetting the guard
  by the very race it would have caught.

  Watcher startup is now idempotent: each `on_ready` cancels **and awaits** the
  previous set before spawning a replacement, so the live count stays constant
  across reconnects. Awaiting is the load-bearing half — `cancel()` only
  schedules a `CancelledError`, and a watcher that is still unwinding is still
  polling. A watcher interrupted mid-send loses nothing, because a mail is
  committed to the seen-set only *after* delivery, so the replacement redelivers
  it.

  **Two new log lines make this auditable**, which the previous behavior was
  not: `tore down watcher set: N task(s) cancelled, M already dead (reason)` on
  every retirement, and `watcher set live: N task(s)` after every spawn. The leak
  ran unnoticed for weeks precisely because the log showed `spawned …` over and
  over with no counterpart — a grep for teardown activity returned zero lines
  across the entire history. If `watcher set live:` ever climbs across
  reconnects, this bug is back.

  The same reconnect path also re-sent the `🔔 bridget online` DM on every
  reconnect; that greeting is now once per process, not once per connection.

  Not fixed here, and independent: bridget reconnects often because the host's
  DNS keeps failing (18k+ `nodename nor servname provided` errors reaching
  `discord.com`, alongside multiple recorded connectivity outages). That is
  environmental, and reconnecting is the correct response to it — the
  duplication was a bug at any reconnect rate.
- **A long reply to the user was truncated; now it is split.** Outbound text
  past Discord's per-message limit (~1900 chars) used to be chopped with a
  trailing `…`, and the tail was lost. An agent's mail body posted into its
  conversation thread, and any command/ack reply, are now split across as many
  messages as they need and sent in order — nothing is dropped (mg-dcfc, the
  outbound complement of the mg-7e0c "never truncate the payload" rule). Parts
  break on the softest boundary available at or before the limit — a blank
  line, else a line, else a sentence end, else a word — so a split never lands
  mid-word unless a single token is itself longer than a whole message. Each
  thread part carries its own always-closed code fence; the sender/subject
  header rides the first part only, since Discord groups a sender's consecutive
  messages and the thread name already holds the subject. The DM card is
  unchanged: it stays a compact preview by design, with the full text one tap
  away in the thread (or via `read <mg-id>`), so no content is lost there.

- **The task-transition watcher died silently on a transient `mg list`
  timeout.** A single `mg command timed out` — which fires even at rest, where
  `mg list` benchmarks at ~0.01s, so it is a transient flake and not contention —
  could stop `watch_task_transitions` while the bridget *process* stayed alive
  and logged in. launchd/KeepAlive and `bridget-supervise` only react to process
  *exit*, so nothing restarted it: the pogo channel went silent for 44 minutes
  until a manual `launchctl kickstart`. The watcher now catches the timeout,
  backs off (growing from one poll interval, capped), and retries — the thread
  never exits on a timeout.

  It also touches a dedicated liveness heartbeat, `~/.pogo/health/bridget.heartbeat`,
  at the top of **every** cycle (including timeout cycles), so a dead watcher is
  detectable as a stale mtime — the exact signal pogod's tier-1 reaper (mg-d18b)
  keys on, closing the KeepAlive blind spot. Declare the job as
  `com.pogo.bridget|~/.pogo/health/bridget.heartbeat|<period>` under `[reaper]`
  to have a stale watcher kickstarted automatically. `tests/test_watcher_liveness.py`
  injects one timeout and proves the watcher keeps posting and keeps ticking,
  then kills the watcher by PID and proves the heartbeat goes stale. Timeout
  *tuning* was deliberately not treated as the fix: the trigger is a flake, so
  the thread must survive regardless of the timeout value (mg-3499).

- **A *storm* of `mg list` timeouts wedged outbound delivery for ~70h while the
  process and heartbeat stayed alive.** The mg-3499 fix survived a *single*
  transient timeout; it did not survive a sustained flood. Root cause: `run_mg`
  is a synchronous `subprocess.run(..., timeout=30)` called directly from the
  async poll loops, so a hung `mg` blocked the **entire** shared event loop for
  up to 30s per call. Back-to-back timeouts kept the loop blocked cycle after
  cycle; discord.py could not service its gateway heartbeat, Discord dropped the
  socket, and outbound delivery — `watch_mailbox`, a *different* task on the same
  loop — starved for ~70h, silently eating the human's mail. Yet
  `~/.pogo/health/bridget.heartbeat` kept ticking the whole time, because the
  task-transition poller that touches it does not need Discord to run: it is a
  **loop** heartbeat, not a **delivery** heartbeat, so nothing watching it fired
  (mg-e5b8, recurrence of mg-3499).

  Three changes, defense in depth:

  1. **The pollers run `mg` off the event loop** (`run_mg_async` →
     `run_in_executor`). A slow or hung `mg` now degrades the pollers without
     freezing the loop, so the delivery watcher, the gateway heartbeat, and
     inbound handling all keep running through a storm. This is the root-cause
     fix for "an mg storm stops delivery." `watch_idea_claims` also gained the
     bounded, capped backoff `watch_task_transitions` already had — it had none,
     and was a second engine hammering a loop-blocking `mg list` every poll.

  2. **A delivery-liveness heartbeat, `~/.pogo/health/bridget.delivery.heartbeat`.**
     The mail watcher touches it only at the end of a poll cycle that actually
     delivered — or had nothing to deliver — with **no send failure**. The moment
     mail is queued and sends fail (or the delivery loop stops iterating), its
     mtime freezes while the loop heartbeat may keep advancing — so a reaper can
     finally catch this wedge. Declare it under `[reaper]` alongside the loop
     heartbeat as
     `com.pogo.bridget|~/.pogo/health/bridget.delivery.heartbeat|<period>`.
     Liveness must reflect the work, not just the loop.

  3. **A loud storm breadcrumb.** After a threshold of *consecutive* `mg list`
     timeouts the poller logs one distinct storm line (rate-limited to the rising
     edge), so a burst is greppable instead of hiding among per-cycle timeout
     lines. The watcher still does not self-exit — it is the delivery heartbeat
     going stale, not a self-kill, that drives the reaper's respawn.

  `tests/test_delivery_liveness.py` storms `mg` (blocked in its worker thread the
  whole window) and proves a mail dropped mid-storm still reaches the user, that
  `run_mg_async` keeps the loop running while `mg` is blocked, and that the
  delivery heartbeat ticks on healthy cycles but **freezes** the moment every
  send fails — the positive control that it *can* go stale on a real wedge.

  *Why `mg list` times out inside bridget at all* was investigated in parallel
  and left as a follow-up (report, not forced): the store has no lock and shows
  no contention even at 8× concurrency, but the task-transition poller passes
  `--all`, which walks ~3000 archive-tombstone files every 5s (vs ~14 without
  it); under I/O/fd pressure that cold directory walk is what stalls past 30s.
  Dropping `--all` from that poller and/or compacting archive tombstones is a
  macguffin/bridget follow-up, tracked separately so this change stays scoped to
  surviving the storm rather than preventing it.

- **Inbound messages were silently truncated at 200 characters.** Free-form chat
  in a mapped channel put the *entire message* in `--subject` whenever it had no
  newline, leaving the body as the literal string `(no body)`. `build_send_args`
  then sliced that subject to 200 characters with a bare `subject[:200]` — no
  error, no marker, `mg` exiting 0. Subjects are bounded; bodies are not.

  This is not cosmetic. A reply authorizing a repository deletion reached the
  mayor as *"Sleep wake is not a critical repo you can delete and recreate if"*
  — stopping mid-clause, on the condition, and reading as a complete sentence.
  **A truncated authorization can invert its own meaning:** "you can delete and
  recreate *if* ⟨condition⟩" and "you can delete and recreate" are different
  instructions, and only the second one arrived. Nothing was destroyed, because
  the mayor declined to act irreversibly on a sentence that stopped mid-clause.
  That caution should not have been the only safeguard.

  The 200-character cap was bridget's own invention, not a limit it was obeying:
  mg stores a 500-character subject and returns it intact, which
  `test_mg_itself_stores_an_overlong_subject` now pins. So the fix does not need
  to split or mark anything — it needs to stop putting the payload in the
  header. `compose_subject_body` now guarantees that **every byte the human
  typed survives into the subject or the body**, and `build_send_args` never
  truncates a body. The subject became what it always was: a bounded, one-line
  label — control characters, which mg rejects in a header, become spaces while
  ordinary spacing is left as typed — and, when it must be shortened, elided
  with an explicit, truthful marker rather than a bare slice:

      … [truncated 4843 chars; full text in body]

  A bare `[:200]` leaves a grammatical sentence that merely happens to stop
  early, and the reader gets no signal. That matters more than it sounds,
  because truncating an instruction is biased toward the dangerous reading:
  English puts the imperative first and the guard clause last ("delete it
  *unless* …", "go ahead, *but* not production"), so clipping the tail strips
  the condition and keeps the command. The result stays syntactically
  plausible. The marker is the signal that a condition may have been stripped.

  Channel chat no longer takes its subject from the first line either — a
  reversal of an earlier decision. A person chatting has no subject line, only a
  first sentence, and promoting that sentence to the subject is the same defect
  wearing a different hat. The `mail` verb still honours an explicit
  `subject⏎body` split, because there the human really is composing mail, and it
  now routes through `build_send_args` instead of hand-rolling its own argv.

- **Outbound task-title labels were bare-sliced with no truncation marker.** The
  inbound fix above stopped the *dangerous* case (a payload silently clipped in
  a mail header). Its point-3 audit noted the outbound path — an mg task/idea
  title rendered onto a Discord card — is safer, because the full title always
  survives in the mg item the card names. But three of those renders trimmed the
  title with a bare `(title or '?')[:80]`: transition announcements
  (`format_transition`), idea-claim announcements, and the status board's
  in-flight list. A label may be trimmed, but the trim must be *visible* — a bare
  slice clips mid-word and reads as a whole sentence, exactly the mg-7615 card
  whose title stopped at *"…I want it to be mo"*. If that card is the only place
  the task is seen, a reader acts on a sentence that ends at "mo". All three now
  route through `_elide`, so an over-long title ends with a `…` the reader can
  act on — the same visible-marker principle as the inbound fix, sized for a card
  title where the mg id already points at the full text. (mg-2635)

- **A message the human *sent* echoed back bare-sliced, with no `…` marker.**
  Daniel reported (2026-07-10) that a long DM he sent came back looking cut off,
  while the mail he *receives* is correctly marked (mg-2635). The report was a
  real asymmetry: the payload was never in danger — `mail`/`idea:`/`bug:` DMs and
  mapped-channel chat all reach the agent's `--body` verbatim, as
  `test_dm_echo.py`'s `InboundPayloadIsVerbatim` now pins — but four *labels*
  derived from that text were still trimmed with a bare slice. The `mail` and
  channel-chat acks echoed `subject[:60]`, and the `idea:`/`bug:` verbs cut the
  mg item title with `body.splitlines()[0][:60]`. Each clips the tail with no
  signal, so a person watching their own instruction come back stopped mid-clause
  reads it as complete — the same dangerous reading mg-7e0c and mg-2635 close,
  arriving on the one surface still missing the marker. All four now route through
  `_elide`, so an over-long echo or title ends with a `…`; the full text still
  reaches the agent, and the label finally admits it is only a label. (mg-3f94)

- **`bridget-supervise` could pin itself to a deleted worktree and respawn into
  a FATAL forever, silently.** `BRIDGET_BIN` was resolved once at startup and
  re-exec'd unchanged on every restart, so a supervisor started against
  `~/.pogo/polecats/<id>/bridget` kept that path after the worktree was reaped:
  launchd (`KeepAlive`, `ThrottleInterval=10`) then respawned it into
  `FATAL: no bridget at …` every ten seconds until a human re-pointed the path
  by hand — eighteen minutes, on 2026-07-10. It emitted no alert, and neither
  `launchctl list` nor `pogo doctor --check` could see it, because both ask
  whether a process exists and a respawn loop always has one. Three changes,
  because none of them subsumes the others: the supervisor refuses to exec any
  target resolving under `~/.pogo/polecats/` (`BRIDGET_ALLOW_EPHEMERAL_BIN=1`
  overrides, for smoke-testing a build in place); it re-checks the target before
  *every* spawn rather than pinning it, which is what catches a path that goes
  away — or a `~/.pogo/bin/bridget` symlink that gets repointed into a worktree
  — after startup; and when it rejects the target it falls back to the durable
  `~/.pogo/bin/bridget` and keeps supervising instead of dying. A `BRIDGET_BIN`
  merely *missing at startup* still refuses to start, since nothing is running
  yet and substituting a different binary for the one the operator named would
  be its own bug. Above all it is now loud: any target it will not exec is
  logged to stderr as well as stdout and mailed to `mayor`, rate-limited to one
  per `BRIDGET_ALERT_COOLDOWN` (900s) through an on-disk stamp, since every
  respawn is a fresh process and 360 mails an hour would be its own silence.

- **`bridget-supervise` ignored SIGTERM for the whole of its restart backoff.**
  bash runs a trap only once the current *foreground* command returns, so the
  backoff's `sleep "$backoff"` deferred the `on_signal` handler for up to
  `BRIDGET_MAX_BACKOFF` (300s default); 2m44s was measured. That contradicted
  the script's own promise that `launchctl bootout` and `kickstart -k` work, and
  it was not merely slow: launchd escalates an unanswered SIGTERM to SIGKILL, so
  stopping or restarting the job mid-backoff killed the supervisor and left
  bridget running with nothing watching it — the exact failure the wrapper
  exists to prevent. The sleep now runs in the background under `wait`, which
  *is* interruptible, and the handler reaps it instead of orphaning it. The
  existing signal tests all happened to signal the wrapper while bridget was up,
  where it parks in `wait "$child"`; the backoff was the untested half.

- **bridget re-sent the same task transitions to the user's DM every five
  seconds, forever.** `mg list --json --all` emits some ids *twice* — once live,
  once as an archived tombstone (`mg-4b2a`, `mg-7387` and `mg-913e` each appeared
  as both `shelved` and `archived`). `watch_task_transitions` diffed and assigned
  `states[tid] = status` line by line, so it announced the first record and then
  stored the second; the next poll saw the stored status contradicted by the
  first record again and re-announced. About 95 of the last 100 DMs in the
  maintainer's inbox were three "📦 shelved" messages on repeat.

  The listing is now reconciled to one status per id *before* the diff, in the
  new `reconcile_task_states`. An id whose records disagree is recorded but never
  announced, which also makes the outcome independent of the order `mg` happens
  to emit duplicates in. Genuine transitions still announce exactly once.
- **Every documented way to run bridget crashed on `import discord`.** The
  shebang is `/usr/bin/env python3`, so the `~/.pogo/bin/bridget` symlink from
  the quick start, the launchd plist and the systemd unit all ran under the
  *system* interpreter — which has no `discord.py`. It is in the venv
  `install.sh` builds, and nothing ever used that venv. bridget now re-execs
  itself into `BRIDGET_VENV_DIR` (default `~/.pogo/venv-bridget`) when
  `discord` is not importable, guarded against an exec loop, and still reports
  config errors under whichever interpreter you started it with. An install
  that put `discord.py` on the system interpreter (`install.sh --no-venv`)
  imports it directly and never re-execs.

- **Threading no longer collapses after the first round-trip.** Conversations
  were keyed on `References[0]`, assumed to be the reply-chain root. It is not:
  `mg mail send --in-reply-to X` seeds `References: [X]` — the parent — and it
  is the primitive both bridget and the agents reply through. The second and
  every subsequent inbound mail therefore rooted a fresh Discord thread, mutes
  keyed on the old conversation stopped applying, and the conversation map grew
  one entry per message. No mail was ever lost. Conversations are now matched by
  a message-id index, and bridget records the id `mg` assigns each reply it
  sends — the agent's answer names that id and nothing older.
  `tests/test_mg_threading.py` drives a real `mg` through two round-trips, under
  both commands an agent answers with (`mg mail send --in-reply-to` and `mg mail
  reply`, which lose the root at different hops); the hand-authored `References`
  fixtures that let this ship could not have caught it, because none of them
  carried the header shape `mg` actually writes.

  A consequence worth stating plainly: **conversation identity no longer depends
  on the subject line.** Nothing keys on it. A reply whose first line becomes the
  outbound subject could not have moved a message out of its conversation. That
  made the multi-line-reply behaviour purely cosmetic, and free to decide on its
  own merits — see "a multi-line reply in a thread" under Changed.

- **Mail delivery is at-least-once, and a redelivery cannot duplicate a thread
  post.** `poll()` persisted the seen-set *before* the caller delivered.
  `unsee()` covers a graceful send failure but structurally cannot cover a
  SIGKILL, OOM, or power loss in the window between the seen-set hitting the
  disk and the mail hitting Discord — a killed process does not get to run
  `unsee()`. That mail was marked seen forever and, because bridget is
  observe-only, it stayed unread in `new/` where nothing would ever surface it
  again. The watcher now commits a mail only once it has landed. Making
  redelivery routine exposed a second bug: `post_to_thread` runs before
  `user.send`, so a failed DM re-posted the same mail into the thread. The
  conversation store tracks which messages it has already rendered. The DM
  itself is not deduplicated — Discord offers no idempotency key — so the trade
  is explicit: a duplicate DM is recoverable by reading it twice, a lost mail is
  not. In the same spirit, a mail that fails to *read* (an EIO or EACCES from a
  network filesystem) is now retried across a few polls before the watcher gives
  up on it, rather than being marked seen — and so lost — on the first bad read.
  And a redelivery whose thread the human has since deleted re-roots the thread
  and posts there, instead of trusting a record about a thread that is gone.
- **A code block cannot be escaped by the text inside it.** A mail body
  containing a triple backtick closed bridget's code fence early, and the
  remainder rendered as raw markdown. Agents post code constantly, so this was
  the common case, not the adversarial one. Truncation of a long mail now
  happens inside the fence, too — chopping the rendered string is how the
  closing fence used to get lost.
- **A header with an empty value no longer swallows the headers after it.**
  `_split_headers` keyed on `': '` (colon-space), but RFC 5322 makes that space
  optional; `Subject:` read as a body line, taking `In-Reply-To` with it, and
  the mail rooted a fresh thread. Latent rather than live — `mg` requires a
  non-empty `--subject` — but not a property worth depending on.

### Changed

- **The task-transition watcher stopped walking the archive on every poll.**
  The 5-second transition poll ran `mg list --json --all`, and `--all` walks
  *every* archived tombstone and shelved item — measured at ~3094 files (~2932
  archive tombstones + ~148 shelved) versus ~14 for a plain `mg list`, ~200×
  the I/O and growing without bound as the archive fills. That per-poll walk was
  what fed the `mg list`-timeout storm that once wedged delivery for ~70h
  (mg-e5b8); bridget now *survives* that storm, and this cuts how often it hits
  it. The poll is now split: a cheap non-`--all` **hot poll** every
  `BRIDGET_POLL_INTERVAL` catches `claimed`/`done` (which `mg list` shows by
  default), and the expensive `--all` **full diff** runs only every
  `BRIDGET_FULL_POLL_INTERVAL` seconds (default 60) to catch `shelved`/archived
  transitions the hot poll can't see. The two diffs keep separate state caches
  so their different id-views never clobber each other, and `done` is announced
  hot-only so the two pollers never double-DM the same transition. The one
  visible trade: a `📦 shelved` notice can now lag by up to
  `BRIDGET_FULL_POLL_INTERVAL` instead of one poll interval. Verified
  end-to-end that dropping `--all` from the hot poll does **not** regress
  `done`/`shelved` announcements (mg-4fc0).

- **A reply is acknowledged by a reaction on your message, not a post in the
  thread.** Typing a reply into a conversation thread used to draw a
  `✅ delivered to \`mayor\` — …` line into the very thread you were reading;
  Daniel asked twice to stop that chatter. bridget now reacts on your own
  message instead: 👀 the instant you send it ("seen"), then ✅ once the mail is
  on its way — or ❌ **plus** the reason as text, because a bare cross would be a
  worse silence than the one removed. Routing (mail to the agent, threaded with
  `--in-reply-to`) is unchanged; only the acknowledgement surface moved. The
  `⚠️ ambiguous` case stays text — it has to list candidates for you to pick,
  which a reaction can't. Needs the bot's **Add Reactions** permission in the log
  channel; without it delivery is unaffected, the ✅/❌ just don't appear
  (mg-aefb).

- **A multi-line reply in a thread keeps the conversation's subject.** Typing
  two lines into a thread used to send the first as `--subject` and the rest as
  `--body`, mirroring the `mail` verb. Both lines are now body, and the subject
  is always `Re: <conversation subject>`. Composing and replying are different
  acts: a new mail needs a subject and the human supplies it; a thread reply
  does not, because the subject is on the thread they are looking at. The old
  behaviour broke subject continuity for the agent and put the human's first
  sentence in its inbox as a non-sequitur. `send_channel_chat_mail` — free-form
  text in a mapped channel, where the human *is* composing — still splits.

- **The core no longer renders.** `Ack` carries `kind` plus the facts behind it
  and no longer truncates a subject or a stderr dump; `SettingsStore.describe()`
  became `summary()`, a dict; `thread_title(limit=...)` no longer bakes in
  Discord's 100-character thread-name cap. `render_ack()` and `render_settings()`
  in the adapter hold everything that moved. Internal — no user-visible change.
- **`install.sh --no-venv`** skips venv creation and the dependency install, the
  only step that needs the network. It exists so the installer can be tested by
  actually running it (`tests/test_install.py`), and is useful if you manage the
  venv yourself.
- **Every source file carries a copyright line, an SPDX tag, and the GPL's
  warranty disclaimer**, with a GPL-3.0 §5(a) modification notice on the files
  that came from upstream. `AUTHORS` describes what is there rather than
  overstating it.

- `install.sh` now tightens `~/.pogo/bridget.env` to `600` on every run, not
  only the run that created it. bridget warns at startup if it is readable
  beyond its owner.
- The maildir watchers are now explicitly observe-only, sharing one audited
  implementation (`bridget_core.mailbox`). They read `new/` and never move
  anything out of it; `mg mail read` owns that transition. The `dismiss` and
  `read` commands still mark mail read, because the user asked them to.
- The seen-set is written atomically and garbage-collected by *presence* — a
  filename is forgotten only once its message has left `new/`. It is never
  trimmed by age: because reads are observe-only, a delivered message stays in
  `new/`, so dropping its name re-delivers it on the next poll and every poll
  after that.
- Delivery is at-least-once. A Discord send failure (rate limit, 5xx) now
  un-sees the mail and retries on the next poll instead of consuming it.
- With no log channel, `mute all` and quiet hours stop the watcher consuming
  mail rather than swallowing it, so it is delivered once you are audible again.
- Mail suppressed by quiet hours is no longer invisible when threading is on:
  it still lands in the log channel.
- Inside a conversation thread, only unambiguous commands (a workflow verb with
  an mg-id, or an `idea:`/`bug:` prefix) are treated as commands. Everything
  else is a reply, so "status is green, ship it" reaches the agent instead of
  printing a status dump, and "dismiss all of that" cannot inbox-zero the human.
- Bare `unmute` now explains itself instead of unmuting every DM, mirroring
  bare `mute`.

## [1.0.0] - 2026-05-09

Feature parity with the original personal pogo-discord-bridge install. First
release suitable for external use.

### Added

- `quiet <true|false> [HH:MM HH:MM]` — toggle agent quiet hours; writes shared
  system state to `~/.pogo/quiet.json`.
- `nudge <agent> [reason]` — wake a stalled agent via `pogo nudge`. Adds
  `POGO_BIN` env key.
- `bug: <text>` and `bug: [tag] <text>` — file a bug-type work item (mirrors
  the `idea:` parser).
- `mail <subject>\n<body>` — send a mail to a configurable recipient. Adds
  `POGO_MAIL_RECIPIENT` env key (default: `mayor`).
- `agents` — list crew agents with status, health, and last/next cycle data
  (reads `~/.pogo/agent-status/<name>.json`).
- Task transition notifications — Discord DMs on task claim/done/shelve.
  Cache: `~/.pogo/bridget.task-states.json`.
- Idea claim notifications — Discord DMs when the architect claims a new
  idea. Cache: `~/.pogo/bridget.idea-claims.json`.
- `restart` — `git pull` + syntax check + `os._exit` so the supervisor
  (launchd / systemd) respawns from the updated tree. Adds optional
  `BRIDGET_REPO_DIR` env key (defaults to self-detect from `__file__`).
- `balance` — check whether any agent is hitting Anthropic credit-balance
  errors (regex-matches `recent_output_tail`; known limitation: false
  negatives on ANSI-encoded output, deferred to a future v1.x).

### Documentation

- README sweep: complete Commands list, Configuration table, Quick start, and
  Troubleshooting sections.
- `bridget.env.example`: covers all current env keys with comments.
- `CUTOVER.md`: step-by-step migration guide for users coming from the
  personal pogo-discord-bridge install (also useful as a fresh-install
  walkthrough).

## [0.1.0] - 2026-05-07

Initial scaffold. Generalized pogo↔Discord bridge with env-driven config:
`approve`, `reject`, `revise`, `explain`, `next`, `read`, `idea:`, `dismiss`,
`status`, `help`. GPL-3.0 license.
