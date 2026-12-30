# Storage transfer and backup

DrG Media owns its database, objects, configuration, Telegram session, limits and checkpoints. DrG Space backups do not include them. Preserve a consistent archive copy independently. Never substitute a database-only copy for its associated objects.

Changing `FP_STORAGE` does not copy existing data. Database records refer to object keys relative to the configured backend and prefix; retain those keys exactly. The service's objects include message bodies, originals, thumbnails, avatars and supported outgoing/export data.

## Verified local-to-S3 transfer

1. Stop the worker and all API writers. Record the actual Compose project, overrides, database and object locations; retain a consistent recovery copy before changing them.
2. Create a private dedicated destination bucket/prefix with scoped credentials. Do not reuse the portal's object namespace.
3. Enumerate the exact local objects. Record relative keys, sizes and SHA-256 checksums outside the object directory.
4. Copy objects without renaming keys. Verify the destination listing and download every copied object to compare its complete size and checksum; an ETag alone is insufficient.
5. Set `FP_STORAGE=s3` and the destination settings in the existing `.env`. Keep the same database, session, archive IDs and operational state. Recreate API/worker with every previous Compose override and the same project name.
6. Check authorized `/v1/status`, groups, message bodies, avatars, originals, thumbnails, byte-range video and portal integration. HTTP liveness alone does not verify S3.
7. Only after full verification, consider deleting precisely the source objects in the checked transfer journal. Recheck unchanged source checksums and matching destination objects first. Never delete the entire volume, database, session or manual exports as part of object cleanup.

Before source deletion, rollback can restore the previous configuration and local backend. Once new messages or edits exist, reconcile them first: blindly restoring an older database or backend can lose new content. After local copies are removed, rollback requires verified reverse copying from S3.

Store transfer journals and recovery material privately, not in public Git or user object paths. S3 versioning requires a separate lifecycle policy. Preserve existing prefixes during an upgrade; a new prefix creates a different object namespace rather than migrating the old one.

## Database and updates

SQLite and PostgreSQL are metadata alternatives; object storage is independent. A backend transfer does not itself change the SQL schema. Database changes require an explicit supported migration and recovery plan, not a fresh empty database. Do not run a transfer concurrently with writes. See [updates](updates.md).

## Cold backup and recovery

Use the original project name, environment file and every Compose override on the source. The examples use `docker compose` as shorthand for that full command. Confirm the resolved volume names and the database and storage backends first. Keep a copy of the exact API and worker image or its immutable reference. Block new writes and stop any imports, then stop both services. Keep PostgreSQL running if used.

```sh
set -eu
umask 077
backup=$(mktemp -d)
docker compose stop worker api
cp .env "$backup/settings.env"
docker compose run --rm --no-deps -T api tar -C /data -cf - . > "$backup/data.tar"
tar -tf "$backup/data.tar" >/dev/null
```

The complete `/data` tree includes the default SQLite archive, local objects, hidden checkpoints, pauses and any Telegram session. Include separately mounted paths, external settings and secrets in the same recovery set. For the bundled PostgreSQL service, also run the following while writers remain stopped.

```sh
docker compose exec -T postgres pg_dump -Fc -U family_photo family_photo > "$backup/archive.dump"
```

For S3, copy the exact object prefix and metadata, record relative keys, sizes and checksums, and verify each downloaded object. Keep writers stopped until the whole recovery set is consistent. Store the complete set in protected storage outside the host before resuming service. A temporary directory is only a staging area. If any step fails, keep the previous verified backup and investigate before continuing the update.

### Test a restore

1. Use a separate project, distinct container names, empty volumes, an independent database and a private empty destination for objects. Keep the test isolated from the portal, Telegram and public networks. Review the saved configuration before starting anything and replace all source storage and network references. Do not start a second reader with the same Telegram session.
2. Point `backup` at the trusted recovery directory. Use the **destination** Compose project and overrides throughout. For the bundled PostgreSQL backend, start only its fresh database and restore the dump first.

   ```sh
   docker compose up -d --wait postgres
   docker compose exec -T postgres pg_restore --exit-on-error -U family_photo -d family_photo < "$backup/archive.dump"
   ```

3. Restore the complete tree into the empty application volume using the matching image. Check that UID 10001 can read and write it. For S3, also restore the verified object set and compare keys and downloaded bytes before starting the API.

   ```sh
   docker compose run --rm --no-deps -T api tar -C /data -xf - < "$backup/data.tar"
   docker compose up -d --wait --no-deps api
   ```

4. Check authorized `/v1/status`, archive IDs, messages, replies, originals, thumbnails, byte ranges, cursors and pending download offsets. During a real cutover, stop the old reader before enabling the recovered worker. Confirm its heartbeat, source state and outstanding wait deadlines before admitting writes.

For a compatible application rollback, stop both services, select the previous image for **both** and recreate them with the same data and settings. If formats changed, recover the matching database, objects and operational state together in a fresh destination. Reconcile any writes since the snapshot before switching over. Keep the previous volumes and object set intact until recovery is verified.
