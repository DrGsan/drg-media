# Changelog

Application versions are independent of DrG Space; `api_version=1` is the integration protocol. Preview changes are consolidated into their stable release. Versions before 1.0.0 describe retrospective development milestones rather than separately published releases.

## [1.14.16] — 2026-12-30 — Reliable delivery and shutdown

- Check attachment size before sending and retry temporary storage failures during preparation. Messages with unconfirmed delivery still require review.
- Let the worker finish active storage operations and disconnect from Telegram during a normal shutdown.

## [1.14.15] — 2026-12-30 — Server image dependencies

- Remove an unused Python package from the API and worker image. The archive format and client compatibility stay the same.

## [1.14.14] — 2026-12-29 — Media history and worker performance

- Reduce the memory used to make photo previews. Skip finished files when resuming a transfer batch and avoid an extra lookup when paging through messages.

## [1.14.13] — 2026-12-29 — Download ranges

- Use the same byte range handling for archived media, chat attachments and ZIP exports. Preserve download headers, playback seeking and support for resuming downloads.

## [1.14.12] — 2026-12-24 — Runtime and database driver updates

- Update the Debian 13 base image and the PostgreSQL driver. The archive data format, SQLite support and API v1 are unchanged.

## [1.14.11] — 2026-12-24 — Archive upload maintenance

- Use a single upload lifecycle for archive objects. Test cleanup of interrupted uploads, protection of active uploads and repeated cleanup using the same path as the worker.

## [1.14.10] — 2026-12-14 — Lighter archive and chat updates

- Load chat updates and export lists in batches. Continue checking group access during each download.
- Skip unnecessary archive scans when no partial downloads exist and avoid reading old reactions for messages without reactions.
- Read shared previews once per repair batch and check animated sticker sizes while opening them.
- Reduce work when calculating local storage and PostgreSQL database usage.

## [1.14.9] — 2026-11-26 — Telegram names in family chats

- Show the Telegram username when available. For people without one, show their public first name and surname, or just their first name.
- Refresh author labels on older messages when the group bot can verify a profile.
- Update the API before the worker to create the lookup schedule table. Use the existing Compose settings and volumes.

## [1.14.8] — 2026-11-26 — Verified Telegram author names

- Use public Telegram profiles from the same group when displaying authors of family messages and media.
- Display a neutral participant label when the public identity cannot be verified.
- Rebuild the API and worker with the current Compose settings.

## [1.14.7] — 2026-11-24 — Family group catalog during storage interruptions

- Return the active group catalog when optional message previews cannot be read from object storage.
- Bound storage reads for the catalog previews independently of history and downloads.
- Rebuild with the existing Compose settings. No migration or object rewrite is required.

## [1.14.6] — 2026-11-20 — Faster previews for copied groups

- Reuse a decoded message object across group previews that reference the same object within a catalog batch.
- Fetch the current preview on each request so that source edits, snapshots and group access retain their existing behavior.
- Update the API and worker together with the existing Compose settings. The release requires no migration or object rewrite.

## [1.14.5] — 2026-11-17 — Runtime security updates

- Update image decoding, certificate trust and ASN.1 dependencies to patched releases.
- Preserve existing archives, previews, Telegram sessions and Space integration.
- Compatibility: API version, database schema, keys, environment and object paths are unchanged. No migration or original-file rewrite is required. Update API and worker together with the existing Compose settings.

## [1.14.4] — 2026-11-16 — Preview dimensions in history

- Include optional latest-message previews in the group catalog using bounded cross-group metadata queries.
- Return stored preview width and height with the existing batched history response.
- Preserve single-photo and video frames before previews load, without per-file metadata queries.
- Record dimensions during downloads, imports and site uploads; provide a bounded one-time fill for older thumbnails.
- Compatibility: API version, keys, environment, sessions and object paths stay unchanged. Existing databases need the two additive columns and the one-time metadata fill described in the update guide before starting the new API/worker. Older readers can ignore the added columns.

## [1.14.3] — 2026-11-15 — Batched history metadata

- Load chat history with fewer repeated database queries for senders, reactions and attachments.
- Preserve album boundaries, bot attribution, edits, custom emoji and group access checks.
- Compatibility: API version, schema, object layout, environment, keys and Telegram session are unchanged; no migration is needed. Update API and worker together using the existing Compose settings.

## [1.14.2] — 2026-11-11 — Localized Media bot profile

- The managed bot name is Media by default with a localized Russian name, with localized photo and video descriptions.
- The Telegram client label uses Media Server.
- Compatibility: API, schema, environment, keys, archive and session are unchanged; no migration is needed. The existing managed-profile reconciliation applies the text on startup.

## [1.14.1] — 2026-11-11 — Consistent runtime names

- Docker containers, images and Compose project use DrG Media names.
- The DrG Space network supports the drg-media alias while keeping family-photo compatible.
- Existing archive and optional PostgreSQL volumes can be pinned explicitly during the project rename.
- Compatibility: preserve the database, objects, session and keys; follow docs/updates.md before changing a running project.

## [1.14.0] — 2026-11-06 — Voice and video notes

- Recording metadata retains duration and waveform in the existing attachment JSON. Video notes use sendVideoNote and independently acknowledged author text; retries do not duplicate acknowledged parts.
- DrG Media keeps the existing module, command alias, service API, settings, database and object identifiers compatible.
- Fresh configuration is generated from the example without replacing existing credentials; the new drg-media command retains the legacy family-photo alias.
- Compatibility: no schema migration or replacement of working data is required for this baseline. See docs/updates.md.

## [1.13.0] — 2026-11-01 — Complete gallery calendar index

- The private API supplies all gallery months without loading every media page.

## [1.12.0] — 2026-10-28 — Optional Redis metadata cache

- Shared metadata caching is optional; the supported local fallback remains available.

## [1.11.2] — 2026-10-28 — Lightweight HTTP liveness

- The health endpoint checks HTTP availability without opening the archive or querying Telegram/S3.

## [1.11.1] — 2026-10-28 — Batched metadata queries

- Message states and group metadata avoid per-item SQL queries and repeated permission/status work.

## [1.11.0] — 2026-10-26 — Visible gallery revision checks

- Unchanged gallery pages use revision checks, and idle sending/export queues back off while new work wakes them promptly.

## [1.10.1] — 2026-10-26 — Stable Docker identifiers

- API and worker share the image and stable container names while retaining the family-photo network alias.

## [1.10.0] — 2026-10-24 — Outgoing voice recordings

- Authorized voice uploads use the durable sendVoice queue. Temporary delivery conversion preserves the uploaded original.

## [1.9.0] — 2026-10-24 — Voice originals in the archive

- Voice messages retain their original media through the existing download queue and protected playback routes.

## [1.8.0] — 2026-10-22 — Bot startup profile

- The configured bot receives the supported profile and avatar settings at startup.

## [1.7.2] — 2026-10-22 — GIF content validation

- GIF media is recognized and validated even when its declared MIME is incorrect.

## [1.7.1] — 2026-10-22 — Separate animated GIF media

- Animated GIF messages remain distinct from ordinary photo/video gallery items.

## [1.7.0] — 2026-10-21 — Bot reactions and ZIP dates

- Supported reactions use the shared bot identity, and exported ZIP entries preserve message dates.

## [1.6.0] — 2026-10-21 — Source status and bot attribution

- The API reports source state and attributes supported outgoing bot messages.

## [1.5.0] — 2026-10-21 — Bot sending and editing

- Authorized users send and edit supported messages through the durable bot queue, with explicit uncertain-delivery states.

## [1.4.0] — 2026-10-21 — Export completion and source copies

- Background export completion is reported, and independent copies remain accessible when the original source is disabled.

## [1.3.1] — 2026-10-21 — Copy origin validation

- An archive copy cannot be used as the source of another copy.

## [1.3.0] — 2026-10-21 — Independent group copies and ZIP exports

- Archive groups can produce independent copies and background ZIP downloads.

## [1.2.1] — 2026-10-21 — HTML import after source-registry changes

- Offline HTML archives retain their import behavior and identity after managed-source migration.

## [1.2.0] — 2026-10-21 — Managed sources and delayed deletion

- The portal owner manages connected sources. Group removal follows a seven-day recovery period rather than an immediate destructive reset.

## [1.1.0] — 2026-10-20 — Reaction authors and custom emoji

- The archive retains supported reactions, available authors and custom emoji within messages.

## [1.0.0] — 2026-10-19 — First official stable release

- The standalone archive becomes the first officially numbered stable release with its own database, objects and Telegram session.

## [0.12.0] — 2026-10-16 to 2026-10-17 — Paused failing attachments

- Repeated file failures pause the affected attachment while other archive work can continue.

## [0.11.0] — 2026-10-16 — Restart recovery

- Persisted history state and cursors allow synchronization to continue after restart.

## [0.10.0] — 2026-10-16 — Persisted Telegram rate limits

- Server wait deadlines and cautious request pacing survive process restart.

## [0.9.0] — 2026-10-16 — Progress and download cleanup

- Synchronization exposes file/batch progress and reference-aware cleanup.

## [0.8.0] — 2026-10-16 — Custom emoji

- Single custom emoji and their supported animated resources are retained.

## [0.7.0] — 2026-10-16 — Stickers and voice metadata

- Stickers are separate gallery types; historical voice entries retain type and known duration.

## [0.6.0] — 2026-10-16 — Live group events

- New messages, edits and confirmed deletions follow the selected Telegram sources.

## [0.5.0] — 2026-10-16 — Verified live source bindings

- A verified live Telegram group can continue an existing offline archive without changing its identity.

## [0.4.0] — 2026-10-16 — Archive storage accounting

- Archive usage includes its stored message bodies, media, previews and avatars.

## [0.3.0] — 2026-10-15 — Telegram group profiles

- Selected groups retain their source names and avatars.

## [0.2.0] — 2026-10-15 — Telegram Desktop HTML import

- Extracted HTML histories and referenced local media can be imported without a live session.

## [0.1.0] — 2026-10-15 — Standalone Telegram archive

- The service establishes a separate archive with metadata and private object storage.
