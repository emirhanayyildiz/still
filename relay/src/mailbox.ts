import { DurableObject } from "cloudflare:workers";

import { bearerToken, randomToken, sameDigest, sha256Hex } from "./auth";

const MAX_BLOB_BYTES = 1_048_576;
const MAX_PENDING_UP = 2_000;
const DEFAULT_PAGE = 10;
const MAX_PAGE = 50;
// Blob bytes per page. A page is held in memory several times over (rows, base64, JSON), and
// the Durable Object has 128 MB.
const PAGE_BYTE_BUDGET = 8 * 1_048_576;
const DAY_MS = 86_400_000;
const BLOB_TTL_MS = 30 * DAY_MS;
const RATE_WINDOW_MS = 60_000;
const RATE_MAX_REQUESTS = 600;
const MAX_CMD_BYTES = 65_536;
const MAX_PENDING_CMD = 100;
const CMD_TTL_MS = 10 * 60_000;

type DownRow = { data: ArrayBuffer; etag: string };

const status = (code: number, message?: string) => new Response(message, { status: code });
const notFound = () => status(404);
const unauthorized = () => status(401);

/**
 * One mailbox: the hash of its token, the phone's pending uploads and the laptop's latest
 * `ack` and `snapshot`. Blobs are end-to-end encrypted and never inspected here.
 * The laptop listens on a hibernatable WebSocket for notices of new uploads.
 *
 * Tables exist only between enrolment and deletion, so requests for unknown ids store nothing.
 */
export class Mailbox extends DurableObject<Cloudflare.Env> {
  // Held in memory only: eviction resets it, and eviction only happens to an idle mailbox.
  private windowStart = 0;
  private windowRequests = 0;

  /** Creates the mailbox and returns its access token, or null if it already exists. */
  async enroll(): Promise<string | null> {
    const token = randomToken();
    const hash = await sha256Hex(token);
    // No await between this check and the writes, so two enrolments can't both succeed.
    if (this.tokenHash() !== null) return null;
    const sql = this.ctx.storage.sql;
    sql.exec("CREATE TABLE meta (token_hash TEXT NOT NULL, created_ms INT NOT NULL)");
    sql.exec("CREATE TABLE up (seq INTEGER PRIMARY KEY, data BLOB NOT NULL, created_ms INT NOT NULL)");
    sql.exec(
      "CREATE TABLE down (name TEXT PRIMARY KEY, data BLOB NOT NULL, etag TEXT NOT NULL, updated_ms INT NOT NULL)",
    );
    sql.exec("INSERT INTO meta (token_hash, created_ms) VALUES (?, ?)", hash, Date.now());
    return token;
  }

  async fetch(request: Request): Promise<Response> {
    const token = bearerToken(request);
    if (token === null) return unauthorized();
    const presented = await sha256Hex(token);
    if (!this.authorized(presented)) return unauthorized();
    const retryAfter = this.countRequest();
    if (retryAfter !== null) {
      return new Response("rate limited", {
        status: 429,
        headers: { "Retry-After": String(retryAfter) },
      });
    }

    const url = new URL(request.url);
    const path = url.pathname.replace(/^\/v1\/m\/[^/]+/, "");
    const method = request.method;

    if (path === "") return method === "DELETE" ? this.destroy() : notFound();
    if (path === "/up") return method === "GET" ? this.listUp(url.searchParams) : notFound();
    if (path === "/ws") return method === "GET" ? this.openSocket(request) : notFound();
    if (path === "/refresh") return method === "POST" ? this.refresh() : notFound();
    if (path === "/cmd") return method === "GET" ? this.listCmd(url.searchParams) : notFound();

    const cmd = path.match(/^\/cmd\/([1-9]\d*)$/);
    if (cmd) {
      const seq = Number(cmd[1]);
      if (!Number.isSafeInteger(seq)) return notFound();
      if (method === "PUT") return this.putCmd(seq, request, presented);
      if (method === "DELETE") return this.deleteCmd(seq);
      return notFound();
    }

    const up = path.match(/^\/up\/([1-9]\d*)$/);
    if (up) {
      const seq = Number(up[1]);
      if (!Number.isSafeInteger(seq)) return notFound();
      if (method === "PUT") return this.putUp(seq, request, presented);
      if (method === "DELETE") return this.deleteUp(seq);
      return notFound();
    }

    const down = path.match(/^\/down\/(ack|snapshot)$/);
    if (down) {
      if (method === "PUT") return this.putDown(down[1], request, presented);
      if (method === "GET") return this.getDown(down[1], request);
    }
    return notFound();
  }

  // The socket only carries notices to the client, so whatever it sends is ignored. The
  // runtime answers pings itself, without waking a hibernated mailbox.
  webSocketMessage(): void {}

  // A client's close has to be answered here, or it waits until its close timeout.
  webSocketClose(socket: WebSocket): void {
    // Always 1000: some codes a close can arrive with (such as 1005) may not be sent back.
    socket.close(1000);
  }

  /** Daily expiry. Reschedules itself only while something is still stored. */
  async alarm(): Promise<void> {
    if (this.tokenHash() === null) return;
    const sql = this.ctx.storage.sql;
    const cutoff = Date.now() - BLOB_TTL_MS;
    sql.exec("DELETE FROM up WHERE created_ms < ?", cutoff);
    sql.exec("DELETE FROM down WHERE updated_ms < ?", cutoff);
    this.ensureCmdTable();
    sql.exec("DELETE FROM cmd WHERE created_ms < ?", Date.now() - CMD_TTL_MS);
    const left = sql
      .exec("SELECT 1 FROM up UNION ALL SELECT 1 FROM down UNION ALL SELECT 1 FROM cmd LIMIT 1")
      .toArray();
    if (left.length > 0) await this.ctx.storage.setAlarm(Date.now() + DAY_MS);
  }

  private tokenHash(): string | null {
    const sql = this.ctx.storage.sql;
    const tables = sql.exec("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'meta'");
    if (tables.toArray().length === 0) return null;
    const [row] = sql.exec<{ token_hash: string }>("SELECT token_hash FROM meta").toArray();
    return row?.token_hash ?? null;
  }

  private authorized(presentedHash: string): boolean {
    const stored = this.tokenHash();
    return stored !== null && sameDigest(stored, presentedHash);
  }

  /** Counts a request; returns the seconds to wait if it is over the limit. */
  private countRequest(): number | null {
    const now = Date.now();
    if (now - this.windowStart >= RATE_WINDOW_MS) {
      this.windowStart = now;
      this.windowRequests = 0;
    }
    if (++this.windowRequests <= RATE_MAX_REQUESTS) return null;
    return Math.ceil((this.windowStart + RATE_WINDOW_MS - now) / 1000);
  }

  private async destroy(): Promise<Response> {
    await this.ctx.storage.deleteAlarm();
    await this.ctx.storage.deleteAll();
    // Sockets are authorised only when they open, so the deleted token's ones must go now.
    this.closeSockets(1008, "mailbox deleted");
    return status(204);
  }

  private openSocket(request: Request): Response {
    if (request.headers.get("Upgrade")?.toLowerCase() !== "websocket") {
      return status(426, "expected a websocket upgrade");
    }
    const [client, server] = Object.values(new WebSocketPair());
    // Accepted through the Durable Object so that it can hibernate while the socket is idle.
    this.ctx.acceptWebSocket(server);
    return new Response(null, { status: 101, webSocket: client });
  }

  private refresh(): Response {
    this.notify({ t: "refresh" });
    return status(202);
  }

  /** Sends a notice to every connected socket; returns how many took it. Best effort: clients also poll. */
  private notify(notice: { t: "up" | "cmd"; seq: number } | { t: "refresh" }): number {
    const message = JSON.stringify(notice);
    let sent = 0;
    for (const socket of this.ctx.getWebSockets()) {
      try {
        socket.send(message);
        sent++;
      } catch (error) {
        // A dead socket must not fail the upload that caused the notice.
        console.warn("notice not sent", error);
      }
    }
    return sent;
  }

  /** Commands came after the first mailboxes were enrolled, so their table is made on first use. */
  ensureCmdTable(): void {
    this.ctx.storage.sql.exec(
      "CREATE TABLE IF NOT EXISTS cmd (seq INTEGER PRIMARY KEY, data BLOB NOT NULL, created_ms INT NOT NULL)",
    );
  }

  private listCmd(params: URLSearchParams): Response {
    const after = params.get("after") ?? "0";
    if (!/^\d+$/.test(after)) return status(400, "bad after");
    this.ensureCmdTable();
    const items = this.ctx.storage.sql
      .exec<{ seq: number; data: ArrayBuffer }>(
        "SELECT seq, data FROM cmd WHERE seq > ? AND created_ms >= ? ORDER BY seq",
        Number(after),
        Date.now() - CMD_TTL_MS,
      )
      .toArray()
      .map(({ seq, data }) => ({ seq, data: toBase64(data) }));
    return Response.json({ items });
  }

  /** A command from the phone; the answer says how many laptop sockets heard about it. */
  private async putCmd(seq: number, request: Request, presented: string): Promise<Response> {
    const data = await request.arrayBuffer();
    if (data.byteLength > MAX_CMD_BYTES) return status(413, "command too large");
    if (!this.authorized(presented)) return unauthorized();
    this.ensureCmdTable();
    const sql = this.ctx.storage.sql;
    sql.exec("DELETE FROM cmd WHERE created_ms < ?", Date.now() - CMD_TTL_MS);
    if (sql.exec("SELECT 1 FROM cmd WHERE seq = ?", seq).toArray().length > 0) return status(200);
    const { pending } = sql.exec<{ pending: number }>("SELECT COUNT(*) AS pending FROM cmd").one();
    if (pending >= MAX_PENDING_CMD) return status(429, "too many waiting commands");
    sql.exec("INSERT INTO cmd (seq, data, created_ms) VALUES (?, ?, ?)", seq, data, Date.now());
    await this.scheduleExpiry();
    const listeners = this.notify({ t: "cmd", seq });
    return Response.json({ listeners }, { status: 201 });
  }

  private deleteCmd(seq: number): Response {
    this.ensureCmdTable();
    this.ctx.storage.sql.exec("DELETE FROM cmd WHERE seq = ?", seq);
    return status(204);
  }

  private closeSockets(code: number, reason: string): void {
    for (const socket of this.ctx.getWebSockets()) {
      try {
        socket.close(code, reason);
      } catch (error) {
        // One broken socket must not keep the others open.
        console.warn("socket not closed", error);
      }
    }
  }

  private listUp(params: URLSearchParams): Response {
    const after = params.get("after") ?? "0";
    const limit = params.get("limit") ?? String(DEFAULT_PAGE);
    if (!/^\d+$/.test(after) || !/^\d+$/.test(limit) || Number(limit) < 1) {
      return status(400, "bad after or limit");
    }
    const page = Math.min(Number(limit), MAX_PAGE);
    const sql = this.ctx.storage.sql;
    // Sizes first, so only the blobs that will be sent are loaded. One extra row tells us
    // whether there is more.
    const sizes = sql
      .exec<{ size: number }>(
        "SELECT length(data) AS size FROM up WHERE seq > ? ORDER BY seq LIMIT ?",
        Number(after),
        page + 1,
      )
      .toArray()
      .map((row) => row.size);
    const count = pageLength(sizes, page);
    const items = sql
      .exec<{ seq: number; data: ArrayBuffer }>(
        "SELECT seq, data FROM up WHERE seq > ? ORDER BY seq LIMIT ?",
        Number(after),
        count,
      )
      .toArray()
      .map(({ seq, data }) => ({ seq, data: toBase64(data) }));
    return Response.json({ items, more: sizes.length > count });
  }

  private async putUp(seq: number, request: Request, presented: string): Promise<Response> {
    const data = await request.arrayBuffer();
    if (data.byteLength > MAX_BLOB_BYTES) return status(413, "blob too large");
    // The mailbox may have been deleted while the body was arriving.
    if (!this.authorized(presented)) return unauthorized();
    const sql = this.ctx.storage.sql;
    if (sql.exec("SELECT 1 FROM up WHERE seq = ?", seq).toArray().length > 0) return status(200);
    const { pending } = sql.exec<{ pending: number }>("SELECT COUNT(*) AS pending FROM up").one();
    if (pending >= MAX_PENDING_UP) return status(429, "too many pending blobs");
    sql.exec("INSERT INTO up (seq, data, created_ms) VALUES (?, ?, ?)", seq, data, Date.now());
    await this.scheduleExpiry();
    this.notify({ t: "up", seq });
    return status(201);
  }

  private deleteUp(seq: number): Response {
    this.ctx.storage.sql.exec("DELETE FROM up WHERE seq = ?", seq);
    return status(204);
  }

  private async putDown(name: string, request: Request, presented: string): Promise<Response> {
    const data = await request.arrayBuffer();
    if (data.byteLength > MAX_BLOB_BYTES) return status(413, "blob too large");
    const etag = (await sha256Hex(data)).slice(0, 32);
    if (!this.authorized(presented)) return unauthorized();
    this.ctx.storage.sql.exec(
      "INSERT OR REPLACE INTO down (name, data, etag, updated_ms) VALUES (?, ?, ?, ?)",
      name,
      data,
      etag,
      Date.now(),
    );
    await this.scheduleExpiry();
    return new Response(null, { status: 200, headers: { ETag: `"${etag}"` } });
  }

  private getDown(name: string, request: Request): Response {
    const [row] = this.ctx.storage.sql
      .exec<DownRow>("SELECT data, etag FROM down WHERE name = ?", name)
      .toArray();
    if (!row) return notFound();
    const etag = `"${row.etag}"`;
    if (matchesEtag(request.headers.get("If-None-Match"), etag)) {
      return new Response(null, { status: 304, headers: { ETag: etag } });
    }
    return new Response(row.data, {
      headers: { ETag: etag, "Content-Type": "application/octet-stream" },
    });
  }

  private async scheduleExpiry(): Promise<void> {
    if ((await this.ctx.storage.getAlarm()) === null) {
      await this.ctx.storage.setAlarm(Date.now() + DAY_MS);
    }
  }
}

/** How many blobs go in a page: at most `limit` and within the byte budget, but at least one. */
function pageLength(sizes: number[], limit: number): number {
  let count = 0;
  let bytes = 0;
  for (const size of sizes.slice(0, limit)) {
    bytes += size;
    if (count > 0 && bytes > PAGE_BYTE_BUDGET) break;
    count++;
  }
  return count;
}

/** If-None-Match uses weak comparison, so a `W/` prefix added along the way still matches. */
function matchesEtag(header: string | null, etag: string): boolean {
  return header !== null && header.split(",").some((tag) => tag.trim().replace(/^W\//, "") === etag);
}

function toBase64(data: ArrayBuffer): string {
  const bytes = new Uint8Array(data);
  let binary = "";
  // In chunks: spreading a 1 MB array into one call would overflow the stack.
  for (let i = 0; i < bytes.length; i += 0x8000) {
    binary += String.fromCharCode(...bytes.subarray(i, i + 0x8000));
  }
  return btoa(binary);
}
