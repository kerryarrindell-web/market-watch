/* Private sign-in for the Cloudflare Pages copy of Market watch.

   Every request needs a signed session cookie, except the sign-in page and the
   files iOS needs to add the app to the home screen (manifest and icons).
   Settings (Cloudflare dashboard -> Pages -> market-watch -> Settings ->
   Variables and secrets, both as encrypted secrets):
     SITE_PASSWORD   the password you type once on each device
     SESSION_SECRET  a long random string used to sign the cookie
   If either is missing the site stays locked (fails closed).
   Same-origin sign-in, so it also works inside an iPhone home-screen app. */

const COOKIE = "mw_session";
const DAYS = 400;                 // browsers keep cookies for at most 400 days
const PUBLIC = [/^\/login$/, /^\/manifest\.webmanifest$/, /^\/icons\/[\w.-]+\.png$/];
const enc = new TextEncoder();

const b64url = (buf) => btoa(String.fromCharCode(...new Uint8Array(buf))).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");

async function sign(secret, msg) {
  const key = await crypto.subtle.importKey("raw", enc.encode(secret), { name: "HMAC", hash: "SHA-256" }, false, ["sign"]);
  return b64url(await crypto.subtle.sign("HMAC", key, enc.encode(msg)));
}

function same(a, b) {               // constant-time comparison
  const x = enc.encode(String(a)), y = enc.encode(String(b));
  let diff = x.length ^ y.length;
  for (let i = 0; i < Math.max(x.length, y.length); i++) diff |= (x[i] || 0) ^ (y[i] || 0);
  return diff === 0;
}

async function validSession(request, secret) {
  const m = (request.headers.get("Cookie") || "").match(new RegExp(`(?:^|;\\s*)${COOKIE}=([^;]+)`));
  if (!m) return false;
  const [exp, sig] = m[1].split(".");
  if (!exp || !sig || Number(exp) < Date.now() / 1000) return false;
  return same(sig, await sign(secret, `v1.${exp}`));
}

function page(message, status = 200) {
  const body = `<!doctype html><html lang="en-GB"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">
<meta name="theme-color" content="#0a0b0f"><meta name="apple-mobile-web-app-capable" content="yes">
<meta name="apple-mobile-web-app-title" content="Markets"><link rel="apple-touch-icon" href="/icons/apple-touch-icon.png">
<link rel="manifest" href="/manifest.webmanifest"><title>Market watch</title>
<style>
:root{--page:#0a0b0f;--surface:#13151c;--tx:#f3efe6;--mu:#9b9a9f;--bd:#c9a96a55;--ac:#d4b574;--loss:#e88b84;color-scheme:dark}
@media (prefers-color-scheme: light){:root{--page:#f5f2ec;--surface:#fffdf9;--tx:#14161d;--mu:#686a73;--bd:#a8864a55;--ac:#8a6a2f;--loss:#a93b3b;color-scheme:light}}
body{margin:0;min-height:100vh;display:grid;place-items:center;background:var(--page);color:var(--tx);
font:16px/1.45 -apple-system,system-ui,sans-serif;padding:max(16px,env(safe-area-inset-left)) max(16px,env(safe-area-inset-right))}
form{background:var(--surface);border:1px solid var(--bd);border-radius:20px;padding:22px;width:min(340px,100%);display:grid;gap:12px}
h1{font:400 28px "Iowan Old Style",Georgia,serif;margin:0}p{margin:0;color:var(--mu);font-size:14px}
input{font:inherit;font-size:16px;padding:11px 12px;border-radius:12px;border:1px solid var(--bd);background:var(--page);color:var(--tx)}
button{font:inherit;padding:11px;border-radius:99px;border:1px solid var(--ac);background:none;color:var(--ac);cursor:pointer}
.err{color:var(--loss)}</style></head><body>
<form method="post" action="/login"><h1>Market watch</h1><p>Private. Enter your password to continue.</p>
<label for="password" style="display:none">Password</label>
<input id="password" name="password" type="password" autocomplete="current-password" required autofocus>
<button type="submit">Sign in</button>${message ? `<p class="err">${message}</p>` : ""}</form></body></html>`;
  return new Response(body, { status, headers: { "Content-Type": "text/html; charset=utf-8", "Cache-Control": "no-store" } });
}

export async function onRequest({ request, env, next }) {
  const url = new URL(request.url);
  const secret = env.SESSION_SECRET, password = env.SITE_PASSWORD;
  if (!secret || !password || secret.length < 32) {
    return new Response("Market watch is locked: its sign-in isn't set up yet (SITE_PASSWORD and a SESSION_SECRET of 32+ characters).",
      { status: 503, headers: { "Content-Type": "text/plain; charset=utf-8", "Cache-Control": "no-store" } });
  }

  if (url.pathname === "/login" && request.method === "POST") {
    const form = await request.formData();
    if (!same(form.get("password") || "", password)) {
      await new Promise((r) => setTimeout(r, 800));          // slow down guessing
      return page("That password didn't match. Try again.", 401);
    }
    const exp = Math.floor(Date.now() / 1000) + DAYS * 86400;
    const value = `${exp}.${await sign(secret, `v1.${exp}`)}`;
    return new Response(null, { status: 303, headers: {
      Location: "/", "Cache-Control": "no-store",
      "Set-Cookie": `${COOKIE}=${value}; Path=/; Max-Age=${DAYS * 86400}; HttpOnly; Secure; SameSite=Lax`,
    } });
  }
  if (url.pathname === "/logout") {
    return new Response(null, { status: 303, headers: { Location: "/login",
      "Set-Cookie": `${COOKIE}=; Path=/; Max-Age=0; HttpOnly; Secure; SameSite=Lax` } });
  }
  if (PUBLIC.some((re) => re.test(url.pathname))) {
    return url.pathname === "/login" ? page("") : next();
  }
  if (await validSession(request, secret)) {
    const res = await next();
    const out = new Response(res.body, res);
    out.headers.set("X-Robots-Tag", "noindex");
    return out;
  }
  const wantsPage = (request.headers.get("Accept") || "").includes("text/html");
  return wantsPage
    ? new Response(null, { status: 303, headers: { Location: "/login", "Cache-Control": "no-store" } })
    : new Response("Sign in required", { status: 401, headers: { "Cache-Control": "no-store" } });
}
