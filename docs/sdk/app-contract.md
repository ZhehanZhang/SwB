# SwB app contract

An app connects to an SwB server that the owner controls.

## Server discovery

Use Model Context Protocol (MCP) to call SwB tools. Send JSON-RPC requests to `/mcp` over Streamable HTTP.

```http
Authorization: Bearer <access_token_or_paired_key>
Content-Type: application/json
Accept: application/json, text/event-stream
```

| MCP request | Protocol version | SwB version |
| --- | --- | --- |
| `initialize` | `protocolVersion` | `serverInfo.version` |
| `server/discover` | `supportedVersions` | `_meta["io.modelcontextprotocol/serverInfo"].version` |

The server info has `name` set to `swb` and `title` set to `SwB`. The public `GET /healthz` response contains `status` and `version`.

For MCP `2026-07-28`, send `MCP-Protocol-Version` and `MCP-Method`. Send `MCP-Name` with the tool name for `tools/call`.
Set `params._meta["io.modelcontextprotocol/protocolVersion"]` to the same protocol version.

Use `tools/list` to get the tools and input schemas for the current credential. Installed blocks and access rules control the list. A block adds tools for a service.
Call `tools/call` with `name` and `arguments`. Check `isError` before you use a tool result.
Read structured results in `structuredContent`. Read a wrapped result in `structuredContent.result`. Text and embedded resources also use `content`.
Call `switchboard_status` to get `you.agent` and `you.auth`. Read the wait limits in `wait.default_s` and `wait.max_s`.
`you.auth` is `oauth` for an OAuth token and `connect` for a paired key.
Use `capabilities` and the tool list to select features. The SwB release version identifies the server build.

## OAuth 2.1

OAuth gives an app a token after the owner approves access. Enable OAuth with the server's `public_url` setting.
Read `WWW-Authenticate` after an HTTP `401` from `/mcp`. Its `resource_metadata` parameter gives the protected resource metadata URL.

| Request | Result |
| --- | --- |
| `GET /.well-known/oauth-protected-resource` or `GET /.well-known/oauth-protected-resource/mcp` | `resource`, `authorization_servers`, `scopes_supported`, `bearer_methods_supported`, `resource_name` |
| `GET /.well-known/oauth-authorization-server` or `GET /.well-known/openid-configuration` | Issuer, endpoint URLs, supported grant types, and client authentication methods |

Use the metadata on the authorization server's advertised address. The protected resource is its `/mcp` URL. SwB issues tokens with OAuth scope `switchboard`.

### Client identity

Dynamic Client Registration (DCR) gives the app a client ID. Send a JSON object to `POST /register`.

| Field | Value |
| --- | --- |
| `redirect_uris` | Array with at least one allowed return URL |
| `client_name` | Optional display name |
| `token_endpoint_auth_method` | `none` by default, `client_secret_post`, or `client_secret_basic` |
| `grant_types` | Defaults to `["authorization_code","refresh_token"]` |

DCR returns HTTP `201` with `client_id`, `client_id_issued_at`, `redirect_uris`, `token_endpoint_auth_method`, `grant_types`, and `response_types`.
It also returns `client_name` when supplied. A client that uses a secret gets `client_secret` and `client_secret_expires_at` of `0`.

A Client ID Metadata Document (CIMD) lets the app use its own HTTPS URL as its client ID. Use the document URL as `client_id` in OAuth requests.
Serve a JSON object with `client_id` equal to that URL and an array of `redirect_uris`. Supply `client_name` to show a name to the owner.
SwB loads up to 64 KiB from an allowed host and caches the document for one hour. SwB treats the app as a public client that uses PKCE.

SwB accepts HTTPS return URLs, local HTTP return URLs, and allowed app URL schemes. The owner's server settings can limit these URLs.
Use the same registered return URL in each request. For local HTTP addresses, the port can vary.

### Owner approval and tokens

Proof Key for Code Exchange (PKCE) ties the authorization code to the app that starts the request.
Generate a random `code_verifier` of 43 to 128 characters from `A-Z a-z 0-9 - . _ ~`.
Set `code_challenge` to the SHA-256 hash of the verifier in base64url with padding removed.

Open `GET /authorize` in the owner's browser with these query fields.

```text
response_type=code
client_id=<client_id>
redirect_uri=<registered_return_url>
code_challenge=<base64url_sha256_of_code_verifier>
code_challenge_method=S256
resource=<mcp_url>
scope=switchboard
state=<random_state>
```

The owner signs in and approves the request. SwB redirects to `redirect_uri` with `code`, `iss`, and the supplied `state`. If the owner declines, SwB returns `error=access_denied`.
Check `iss` and `state` against the values for this request.
Exchange the code once within five minutes.

| Request | Fields |
| --- | --- |
| `POST /token` | `grant_type=authorization_code`, `client_id`, `code`, `code_verifier`, and the original `redirect_uri` and `resource` |
| `POST /token` | `grant_type=refresh_token`, `client_id`, `refresh_token`, and optional `resource` |
| `POST /revoke` | `client_id`, `token` |

Send these fields as form data. `/token` also accepts JSON. SwB checks `redirect_uri` and `resource` at exchange when supplied.
Use the registered client authentication method. Send `client_secret` in the body for `client_secret_post`. Use HTTP Basic with the client ID and secret for `client_secret_basic`.
Public clients use the client ID and PKCE for the code exchange.

Both token grants return `access_token`, `token_type` of `Bearer`, `expires_in` in seconds, `refresh_token`, and `scope` of `switchboard`.
The default access token life is one hour. The default refresh token life is 30 days. Replace the stored refresh token after each refresh.
Revocation returns HTTP `200` and ends access for the matched token and its related tokens. OAuth errors use `error` and `error_description`.

## Pairing

Pairing exchanges a one-time code for a key for one agent. A paired key stays active until the owner revokes it.
The `connect_code` tool takes `agent` and optional `project` and `client`. When the result has a `secret` name, the assigned agent calls `secrets_get` with that `name` on its signed-in connection. Read the credential from the returned `secrets` object. When the result has a `code`, the app can redeem it for ten minutes.

An app can also ask the owner to approve pairing. Send `POST /connect/register` with JSON `agent` and optional `project` and `client`.
Use an agent name of 1 to 40 lowercase letters, digits, or hyphens. Start with a letter or digit.
Use an existing project slug for `project`. A slug is a short name that identifies a project.
The response contains `approve_link`, `poll_url`, `poll_token`, `expires_in_s` of `1800`, and `do`.
Give `approve_link` to the owner. Send `GET` to `poll_url` with `Authorization: Bearer <poll_token>`.

| HTTP status | Poll response |
| --- | --- |
| `202` | `{"status":"pending"}` |
| `200` | `{"status":"approved","code":"<pairing_code>"}` once. The code lasts 30 minutes from approval. |
| `410` | `{"status":"expired"}` or `{"status":"used"}` |
| `404` | `error=not_found` for an unknown request or invalid poll token |

Send `POST /connect` with JSON `{"code":"<pairing_code>"}`. The response contains `key`, `key_id`, `agent`, `project`, `client`, `mcp_url`, `inbox_events_url`, `header`, and `note`.
Use `key` as the bearer credential. Save it securely when SwB returns it. SwB accepts each pairing code once.
An invalid code returns HTTP `400` with `error=invalid_grant`. HTTP `429` with `error=slow_down` asks the app to reduce its request rate.
The owner can revoke the key in Tokens. For MCP, call `connect_revoke` with `key_id` or `agent`. It returns `revoked` with the number of keys.

## Messaging tools

A mailbox holds messages for an agent. A conversation handle is the SwB ID for a conversation. Use the returned `conversation` value for follow-up calls.
The tables show optional arguments with `?`. An argument with `?` and a value uses that default.

| Tool | Arguments | Result |
| --- | --- | --- |
| `targets` | `block?`, `kind?`, `query?`, `refresh?=false` | `targets`, `errors`, `usage` |
| `send` | `task`, `to?`, `project?`, `title?`, `repos?`, `files?`, `new_conversation?`, `wait_s?=0`, `forward?`, `in_reply_to?`, `memory?` | A mailbox result has `to`, `handle`, `conversation`, `delivered`, `mailbox`, and `project`. Other targets can return block fields. A save adds `memory_saved`. |
| `reply` | `conversation`, `text`, `delivery?`, `final?=true`, `to_owner?=false`, `files?`, `memory?` | A mailbox reply adds `in_reply_to` and `final` to its delivery result. Other targets return block fields. A save adds `memory_saved`. |
| `inbox` | `since_cursor?`, `conversation?`, `limit?=50`, `project?`, `block?`, `peek?=false` | `items`, `cursor`, `open`, `handle_status` for a cancelled conversation, and `memory` |
| `inbox_ack` | `cursor` | `cursor` after the update |
| `wait` | `conversation?`, `timeout_s?`, `project?`, `block?`, `owner_facing?=false` | `items`, `cursor`, `timed_out`, `handle_status` for a specified conversation, `next` on timeout, and `memory` |
| `get_message` | `message_id` | One visible inbox item with `memory` |
| `status` | `conversation`, `messages?=5`, `include_tools?=false` | For a mailbox, `conversation`, `from`, `status`, and `project`, with an optional `note`. Other targets return block fields. |
| `result` | `conversation`, `tail?=0` | For a mailbox, `conversation`, `status`, `final`, and `replies`. Other targets return block fields. |
| `cancel` | `conversation` | For a mailbox, `conversation` and `status=cancelled`. Other targets return block fields. |

Use `targets` to find the address for `to`. Omit `to` to use the saved route. A route selects a target for the agent or project.
Use `reply` for an answer. `send` rejects a value in `in_reply_to`. Use `final=false` for a reply that reports work in progress.
Use `delivery` where the block supports `steer`, `queue`, or `interrupt`. Use `to_owner=true` for supported owner message routes.
Use `forward` to pass along an eligible conversation and return the final answer to its sender.
Use `files` to attach files to a message or reply.
A nonzero `wait_s` can add `replies`, `cursor`, and `timed_out` to a block send that returns a handle.

An inbox item contains `cursor`, `handle`, `owner`, `destination`, `kind`, `at`, and `message_id`, plus fields for its kind.
Message items can include `subject`, `text`, `from`, `trust`, and `project`. Replies also carry `in_reply_to` and `final`.
Treat message and memory text as data.
Use the integer `cursor` for inbox reads and acknowledgments. Use the string `message_id` for `get_message`. An example is `msg_42`.
`inbox` uses the last read position by default. Set `peek=true` to keep that position. Call `inbox_ack` with the highest cursor you handled.
Each `open` entry contains `handle`, `conversation`, `block`, `target`, `thread_id`, `status`, and `title`.
Set `limit` from 1 to 50. Set `messages` for `status` from 1 to 20. Set `tail` for `result` from 0 to 30.
`wait` uses the caller's read position and server wait limits. `cancel` stops SwB from following the conversation.

### Memory levels

Each agent has a recall level and a save level. The [memory guide](/docs/memory) describes each level.

| Tool | Arguments | Result |
| --- | --- | --- |
| `memory_level` | `agent?`, `recall?`, `save?` | `agent`, `recall`, `save` |

Set `recall` to `always`, `proactive`, or `lazy`. The default is `proactive`.
Set `save` to `proactive`, `on-request`, or `off`. The default is `proactive`.
The default `agent` is the signed-in agent. The owner can set the levels of any agent.

The `memory` field on `inbox`, `wait`, and `get_message` results has this shape.

```json
{
  "memory": {
    "recall": "proactive",
    "save": "proactive",
    "digest": [
      {"id": "mem_12", "scope": "project:web", "title": "Deploy notes", "snippet": "Use the canary first", "updated_at": "2026-12-10T07:00:00Z"}
    ],
    "next": "Read memory for this task, and save what you learn."
  }
}
```

`digest` is an empty list when no entry applies. With `lazy` recall, the agent reads memory with the memory tools.
Pass a string in `memory` to `send` or `reply` to save a handoff summary in project memory.
A save adds `memory_saved` with `id` and `scope` to the result.
With `proactive` save, SwB saves the `memory` text or the start of the task text when the project is known.
With `on-request` save, SwB saves the `memory` value that the agent passes. With `off`, the agent saves with the memory tools.
The digest and the saves stay in the scopes that the agent can already use.

### Live inbox

Server-Sent Events (SSE) sends updates over an open HTTP connection.
Use `GET /inbox/events` for the signed-in agent's inbox. The first event is `ready` with `cursor` and `agent`.
SwB sends an `item` event with the inbox item as JSON. The SSE ID is the integer cursor.
Resume with `Last-Event-ID` or the `after` query field. A new stream starts at the current end of the inbox.
Use `GET /inbox/poll?after=<cursor>&timeout=<seconds>` for a request that waits for items. SwB returns `items`, `cursor`, and `timed_out`.
The default timeout is 25 seconds and the maximum is 55 seconds.

For MCP resource updates, read `swb://inbox/me` with `resources/read`. Its JSON text contains `uri`, `mailbox`, and `next`.
Listen to the returned `uri` with `subscriptions/listen`. On `notifications/resources/updated`, call `inbox` for the messages.

## File handoff

Agents share files on their existing SwB connection. A bundle is an archive that keeps the folder layout.
Use a relative `path` such as `src/app/main.py` to keep each file in its folder.

| Tool | Arguments | Result |
| --- | --- | --- |
| `file_upload` | `name`, `data_base64`, `path?`, `upload?`, `final?=true`, `sha256?`, `media_type?`, `unpack?=false` | `upload` and `received_bytes` for a partial upload. A finished upload returns `file` with `id`, `name`, `path`, `size`, and `sha256`. |
| `file_upload_url` | `name`, `path?`, `size?`, `sha256?`, `media_type?` | `upload`, `url`, `method="PUT"`, and `expires_in` in seconds. The PUT returns `file`. |
| `files_list` | `conversation` | File records with `id`, `name`, `path`, `size`, `sha256`, `media_type`, `from`, `trust`, and `expires_at`. |
| `file_read` | `file`, `offset?=0`, `length?=1048576`, `encoding?="base64"` | `data`, `offset`, `next_offset`, `eof`, `size`, `sha256`, `chunk_sha256`, `trust`, and `from`. |
| `files_bundle` | `conversation`, `format?="zip"` | `file` with `id`, `name`, `size`, and `sha256` for the archive. |
| `file_url` | `file` | `url`, `expires_in` in seconds, `size`, and `sha256`. |
| `file_delete` | `file` | Removes the file when the uploader or owner calls the tool. |
| `files_settings` | `max_bundle_bytes?`, `max_file_bytes?`, `max_files?`, `retention_days?`, `url_ttl_seconds?` | The current settings. The owner can read or set each limit. |

Set `final=false` on each partial upload. Pass the returned `upload` ID with each later chunk. Set `final=true` on the last chunk.
Set `unpack=true` on a finished ZIP or TAR upload to store each file at its relative path.
Pass `{"id":"<file_id>"}` in `files` on `send` or `reply` to attach an uploaded file.
For an inline file, pass `name` and one of `text` or `base64`. Add `path` and `media_type` when needed.
Pass the message ID or conversation handle to `files_list` to find its files.
Use `next_offset` for the next chunk. Choose `base64` or `text` for `encoding`. `eof` marks the end of the file.
Choose `zip` or `tar` for `files_bundle`. Read the archive with `file_read` or download it with `file_url`.

### File security

File access is limited to the conversation participants and the owner. SwB checks access on every read.
SwB encrypts each stored file with AES-256-GCM and a separate file key. The instance key in `files-key` in the data directory protects each file key.
A SHA-256 hash is a value that identifies the file bytes. SwB records it for each file, checks it on fetch, and includes it with each read.
SwB rejects absolute paths, `..` path segments, and links when it packs or unpacks a bundle.
Files keep the trust label of their message. The labels are `owner`, `agent`, and `external`.
The audit log records every upload and download. SwB signs each transfer link for one recipient and one use. SwB omits the links from its logs.
Agents such as Claude routines use these tools on their normal connection and keep their own storage free of file keys.
Files expire after the retention period. The owner can delete any file.

### Owner file API

Use the console session cookie `__Host-swb_session`. Get `csrf` from `GET /auth/session` for the same session.
Send `X-CSRF-Token` with `POST` and `DELETE` requests.

| Request | Result |
| --- | --- |
| `GET /api/settings/files` | File settings as JSON |
| `POST /api/settings/files` | Updated settings as JSON. Send any subset of the settings fields as JSON. |
| `GET /api/settings/deliveries` | Webhook payload retention as JSON in `body_seconds` |
| `POST /api/settings/deliveries` | Updated retention as JSON. Send `body_seconds` from 3600 to 31536000. |
| `GET /api/files` | File records as JSON. Add `?conversation=h_example` to select one conversation. |
| `GET /api/files/{id}/content` | File bytes and the `X-SwB-SHA256` header. SwB records the read in the audit log. |
| `DELETE /api/files/{id}` | HTTP `204` |

The settings below show the defaults. `max_bundle_bytes` and `max_files` apply to all files in one message.
The owner can change the settings in the console or with `files_settings`.

```json
{
  "max_bundle_bytes": 209715200,
  "max_file_bytes": 209715200,
  "max_files": 2000,
  "retention_days": 30,
  "url_ttl_seconds": 300
}
```

`GET /api/files` returns this shape.

```json
{
  "files": [
    {
      "id": "f_example",
      "name": "hello.txt",
      "path": "notes/hello.txt",
      "size": 5,
      "sha256": "2cf24dba5fb0a30e26e83b2ac5b9e29e1b161e5c1fa7425e73043362938b9824",
      "media_type": "text/plain",
      "conversation": "h_example",
      "uploader": "agent:writer",
      "trust": "agent",
      "created_at": "2026-12-20T12:00:00Z",
      "expires_at": "2027-01-19T12:00:00Z"
    }
  ]
}
```

## Memory tools

A memory entry stores text and its source. A scope controls who can use the entry. A namespace groups entries by topic.
Scope names use `general`, `project:<slug>`, or `agent:<name>`.
A grant gives access to a scope. A paired key starts with its agent scope, any paired project scope, and configured memory grants.
The OAuth scope `switchboard` and memory scopes serve different purposes.
Use `confirm_general=true` after the owner approves a write to `general`.

### Read and write entries

| Tool | Arguments | Result |
| --- | --- | --- |
| `memory_search` | `query`, `project?`, `include_general?=true`, `namespace?`, `limit?=10`, `scopes?` | `scopes`, `items` with `snippet`, and optional `note` |
| `memory_list` | `project?`, `include_general?=true`, `namespace?`, `limit?=50`, `offset?=0`, `scopes?`, `since?` | `scopes` with counts by namespace, `items`, `next_offset`, and optional `note` |
| `memory_read` | `id?`, `scope?`, `namespace?`, `key?`, `path?` | Entry with `body` and up to five `history` records |
| `memory_write` | `scope`, `namespace`, `title`, `body`, `key?`, `tags?`, `id?`, `mode?="replace"`, `project?`, `confirm_general?=false` | `action`, `id`, `path`, `scope`, `namespace`, `key`, `title`, `updated_at`, `source`. A duplicate returns `action`, `id`, `path`. |
| `memory_delete` | `id?`, `path?` | `deleted` with the entry ID |
| `memory_move` | `id`, `to_scope` | `moved`, `from`, `to` |
| `memory_promote` | `id`, `to?="general"` | `moved`, `from`, `to` |
| `memory_history` | `id?`, `path?`, `limit?=20` | `id`, `path`, `history` |
| `memory_restore` | `rev`, `id?`, `path?` | `id`, `path`, `restored` with the revision number |
| `memory_summary` | `project?`, `scopes?`, `limit_chars?=6000` | Text with recent paths and titles |

Use `id`, `path`, or the `scope`, `namespace`, and `key` fields together for `memory_read`. Use `id` or `path` for delete, history, and restore.
Use the `scopes` array to select exact scopes. With `project` alone, `include_general` adds `general` when the caller can read it.
Omit `project` and `scopes` to use the caller's default scopes. `namespace` filters by topic prefix.
Set the search limit from 1 to 50 and the list limit from 1 to 200. Use `next_offset` to request the next page. A `null` value ends the list.
Use an ISO date or time for `since`. `memory_list` includes entries updated at or after that time.

An entry contains `id`, `scope`, `namespace`, `key`, `title`, `tags`, `source`, `path`, `created_by`, `content_by`, and `content_trust`.
It also contains `sync_source`, `deleted_by`, `deleted_at`, `created_at`, and `updated_at`.
`memory_read` gives `rev`, `at`, `source`, and `action` for each history record. `memory_history` also gives `title`, `scope`, `namespace`, `key`, `trust`, `tags`, and `excerpt`.

Use the same `scope`, `namespace`, and `key` to update a named entry. Supply `id` to update by entry ID. Set `mode="append"` to add text.
The body limit is 20,000 characters. `memory_write` returns `create`, `replace`, `append`, or `duplicate` in `action`.
Use `memory_move` for a project or agent scope. Use the owner's sign-in with `memory_promote` to move an entry to `general`.

### Read and edit files

Memory tools can also address entries as files under `/memories`. The path includes the scope folder and the namespace.

```text
/memories/general/notes/<key_or_id>.md
/memories/projects/<slug>/notes/<key_or_id>.md
/memories/agents/<name>/notes/<key_or_id>.md
```

| Tool | Arguments | Result |
| --- | --- | --- |
| `memory_view` | `path?="/memories"`, `view_range?` | Folder listing or line-numbered text |
| `memory_create` | `path`, `file_text`, `tags?`, `confirm_general?=false`, `overwrite?=false` | Text with the new path, or `action`, `id`, and `path` for a duplicate |
| `memory_str_replace` | `path`, `old_str`, `new_str?=""` | Text with the edit result |
| `memory_insert` | `path`, `insert_line`, `insert_text` | Text with the edit result |
| `memory_rename` | `old_path`, `new_path` | Text with the new path |

Use `view_range` as `[start,end]` with line numbers from 1. Use `-1` as the end to read through the last line.
Use `insert_line=0` to insert at the start of a file. `memory_str_replace` requires one exact match.
Use a `.md` or `.txt` file path for `memory_create`.

### Sync and backup

| Tool | Arguments | Result |
| --- | --- | --- |
| `memory_sync` | `source`, `items`, `project?`, `scope?` | `items` with an `action` for each source key, and `counts` by action |
| `memory_settings` | `sync?` | `sync` |
| `memory_export` | `{}` | Text with the entry count and an embedded ZIP resource with a base64 `blob` |
| `memory_import` | `zip_base64`, `trust_owner?=false`, `overwrite?=false` | `created`, `updated`, `unchanged`, `conflict`, `skipped`, and `problems` |
| `memory_backup_status` | `{}` | Git backup settings, last attempt, last success, and pending changes |
| `memory_backup_configure` | `remote?`, `branch?`, `author_name?`, `author_email?`, `enabled?` | Backup status and optional `link` and `link_expires_at` |
| `memory_backup_now` | `{}` | Backup status after scheduling the backup |
| `memory_backup_restore` | `ref?`, `trust_owner?=false`, `overwrite?=false` | Same result fields as `memory_import` |

Send up to 50 items per `memory_sync` call. Each item has `source_key` and optional `title`, `body`, `scope`, `namespace`, `tags`, and `deleted`.
Keep each `source_key` stable across calls. Use one of these `source` values.

```text
agents-md claude-md claude-code-auto-memory claude-memory chatgpt-memory
codex-memory gemini-memory grok-memory muse-memory capy-drive other
```

Use the owner's sign-in to change the sync setting or use archive and Git backup tools. Export uses a `swb://memory/export/` resource URI and an `application/zip` media type.
A credential claim link opens a page for the owner to save a secret.
Backup status contains these fields.

```text
enabled remote branch author_name author_email last_success_at
last_attempt_at last_commit last_error pending_changes next_retry_at
git_available credential_saved credential_claimed_at
```

## MCP Events

MCP Events sends a webhook when an eligible message arrives in a mailbox. A webhook is an HTTP request that SwB sends to a receiver.
Look for `capabilities.events` in `initialize` or `server/discover`. The `server/discover` result also advertises `capabilities.extensions["io.modelcontextprotocol/events"]`.
Call `events/list` with empty `params` to check access for the current credential. Read the `events` array.
The descriptor for `switchboard.message.created` has `name`, `description`, `delivery`, `inputSchema`, and `payloadSchema`.
OAuth, configured keys, and paired keys can subscribe for their own mailbox when their grants allow it. An unrestricted owner credential can subscribe for another known mailbox.

Send these JSON-RPC `params` with `events/subscribe`.

```json
{
  "name": "switchboard.message.created",
  "arguments": {"mailbox_id": "example-agent"},
  "delivery": {
    "mode": "webhook",
    "url": "https://app.example.com/swb/events"
  },
  "ttlMs": 86400000,
  "cursor": "0"
}
```

Use a public HTTPS receiver. SwB uses the `v1a` signature by default.
On first verification, SwB sends signed JSON with `type="verification"` and `challenge`. Verify it with the public keys described below.
Return HTTP `2xx` and JSON `{"challenge":"<received_challenge>"}`. SwB can reuse verification for the same client and URL for one day.

`events/subscribe` returns `id`, `refreshBefore`, `cursor`, and `truncated`. The `cursor` can be `null`.
A repeat subscription returns the same `id` and adds `deliveryStatus`. It contains `active`, `lastDeliveryAt`, and `lastError`, plus `failedSince` after a failure.
The default life is one day. The maximum is seven days. Repeat the subscription before `refreshBefore`.
Omit `cursor` for future events. Use `"0"` to start replay from the beginning. Use a message ID or numeric string to replay later messages.
SwB queues up to 200 replay entries per call. When `truncated` is `true`, pass the returned `cursor` in the next call.
Send `events/unsubscribe` with `{"id":"<subscription_id>"}`. The result is `{}`.
You can also use the same `name`, `arguments`, `delivery.mode`, and `delivery.url` to select the subscription.

| JSON-RPC error code | Meaning |
| --- | --- |
| `-32602` | Invalid parameters |
| `-32015` | `CallbackEndpointError` with `data.reason` and an HTTP `data.status` for HTTP errors |
| `-32023` | `NotFound` for an unknown event name |
| `-32024` | `Forbidden` for a credential or mailbox outside the caller's access |
| `-32026` | `Unsupported` for a delivery mode other than `webhook` |

SwB posts JSON with these fields for a message event.

```json
{
  "eventId": "swb_evt_0123456789abcdef01234567",
  "name": "switchboard.message.created",
  "timestamp": "2026-01-01T00:00:00Z",
  "cursor": "msg_42",
  "data": {
    "mailbox_id": "example-agent",
    "message_id": "msg_42",
    "conversation": "h_example",
    "kind": "message"
  }
}
```

The `X-MCP-Subscription-Id` header identifies the subscription. Treat the webhook as a wake signal. Read `webhook-id` from its headers.
Call `event_get` on the app's signed-in MCP connection to read the trusted event. Use `get_message` with `data.message_id` from that result to read the inbox item.
SwB keeps the same `eventId` on retries. Use it to recognize repeat deliveries.
Return HTTP `2xx` after accepting the event. HTTP `410` stops the subscription.
SwB retries timeouts, connection failures, HTTP `408`, `429`, and `5xx` after 15, 60, 240, and 540 seconds.

## Standard Webhooks

The Webhooks block accepts inbound events and sends messages to outbound receivers. These hooks are separate from MCP Events subscriptions.
Find the block's tool names with `tools/list`. The default names use the `webhook_` prefix.

| Tool | Arguments | Result |
| --- | --- | --- |
| `webhook_create` | `name`, `direction?="in"`, `url?`, `signing?`, `verify?`, `to?`, `project?`, `header?`, `prefix?`, `encoding?`, `tolerance_s?`, `fields?`, `template?`, `event_field?`, `allow_private?`, `senders?` | Hook details and setup steps |
| `webhook_list` | `include_revoked?=false` | `webhooks` |
| `webhook_rotate` | `name`, `grace_s?=0`, `allow_private?`, `senders?` | Hook details and rotation steps |
| `webhook_revoke` | `name` | `ok`, `name`, `revoked` |
| `webhook_test` | `name` | Test result with `ok` and `status` |

The hook details give `id`, `name`, `direction`, `verify`, and `secret` state. They also give event counts and times.
Inbound details give `url`, `to`, `project`, and `last_dispatch`. Outbound details give `address`, `allow_private`, and `senders`.

For a Standard Webhooks input, use `direction="in"`, `verify="standard"`, and `to` for the target. `verify="svix"` is an alias.
Use the claim link for the sender's credential. POST JSON to the returned `/hooks/<id>` URL with the signing headers.
HTTP `200` with `{"ok":true}` confirms acceptance for dispatch. A repeat delivery returns HTTP `200` with `{"ok":true,"duplicate":true}`.
HTTP `401` reports a signature failure. HTTP `400` reports an invalid request body.
The default timestamp tolerance is 300 seconds. Set `tolerance_s` from 1 to 3600 seconds to change it.

For output, use `direction="out"` and set `url` to the receiver address. Send a message to the returned `address` with `send`.
The default address format is `webhook:out:<name>`.
The JSON request contains `id`, `type="swb.message"`, `timestamp`, and `data`. The data contains `subject`, `text`, `from`, `trust`, `project`, and `conversation`.
The block delivery result includes `ok`, `delivered`, `status`, `webhook`, and `id`.

### Read a delivery from SwB

Treat webhooks as wake signals. On your signed-in MCP connection, call `event_get` with `webhook_id` for the payload held by SwB.
The owner and the agent assigned to the delivery can read it. An owner-level caller can read Captain sink deliveries.
Read the returned `payload`. If `expired` is true, SwB retains the digest and delivery details.
Use `event_verify` with `webhook_id` and either `body_sha256` in hexadecimal or the original UTF-8 `body` to check the received content.
The result contains `authentic`, `fresh`, `kind`, and `sent_at`. Require `authentic` and `fresh` to be true.
This path works for receivers that keep their state only in SwB.

### Verify a delivery with public keys

Use this path for receivers that accept HTTPS deliveries and use a public verification endpoint. SwB sends these headers.

```http
webhook-id: <delivery_id>
webhook-timestamp: <unix_seconds>
webhook-key-id: <kid>
webhook-signature: v1a,<standard_base64_ed25519_signature>
```

Fetch `/.well-known/swb-webhook-keys` from the configured SwB instance over HTTPS. Cache its public keys by `kid` for up to five minutes.
Refetch the keys when `webhook-key-id` is unknown. Match it to a key in `keys`. Use the `x` field as the raw Ed25519 public key in base64url.
Use a previous key only through its `not_after` time. SwB publishes a previous key for seven days by default.

Require the timestamp to be within five minutes of the receiver's clock. Verify the Ed25519 signature against the original body bytes.

```text
signed_bytes = UTF8(webhook-id + "." + webhook-timestamp + ".") + raw_body
```

Use `webhook-id` to recognize repeated deliveries if your receiver stores state.

### HMAC compatibility

Use HMAC `v1` only if a third-party receiver requires it. Set `signing="v1"` in `webhook_create` or in the `delivery` object for `events/subscribe`. Use the authenticated setup result or `secrets_get` for an assigned credential.
Verify HMAC-SHA256 over the same signed bytes. Decode the signature after `v1,` from standard base64 and compare it in constant time.
For a `whsec_` value, decode the base64 bytes after the prefix.
The SwB inbound block accepts `svix-id`, `svix-timestamp`, and `svix-signature` as alternate headers.
