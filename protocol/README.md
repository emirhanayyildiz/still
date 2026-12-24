# timetrack relay protocol

The contract between the phone app, the relay (`relay/`) and the laptop client
(`src/timetrack/relay/`).

## Wire format

- **Blob framing:** `0x01 || nonce(12 bytes) || ChaCha20-Poly1305(key, nonce, plaintext, aad)` (ciphertext includes the 16-byte tag).
- **AAD** (UTF-8): `"{mailbox_id}|up|{seq}"`, `"{mailbox_id}|cmd|{seq}"`, `"{mailbox_id}|down|ack"`, `"{mailbox_id}|down|snapshot"`.
- **Plaintext:** always gzip-compressed bytes.
- **Upload payload** (gunzipped, UTF-8 text): line 1 is header JSON `{"v":1,"device":"SM-S928B","now_ms":<int>,"installed":{"<pkg>":<first_install_ms>|null}}`; following lines are event lines `time=<ms> type=<TYPE> package=<pkg>[ class=<cls>][ instanceId=<id>]`. `now_ms` is how far the events are complete: the laptop counts an app still open after the last event up to `now_ms`. Only the batch holding the newest events may send the collection time; an earlier piece of a split backlog sends the time of its own last event.
- **Command payload** (phone → laptop, gzip JSON): `{"v":1,"cmd":"<name>","args":{...},"sent_ms":<int>}`; `seq` is
  the phone's clock in ms. Names: `screen_off`, `screen_on`, `lock`, `sleep`, `media` (`args.action`:
  `play_pause|next|previous`), `volume` (`args.action`: `up|down|mute`), `send` (`args.text`, ≤ 10,000 chars),
  `clip_get`, and four that only write the laptop's database (no program runs for them except a
  notification): `focus_start` (`args.minutes`: int 5–180; starts or restarts a focus session, notifies
  "Focus: N min, started from your phone"), `focus_stop` (`args` `{}`; ends it early, the collector then sends
  its summary), `later_add` (`args.text`: 1–10,000 chars; saved to the `later` list, notifies "Saved for
  later" with a preview), `later_done` (`args.id`: int; marks that item done). Ints must be JSON integers
  (`true`, `25.0` and `"25"` are refused). Bad args are refused like an unknown command.
  The laptop runs a command only if its seq is above the last one it ran and `sent_ms` is under
  120 s old, then republishes the snapshot.
- **Ack payload:** JSON `{"through_seq": <int>}`.
- **Snapshot payload (schema 1):**
  ```json
  {"schema": 1, "generated_at": 0, "laptop_last_active": 0, "phone_last_sync": 0, "phone_covered_until": 0,
   "today": {"date": "2026-12-05", "total_s": 0, "by_device": {"laptop": 0, "phone": 0}, "short_form_s": 0,
             "top": [{"label": "", "device": "", "category": "", "seconds": 0, "opens": 0, "longest_s": 0}],
             "categories": [{"category": "", "seconds": 0}],
             "productive_s": 0, "distracting_s": 0, "unlocks": 0},
   "days": [{"date": "2026-12-05", "device": "phone", "category": "", "seconds": 0}],
   "labels": {"com.instagram.android": {"label": "Instagram", "category": ""}},
   "cards": [{"kind": "warn", "title": "", "text": ""}],
   "now": {"label": "", "category": "", "since": 0},
   "installs": [{"label": "Instagram", "kind": "uninstall", "at": 0}],
   "phone_apps": [{"package": "com.instagram.android", "label": "Instagram", "score": -2}],
   "day_start_hour": 4,
   "limits": {"distracting_s": 3600},
   "daily": [{"date": "2026-12-05", "total_s": 0, "distracting_s": 0, "unlocks": 0, "opens": 0}],
   "focus": {"started": 0, "until": 0, "active": true, "productive_s": 0, "distracted_s": 0, "slips": 0},
   "work": {"last_productive": {"label": "VS Code", "at": 0}, "streak_s": 0, "productive_today_s": 0},
   "later": {"waiting": 3, "items": [{"id": 7, "text": "https://…", "added": 0}]},
   "laptop": {"battery": 0, "charging": false, "awake_since": 0, "screen": "on", "locked_at": null,
              "media": {"title": "", "artist": "", "playing": false}, "clipboard": {"text": "", "at": 0},
              "last_cmd": {"cmd": "", "ok": true, "at": 0}}}
  ```
  `productive_s`/`distracting_s` sum category score > 0 / < 0; an **open** is a run of one label on one device
  (gaps ≤ 30 s, no other app in between) and `longest_s` the longest run's time; `installs` are the last 30 days,
  newest first, ≤ 5; `phone_apps` is every phone package with a session in the 30-day window, sorted by
  package, with its category score (int -2..2, uncategorized 0) so the phone can score its own live numbers;
  `day_start_hour` is when the logical day in `today.date` starts (local hour); `limits.distracting_s` is the
  daily distracting-time line (`phone.daily_distracting_limit_min`, default 60 min; `null` = off; a snapshot
  without `limits` means the default); `daily` lists each of the last 14 logical days, oldest first (zeros
  included), with total and distracting time, phone unlocks and phone opens.
  `focus` is the running focus session, or the last one if it ended under 12 h ago, else `null`; `until` is
  the planned end, or the stop time for a session stopped early (`active` false); `productive_s` /
  `distracted_s` are laptop seconds with score > 0 / < 0 between `started` and min(now, `until`), and `slips`
  counts switches into a distracting laptop app in that time (staying in one app across title changes is one
  slip; AFK or a non-distracting app in between ends it). `work.last_productive` is the newest non-AFK laptop
  session with score > 0 (its label and end time; `null` if none in 30 days); `streak_s` is the time in the
  current run of productive laptop sessions with gaps ≤ 5 min (other apps in a gap don't break it), 0 unless
  the run ended ≤ 5 min ago; `productive_today_s` equals `today.productive_s` (laptop + phone, logical day).
  `later.waiting` counts undone items and `later.items` holds the newest 20 of them, newest first, `text` cut
  to 500 chars.
  These fields were added within schema 1: readers treat them as optional.
  In `laptop`, any value may be `null`; `screen` and `locked_at` are what the phone last asked for, not read
  back; `clipboard` appears only for 2 minutes after a `clip_get`.
  All timestamps are epoch **milliseconds** (int) or `null`; `now` may be `null`; `top` ≤ 15 entries; `days` covers the last 30 logical days.
- **Pairing URI:** `"tt1:" + base64url_nopad(JSON {"relay_url","mailbox_id","token","key"})`; `mailbox_id` = 32 lowercase hex chars; `token` = 43-char base64url (32 random bytes); `key` = base64url_nopad(32 random bytes).
- **Relay HTTP API** (all `Authorization: Bearer <token>` except enroll):

  | Request | Response |
  |---|---|
  | `POST /v1/mailboxes` with `Authorization: Bearer <ENROLL_KEY>`, body `{"mailbox_id"}` | `201 {"token"}`; `409` if it exists; `401` bad enroll key |
  | `DELETE /v1/m/{id}` | `204` (all data gone, token invalid) |
  | `PUT /v1/m/{id}/up/{seq}` body = blob | `201` new, `200` same seq already present (idempotent, body ignored), `413` > 1 MB, `429` ≥ 2,000 pending or rate-limited |
  | `GET /v1/m/{id}/up?after={seq}&limit={n}` | `200 {"items":[{"seq":n,"data":"<base64>"}],"more":bool}`, oldest first, default limit 10, max 50 |
  | `DELETE /v1/m/{id}/up/{seq}` | `204` (that seq only) |
  | `PUT /v1/m/{id}/down/{ack\|snapshot}` body = blob | `200`, `ETag: "<hex>"` |
  | `GET /v1/m/{id}/down/{ack\|snapshot}` (`If-None-Match` honoured) | `200` blob + `ETag`, `304`, or `404` if never written |
  | `POST /v1/m/{id}/refresh` | `202`; sends `{"t":"refresh"}` to connected sockets |
  | `GET /v1/m/{id}/ws` with `Upgrade: websocket` | `101`; server sends `{"t":"up","seq":n}` on each new up-blob and `{"t":"cmd","seq":n}` on each new command |
  | `PUT /v1/m/{id}/cmd/{seq}` body = blob | `201 {"listeners":n}` (sockets told; `0` = laptop offline), `200` same seq already there, `413` > 64 KB, `429` ≥ 100 waiting |
  | `GET /v1/m/{id}/cmd?after={seq}` | `200 {"items":[{"seq":n,"data":"<base64>"}]}`, oldest first; commands older than 10 min are gone |
  | `DELETE /v1/m/{id}/cmd/{seq}` | `204` |
  | bad/missing token on any `/v1/m/` route | `401` |

  A `GET .../up` page may be shorter than `limit` (it holds about 8 MB of blobs at most), so clients
  follow `more`. A `429` (pending queue full, or rate limited, which sends `Retry-After`) is retryable.

  Socket messages are JSON text and flow from relay to client only. Notices are not queued for a
  client that is away, so it lists `up` after (re)connecting. Deleting the mailbox closes its sockets
  with code `1008`. A `GET .../ws` without the upgrade header is `426`.

## Test vectors

`vectors.json` is shared by every implementation of the framing. Regenerate it with
`uv run python protocol/gen_vectors.py`; the output is deterministic.

```json
{"cases": [{"name": "", "key_b64u": "", "nonce_hex": "", "aad": "", "plaintext_hex": "", "blob_hex": ""}]}
```

For each case, sealing `plaintext_hex` with the key, nonce and AAD must produce exactly
`blob_hex` (the framed blob), and opening `blob_hex` must return the plaintext.

- `key_b64u` is base64url without padding; `*_hex` fields are lowercase hex.
- The AAD is the UTF-8 bytes of `aad`. One case, `rfc8439-2.8.2` (the AEAD example from
  RFC 8439 section 2.8.2, framed with `0x01`), has a binary AAD that is not valid UTF-8, so it
  carries `aad_hex` (the raw AAD bytes in hex) **instead of** `aad`. Readers must accept both.
- `plaintext_hex` is fed to the cipher as is. The vectors cover framing and encryption only,
  not gzip, because compressed bytes may legitimately differ between gzip implementations.
