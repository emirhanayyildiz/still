import { evictDurableObject } from "cloudflare:test";
import { env, exports } from "cloudflare:workers";
import { describe, expect, it } from "vitest";

const ENROLL_KEY = "test-enroll-key"; // matches miniflare.bindings in vitest.config.ts

function hex(bytes: Uint8Array): string {
  return Array.from(bytes, (b) => b.toString(16).padStart(2, "0")).join("");
}

function call(method: string, path: string, token?: string, init: RequestInit = {}) {
  const headers = new Headers(init.headers);
  if (token !== undefined) headers.set("Authorization", `Bearer ${token}`);
  return exports.default.fetch(`https://relay.test${path}`, { ...init, method, headers });
}

// Storage is shared by every test in this file, so each test uses a fresh mailbox id.
async function mailbox() {
  const id = hex(crypto.getRandomValues(new Uint8Array(16)));
  const res = await call("POST", "/v1/mailboxes", ENROLL_KEY, {
    body: JSON.stringify({ mailbox_id: id }),
  });
  expect(res.status).toBe(201);
  const { token } = await res.json<{ token: string }>();
  const req = (method: string, sub: string, init: RequestInit = {}) =>
    call(method, `/v1/m/${id}${sub}`, token, init);
  return { id, token, req, stub: env.MAILBOX.get(env.MAILBOX.idFromName(id)) };
}

type Box = Awaited<ReturnType<typeof mailbox>>;

/** Opens the mailbox's socket and records what arrives on it. */
async function connect(box: Box) {
  const res = await box.req("GET", "/ws", { headers: { Upgrade: "websocket" } });
  expect(res.status).toBe(101);
  const ws = res.webSocket!;
  const received: unknown[] = [];
  ws.addEventListener("message", (event) => {
    received.push(JSON.parse(event.data as string));
  });
  const closed = new Promise<{ code: number; reason: string }>((resolve) => {
    ws.addEventListener("close", ({ code, reason }) => resolve({ code, reason }));
  });
  ws.accept();
  return { ws, received, closed };
}

const sleep = (ms: number) => new Promise((resolve) => setTimeout(resolve, ms));

/** Waits for `count` messages, then a little longer so that unwanted extra ones show up. */
async function messages(socket: { received: unknown[] }, count: number): Promise<unknown[]> {
  await expect.poll(() => socket.received.length).toBeGreaterThanOrEqual(count);
  await sleep(100);
  return socket.received;
}

describe("websocket notices", () => {
  it("announces a new up-blob once, not its idempotent repeat", async () => {
    const box = await mailbox();
    const socket = await connect(box);

    expect((await box.req("PUT", "/up/1", { body: "x" })).status).toBe(201);
    expect(await messages(socket, 1)).toEqual([{ t: "up", seq: 1 }]);

    expect((await box.req("PUT", "/up/1", { body: "x" })).status).toBe(200);
    expect(await messages(socket, 1)).toEqual([{ t: "up", seq: 1 }]);
    socket.ws.close();
  });

  it("announces a new command and counts the listening sockets", async () => {
    const box = await mailbox();
    const socket = await connect(box);
    const res = await box.req("PUT", "/cmd/7", { body: "x" });
    expect(res.status).toBe(201);
    expect(await res.json()).toEqual({ listeners: 1 });
    expect(await messages(socket, 1)).toEqual([{ t: "cmd", seq: 7 }]);
    socket.ws.close();
  });

  it("refresh is 202 and reaches every socket of that mailbox only", async () => {
    const box = await mailbox();
    const other = await mailbox();
    const first = await connect(box);
    const second = await connect(box);
    const bystander = await connect(other);

    expect((await box.req("POST", "/refresh")).status).toBe(202);

    expect(await messages(first, 1)).toEqual([{ t: "refresh" }]);
    expect(await messages(second, 1)).toEqual([{ t: "refresh" }]);
    expect(bystander.received).toEqual([]);
    for (const socket of [first, second, bystander]) socket.ws.close();
  });

  it("refresh is 202 with nobody connected", async () => {
    const box = await mailbox();
    expect((await box.req("POST", "/refresh")).status).toBe(202);
  });

  it("the socket stays connected while the mailbox hibernates", async () => {
    const box = await mailbox();
    const socket = await connect(box);

    await evictDurableObject(box.stub, { webSockets: "hibernate" });
    expect((await box.req("PUT", "/up/3", { body: "x" })).status).toBe(201);

    expect(await messages(socket, 1)).toEqual([{ t: "up", seq: 3 }]);
    socket.ws.close();
  });

  it("a closed socket doesn't break uploads", async () => {
    const box = await mailbox();
    const gone = await connect(box);
    const open = await connect(box);
    gone.ws.close(1000, "bye");

    expect((await box.req("PUT", "/up/1", { body: "x" })).status).toBe(201);
    expect(await messages(open, 1)).toEqual([{ t: "up", seq: 1 }]);
    open.ws.close();
  });

  it("answers the client's close, so it needn't wait for a timeout", async () => {
    const box = await mailbox();
    const socket = await connect(box);
    socket.ws.close(4000, "bye");
    expect((await socket.closed).code).toBe(1000);
  });

  it("upgrade needs this mailbox's token", async () => {
    const box = await mailbox();
    const other = await mailbox();
    const headers = { Upgrade: "websocket" };
    for (const token of [undefined, "nope", other.token, ENROLL_KEY]) {
      const res = await call("GET", `/v1/m/${box.id}/ws`, token, { headers });
      expect(res.status).toBe(401);
      expect(res.webSocket).toBeNull();
    }
    expect((await call("POST", `/v1/m/${box.id}/refresh`, "nope")).status).toBe(401);
  });

  it("rejects /ws without an upgrade, and wrong methods", async () => {
    const box = await mailbox();
    expect((await box.req("GET", "/ws")).status).toBe(426);
    expect((await box.req("POST", "/ws")).status).toBe(404);
    expect((await box.req("GET", "/refresh")).status).toBe(404);
  });
});

describe("deleting a mailbox", () => {
  it("closes its sockets, including hibernated ones, and no others", async () => {
    const box = await mailbox();
    const other = await mailbox();
    const first = await connect(box);
    const second = await connect(box);
    const bystander = await connect(other);
    await evictDurableObject(box.stub, { webSockets: "hibernate" });

    expect((await box.req("DELETE", "")).status).toBe(204);

    const goodbye = { code: 1008, reason: "mailbox deleted" };
    expect(await first.closed).toEqual(goodbye);
    expect(await second.closed).toEqual(goodbye);
    expect((await other.req("POST", "/refresh")).status).toBe(202);
    expect(await messages(bystander, 1)).toEqual([{ t: "refresh" }]);
    bystander.ws.close();
  });

  it("a deleted token's socket hears nothing from a re-created mailbox", async () => {
    const box = await mailbox();
    const stale = await connect(box);
    expect((await box.req("DELETE", "")).status).toBe(204);

    const created = await call("POST", "/v1/mailboxes", ENROLL_KEY, {
      body: JSON.stringify({ mailbox_id: box.id }),
    });
    const { token } = await created.json<{ token: string }>();
    const put = await call("PUT", `/v1/m/${box.id}/up/1`, token, { body: "x" });
    expect(put.status).toBe(201);

    await sleep(100);
    expect(stale.received).toEqual([]);
  });
});
