# timetrack relay

A small Cloudflare Worker that passes end-to-end encrypted blobs between your phone and your laptop.
It never gets the data key: it stores only ciphertext, timestamps and sizes, and drops blobs after
30 days. It runs on Cloudflare's free plan. The API is in [`../protocol/README.md`](../protocol/README.md).

## Deploy (once)

You need Node.js with npm.

1. Create a free [Cloudflare account](https://dash.cloudflare.com/sign-up).
2. From this `relay/` directory, install the dependencies and log in:

   ```sh
   npm ci
   npx wrangler login
   ```

3. Make an enroll key, which is what allows creating mailboxes on your relay. Keep the output of the
   first command: the second one asks you to paste it, and so does step 5.

   ```sh
   openssl rand -hex 32
   npx wrangler secret put ENROLL_KEY
   ```

   If wrangler says the `timetrack-relay` Worker doesn't exist yet, let it create it.

4. Deploy:

   ```sh
   npx wrangler deploy
   ```

   On a new account wrangler first asks you to pick your `workers.dev` subdomain. Note the URL it
   prints: `https://timetrack-relay.<account>.workers.dev`.

5. From the repository root, pair the laptop with the relay:

   ```sh
   uv run timetrack pair --relay-url <url> --enroll-key <key>
   ```

To update the relay after pulling new code, run `npm ci` and `npx wrangler deploy` here again. The
secret and the stored mailboxes are kept.

## Development

```sh
npm ci
npm test            # runs locally; no Cloudflare account needed
npm run typecheck
```
