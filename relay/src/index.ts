/** timetrack relay: stores end-to-end encrypted blobs. The API is in protocol/README.md. */
import { bearerToken, sameDigest, sha256Hex } from "./auth";
import { Mailbox } from "./mailbox";

export { Mailbox };

declare global {
  namespace Cloudflare {
    interface Env {
      MAILBOX: DurableObjectNamespace<Mailbox>;
      /** Secret that allows creating mailboxes. */
      ENROLL_KEY: string;
    }
    interface GlobalProps {
      mainModule: typeof import("./index");
    }
  }
}

const MAILBOX_ID = /^[0-9a-f]{32}$/;

export default {
  async fetch(request: Request, env: Cloudflare.Env): Promise<Response> {
    const { pathname } = new URL(request.url);
    if (pathname === "/v1/mailboxes" && request.method === "POST") return enroll(request, env);

    const id = pathname.match(/^\/v1\/m\/([^/]+)(?:\/|$)/)?.[1];
    if (id === undefined || !MAILBOX_ID.test(id)) return new Response(null, { status: 404 });
    // The mailbox checks the token and handles everything under its path.
    return mailbox(env, id).fetch(request);
  },
} satisfies ExportedHandler<Cloudflare.Env>;

const mailbox = (env: Cloudflare.Env, id: string) => env.MAILBOX.get(env.MAILBOX.idFromName(id));

async function enroll(request: Request, env: Cloudflare.Env): Promise<Response> {
  if (!(await holdsEnrollKey(request, env))) return new Response(null, { status: 401 });

  let body: { mailbox_id?: unknown } | null;
  try {
    body = await request.json();
  } catch {
    return new Response("body must be JSON", { status: 400 });
  }
  const id = body?.mailbox_id;
  if (typeof id !== "string" || !MAILBOX_ID.test(id)) return new Response(null, { status: 404 });

  const token = await mailbox(env, id).enroll();
  if (token === null) return new Response("mailbox exists", { status: 409 });
  return Response.json({ token }, { status: 201 });
}

async function holdsEnrollKey(request: Request, env: Cloudflare.Env): Promise<boolean> {
  const presented = bearerToken(request);
  // An unset secret must not enrol anyone.
  if (presented === null || !env.ENROLL_KEY) return false;
  return sameDigest(await sha256Hex(presented), await sha256Hex(env.ENROLL_KEY));
}
