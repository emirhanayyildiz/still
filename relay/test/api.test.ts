import { runDurableObjectAlarm, runInDurableObject } from "cloudflare:test";
import { env, exports } from "cloudflare:workers";
import { describe, expect, it } from "vitest";

const ENROLL_KEY = "test-enroll-key"; // matches miniflare.bindings in vitest.config.ts
const MB = 1_048_576;
const DAY_MS = 86_400_000;

type CallOptions = { token?: string; body?: BodyInit; headers?: Record<string, string> };
type UpPage = { items: { seq: number; data: string }[]; more: boolean };
type Box = Awaited<ReturnType<typeof mailbox>>;

function hex(bytes: Uint8Array): string {
  return Array.from(bytes, (b) => b.toString(16).padStart(2, "0")).join("");
}

async function sha256Hex(text: string): Promise<string> {
  const digest = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(text));
  return hex(new Uint8Array(digest));
}

// Storage is shared by every test in this file, so each test uses fresh mailbox ids.
const newId = () => hex(crypto.getRandomValues(new Uint8Array(16)));

function call(method: string, path: string, opts: CallOptions = {}): Promise<Response> {
  const headers: Record<string, string> = { ...opts.headers };
  if (opts.token !== undefined) headers.Authorization = `Bearer ${opts.token}`;
  return exports.default.fetch(`https://relay.test${path}`, { method, headers, body: opts.body });
}

function enroll(id: string, key: string = ENROLL_KEY): Promise<Response> {
  return call("POST", "/v1/mailboxes", { token: key, body: JSON.stringify({ mailbox_id: id }) });
}

const stubFor = (id: string) => env.MAILBOX.get(env.MAILBOX.idFromName(id));

async function mailbox() {
  const id = newId();
  const res = await enroll(id);
  expect(res.status).toBe(201);
  const { token } = await res.json<{ token: string }>();
  const req = (method: string, sub = "", opts: CallOptions = {}) =>
    call(method, `/v1/m/${id}${sub}`, { token, ...opts });
  return { id, token, req, stub: stubFor(id) };
}

async function listUp(box: Box, query = ""): Promise<UpPage> {
  const res = await box.req("GET", `/up${query}`);
  expect(res.status).toBe(200);
  return res.json<UpPage>();
}

/** Blobs come back as application/octet-stream, so read them as bytes. */
const blobText = async (res: Response) => new TextDecoder().decode(await res.arrayBuffer());
const seqs = (page: UpPage) => page.items.map((item) => item.seq);
const range = (from: number, to: number) => Array.from({ length: to - from + 1 }, (_, i) => from + i);

/** Writes rows straight into storage, so bulk setup doesn't use up the rate limit. */
function insertBlobs(box: Box, count: number): Promise<void> {
  return runInDurableObject(box.stub, (_, state) => {
    for (let seq = 1; seq <= count; seq++) {
      state.storage.sql.exec(
        "INSERT INTO up (seq, data, created_ms) VALUES (?, ?, ?)",
        seq,
        new Uint8Array([1]),
        Date.now(),
      );
    }
  });
}

describe("enrolment", () => {
  it("enroll requires ENROLL_KEY", async () => {
    const id = newId();
    expect((await enroll(id, "wrong-key")).status).toBe(401);
    expect((await call("POST", "/v1/mailboxes", { body: "{}" })).status).toBe(401);

    const created = await enroll(id);
    expect(created.status).toBe(201);
    const { token } = await created.json<{ token: string }>();
    expect(token).toMatch(/^[A-Za-z0-9_-]{43}$/);

    expect((await enroll(id)).status).toBe(409);
  });

  it("rejects a malformed body or mailbox id", async () => {
    const post = (body: string) => call("POST", "/v1/mailboxes", { token: ENROLL_KEY, body });
    expect((await post("not json")).status).toBe(400);
    expect((await post("null")).status).toBe(404);
    expect((await post(JSON.stringify({ mailbox_id: "ABC" }))).status).toBe(404);
  });

  it("stores only the SHA-256 hex of the token", async () => {
    const box = await mailbox();
    const rows = await runInDurableObject(box.stub, (_, state) =>
      state.storage.sql.exec("SELECT token_hash FROM meta").toArray(),
    );
    expect(rows).toEqual([{ token_hash: await sha256Hex(box.token) }]);
  });
});

describe("auth and routing", () => {
  it("routes reject bad token", async () => {
    const box = await mailbox();
    const other = await mailbox();
    const up = `/v1/m/${box.id}/up`;
    expect((await call("GET", up)).status).toBe(401);
    expect((await call("GET", up, { token: "nope" })).status).toBe(401);
    expect((await call("GET", up, { token: other.token })).status).toBe(401);
    expect((await call("GET", up, { token: ENROLL_KEY })).status).toBe(401);
    expect((await call("PUT", `${up}/1`, { token: "nope", body: "x" })).status).toBe(401);
    expect((await call("DELETE", `/v1/m/${box.id}`, { token: "nope" })).status).toBe(401);
    expect((await call("GET", `/v1/m/${box.id}/cmd/x`)).status).toBe(401);
    expect(seqs(await listUp(box))).toEqual([]);
  });

  it("an unknown mailbox is 401 and gets no storage", async () => {
    const id = newId();
    expect((await call("GET", `/v1/m/${id}/up`, { token: "nope" })).status).toBe(401);
    const tables = await runInDurableObject(stubFor(id), (_, state) =>
      state.storage.sql
        .exec("SELECT name FROM sqlite_master WHERE name IN ('meta', 'up', 'down')")
        .toArray(),
    );
    expect(tables).toEqual([]);
  });

  it("non-hex mailbox id is 404", async () => {
    for (const bad of ["xyz", "A".repeat(32), "g".repeat(32), "a".repeat(31), "a".repeat(33)]) {
      expect((await call("GET", `/v1/m/${bad}/up`, { token: "t" })).status).toBe(404);
    }
    expect((await call("GET", "/")).status).toBe(404);
  });

  it("cmd names must be seqs", async () => {
    const box = await mailbox();
    expect((await box.req("GET", "/cmd/lock")).status).toBe(404);
    expect((await box.req("PUT", "/cmd/lock", { body: "x" })).status).toBe(404);
    expect((await box.req("PUT", "/cmd/0", { body: "x" })).status).toBe(404);
  });

  it("unknown paths, names and seqs are 404", async () => {
    const box = await mailbox();
    expect((await box.req("GET", "/nothing")).status).toBe(404);
    expect((await box.req("PUT", "/down/other", { body: "x" })).status).toBe(404);
    for (const seq of ["0", "-1", "01", "1.5", "abc", "9".repeat(20)]) {
      expect((await box.req("PUT", `/up/${seq}`, { body: "x" })).status).toBe(404);
    }
  });
});

describe("up queue", () => {
  it("PUT up is idempotent", async () => {
    const box = await mailbox();
    expect((await box.req("PUT", "/up/1", { body: "first" })).status).toBe(201);
    expect((await box.req("PUT", "/up/1", { body: "second" })).status).toBe(200);
    expect(await listUp(box)).toEqual({ items: [{ seq: 1, data: btoa("first") }], more: false });
  });

  it("round-trips binary data", async () => {
    const box = await mailbox();
    const blob = new Uint8Array(100_000).map((_, i) => i % 256);
    expect((await box.req("PUT", "/up/7", { body: blob })).status).toBe(201);
    const [item] = (await listUp(box)).items;
    expect(Uint8Array.from(atob(item.data), (c) => c.charCodeAt(0))).toEqual(blob);
  });

  it("GET up after/limit pages oldest first", async () => {
    const box = await mailbox();
    for (const seq of range(1, 12).reverse()) {
      expect((await box.req("PUT", `/up/${seq}`, { body: `blob ${seq}` })).status).toBe(201);
    }
    const first = await listUp(box, "?after=0");
    expect(seqs(first)).toEqual(range(1, 10));
    expect(first.more).toBe(true);
    const second = await listUp(box, "?after=10");
    expect(seqs(second)).toEqual([11, 12]);
    expect(second.more).toBe(false);
    const small = await listUp(box, "?after=2&limit=3");
    expect(seqs(small)).toEqual([3, 4, 5]);
    expect(small.more).toBe(true);
  });

  it("caps limit at 50 and rejects bad paging parameters", async () => {
    const box = await mailbox();
    await insertBlobs(box, 60);
    const page = await listUp(box, "?limit=1000");
    expect(seqs(page)).toEqual(range(1, 50));
    expect(page.more).toBe(true);
    for (const query of ["?limit=0", "?limit=x", "?after=-1", "?after=x"]) {
      expect((await box.req("GET", `/up${query}`)).status).toBe(400);
    }
  });

  it("cuts a page short at about 8 MB, whatever the limit", async () => {
    const box = await mailbox();
    await runInDurableObject(box.stub, (_, state) => {
      for (const seq of range(1, 12)) {
        state.storage.sql.exec(
          "INSERT INTO up (seq, data, created_ms) VALUES (?, zeroblob(?), ?)",
          seq,
          MB,
          Date.now(),
        );
      }
    });
    const first = await listUp(box, "?limit=50");
    expect(seqs(first)).toEqual(range(1, 8));
    expect(first.more).toBe(true);
    expect(atob(first.items[7].data).length).toBe(MB);
    const rest = await listUp(box, "?after=8&limit=50");
    expect(seqs(rest)).toEqual(range(9, 12));
    expect(rest.more).toBe(false);
  });

  it("DELETE up removes only that seq", async () => {
    const box = await mailbox();
    for (const seq of [1, 2, 3]) await box.req("PUT", `/up/${seq}`, { body: "x" });
    expect((await box.req("DELETE", "/up/2")).status).toBe(204);
    expect(seqs(await listUp(box))).toEqual([1, 3]);
  });

  it("PUT >1 MB is 413", async () => {
    const box = await mailbox();
    const tooBig = new Uint8Array(MB + 1);
    expect((await box.req("PUT", "/up/1", { body: tooBig })).status).toBe(413);
    expect((await box.req("PUT", "/down/snapshot", { body: tooBig })).status).toBe(413);
    expect(seqs(await listUp(box))).toEqual([]);
    expect((await box.req("PUT", "/up/1", { body: new Uint8Array(MB) })).status).toBe(201);
  });

  it("2,000 pending is 429", async () => {
    const box = await mailbox();
    await insertBlobs(box, 1999);
    expect((await box.req("PUT", "/up/2000", { body: "x" })).status).toBe(201);

    const full = await box.req("PUT", "/up/2001", { body: "x" });
    expect(full.status).toBe(429);
    expect(await full.text()).toBe("too many pending blobs");
    expect((await box.req("PUT", "/up/5", { body: "x" })).status).toBe(200);

    expect((await box.req("DELETE", "/up/5")).status).toBe(204);
    expect((await box.req("PUT", "/up/2001", { body: "x" })).status).toBe(201);
  });
});

describe("down blobs", () => {
  it("down ETag and 304", async () => {
    const box = await mailbox();
    expect((await box.req("GET", "/down/ack")).status).toBe(404);

    const put = await box.req("PUT", "/down/snapshot", { body: "snapshot one" });
    expect(put.status).toBe(200);
    const etag = put.headers.get("ETag")!;
    expect(etag).toBe(`"${(await sha256Hex("snapshot one")).slice(0, 32)}"`);

    const get = await box.req("GET", "/down/snapshot");
    expect(get.status).toBe(200);
    expect(get.headers.get("ETag")).toBe(etag);
    expect(await blobText(get)).toBe("snapshot one");

    for (const match of [etag, `W/${etag}`, `"other", ${etag}`]) {
      const cached = await box.req("GET", "/down/snapshot", { headers: { "If-None-Match": match } });
      expect(cached.status).toBe(304);
      expect(cached.headers.get("ETag")).toBe(etag);
    }
    expect((await box.req("GET", "/down/ack")).status).toBe(404);

    const next = await box.req("PUT", "/down/snapshot", { body: "snapshot two" });
    expect(next.headers.get("ETag")).not.toBe(etag);
    const changed = await box.req("GET", "/down/snapshot", { headers: { "If-None-Match": etag } });
    expect(changed.status).toBe(200);
    expect(await blobText(changed)).toBe("snapshot two");
  });
});

describe("limits and lifetime", () => {
  it("rate limits one mailbox without affecting another", async () => {
    const box = await mailbox();
    const other = await mailbox();
    for (let i = 0; i < 600; i++) {
      expect((await box.req("GET", "/down/ack")).status).toBe(404);
    }
    const limited = await box.req("GET", "/down/ack");
    expect(limited.status).toBe(429);
    expect(await limited.text()).toBe("rate limited");
    expect(Number(limited.headers.get("Retry-After"))).toBeGreaterThan(0);
    expect((await other.req("GET", "/up")).status).toBe(200);
  });

  it("DELETE mailbox wipes data and token", async () => {
    const box = await mailbox();
    await box.req("PUT", "/up/1", { body: "x" });
    await box.req("PUT", "/down/ack", { body: "y" });
    expect((await box.req("DELETE")).status).toBe(204);

    expect((await box.req("GET", "/up")).status).toBe(401);
    expect((await box.req("PUT", "/up/2", { body: "x" })).status).toBe(401);
    expect((await box.req("GET", "/down/ack")).status).toBe(401);
    expect((await box.req("DELETE")).status).toBe(401);
    expect(await runDurableObjectAlarm(box.stub)).toBe(false);

    const again = await enroll(box.id);
    expect(again.status).toBe(201);
    const { token } = await again.json<{ token: string }>();
    const list = await call("GET", `/v1/m/${box.id}/up`, { token });
    expect(await list.json()).toEqual({ items: [], more: false });
    expect((await call("GET", `/v1/m/${box.id}/down/ack`, { token })).status).toBe(404);
  });

  it("expiry alarm drops blobs older than 30 days", async () => {
    const box = await mailbox();
    await box.req("PUT", "/up/2", { body: "fresh" });
    await box.req("PUT", "/down/ack", { body: "stale ack" });
    await box.req("PUT", "/down/snapshot", { body: "fresh snapshot" });
    const old = Date.now() - 31 * DAY_MS;
    await runInDurableObject(box.stub, (_, state) => {
      state.storage.sql.exec(
        "INSERT INTO up (seq, data, created_ms) VALUES (1, ?, ?)",
        new Uint8Array([1]),
        old,
      );
      state.storage.sql.exec("UPDATE down SET updated_ms = ? WHERE name = 'ack'", old);
    });

    expect(await runDurableObjectAlarm(box.stub)).toBe(true);

    expect(seqs(await listUp(box))).toEqual([2]);
    expect((await box.req("GET", "/down/ack")).status).toBe(404);
    expect((await box.req("GET", "/down/snapshot")).status).toBe(200);
    // Something is still stored, so the next daily run is scheduled.
    const next = await runInDurableObject(box.stub, (_, state) => state.storage.getAlarm());
    expect(next).toBeGreaterThan(Date.now());
    expect(next).toBeLessThanOrEqual(Date.now() + DAY_MS);
  });

  it("the alarm stops once the mailbox holds no blobs", async () => {
    const box = await mailbox();
    await box.req("PUT", "/up/1", { body: "x" });
    await runInDurableObject(box.stub, (_, state) => {
      state.storage.sql.exec("UPDATE up SET created_ms = ?", Date.now() - 31 * DAY_MS);
    });
    expect(await runDurableObjectAlarm(box.stub)).toBe(true);
    expect(await runDurableObjectAlarm(box.stub)).toBe(false);
    expect((await box.req("GET", "/up")).status).toBe(200);
  });
});

type CmdList = { items: { seq: number; data: string }[] };

describe("commands", () => {
  it("PUT cmd stores, says how many laptops listen, and is idempotent", async () => {
    const box = await mailbox();
    const res = await box.req("PUT", "/cmd/5", { body: "a" });
    expect(res.status).toBe(201);
    expect(await res.json()).toEqual({ listeners: 0 });
    expect((await box.req("PUT", "/cmd/5", { body: "b" })).status).toBe(200);
    expect((await box.req("PUT", "/cmd/9", { body: "c" })).status).toBe(201);
    const list = await (await box.req("GET", "/cmd?after=0")).json<CmdList>();
    expect(list.items.map((i) => [i.seq, atob(i.data)])).toEqual([[5, "a"], [9, "c"]]);
    const after = await (await box.req("GET", "/cmd?after=5")).json<CmdList>();
    expect(after.items.map((i) => i.seq)).toEqual([9]);
  });

  it("DELETE cmd removes only that seq", async () => {
    const box = await mailbox();
    await box.req("PUT", "/cmd/1", { body: "a" });
    await box.req("PUT", "/cmd/2", { body: "b" });
    expect((await box.req("DELETE", "/cmd/1")).status).toBe(204);
    const list = await (await box.req("GET", "/cmd")).json<CmdList>();
    expect(list.items.map((i) => i.seq)).toEqual([2]);
  });

  it("limits size and how many wait", async () => {
    const box = await mailbox();
    expect((await box.req("PUT", "/cmd/1", { body: new Uint8Array(65_537) })).status).toBe(413);
    await runInDurableObject(box.stub, (instance: { ensureCmdTable(): void }, state) => {
      instance.ensureCmdTable();
      for (let seq = 1; seq <= 100; seq++) {
        state.storage.sql.exec("INSERT INTO cmd (seq, data, created_ms) VALUES (?, ?, ?)", seq, new Uint8Array([1]), Date.now());
      }
    });
    expect((await box.req("PUT", "/cmd/500", { body: "x" })).status).toBe(429);
  });

  it("the alarm drops commands older than 10 minutes", async () => {
    const box = await mailbox();
    await box.req("PUT", "/cmd/1", { body: "old" });
    await box.req("PUT", "/cmd/2", { body: "new" });
    await runInDurableObject(box.stub, (_, state) => {
      state.storage.sql.exec("UPDATE cmd SET created_ms = ? WHERE seq = 1", Date.now() - 11 * 60_000);
    });
    await runDurableObjectAlarm(box.stub);
    const list = await (await box.req("GET", "/cmd")).json<CmdList>();
    expect(list.items.map((i) => i.seq)).toEqual([2]);
  });

  it("a mailbox enrolled before commands existed accepts them", async () => {
    const box = await mailbox();
    await runInDurableObject(box.stub, (_, state) => {
      state.storage.sql.exec("DROP TABLE IF EXISTS cmd");
    });
    expect((await box.req("GET", "/cmd")).status).toBe(200);
    expect((await box.req("PUT", "/cmd/3", { body: "x" })).status).toBe(201);
  });
});
