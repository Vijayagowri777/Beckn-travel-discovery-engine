import assert from "node:assert/strict";
import { mkdtemp, readFile, rm, writeFile } from "node:fs/promises";
import { dirname, join, resolve } from "node:path";
import { after, before, test } from "node:test";
import { fileURLToPath, pathToFileURL } from "node:url";
import { NextRequest } from "next/server.js";
import typescript from "typescript";

const frontendRoot = resolve(dirname(fileURLToPath(import.meta.url)), "..");
const originalFetch = globalThis.fetch;
let folder;
let proxy;
let refreshRoute;

async function compile(source, name) {
  const text = (await readFile(resolve(frontendRoot, source), "utf8"))
    .replace('"@/lib/serverBackend"', '"./serverBackend.mjs"')
    .replace('"next/server"', '"next/server.js"');
  const { outputText } = typescript.transpileModule(text, {
    compilerOptions: { module: typescript.ModuleKind.ESNext, target: typescript.ScriptTarget.ES2022 },
  });
  const path = join(folder, name);
  await writeFile(path, outputText);
  return pathToFileURL(path).href;
}

before(async () => {
  process.env.BACKEND_URL = "http://backend.test";
  // Inside the project, so that "next" can be imported.
  folder = await mkdtemp(join(frontendRoot, "tests", ".tmp-"));
  await compile("lib/serverBackend.ts", "serverBackend.mjs");
  ({ proxy } = await import(await compile("proxy.ts", "proxy.mjs")));
  refreshRoute = await import(await compile("app/api/auth/refresh/route.ts", "refresh.mjs"));
});

after(async () => {
  globalThis.fetch = originalFetch;
  await rm(folder, { recursive: true, force: true });
});

function backend(respond) {
  const calls = [];
  globalThis.fetch = async (url, init) => {
    calls.push({ url, init });
    return respond();
  };
  return calls;
}

const renewed = () => Response.json({ user: {} }, {
  headers: { "Set-Cookie": "tde_access_token=new; HttpOnly; Path=/" },
});
const page = (cookie) => new NextRequest("http://localhost:3000/trips", { headers: { cookie } });

test("the refresh route forwards the cookies and returns the new one", async () => {
  const calls = backend(renewed);
  const response = await refreshRoute.POST(new Request("http://localhost:3000/api/auth/refresh", {
    method: "POST",
    headers: { cookie: "tde_refresh_token=r; tde_csrf=c", origin: "http://localhost:3000", "x-csrf-token": "c" },
  }));
  assert.equal(response.status, 200);
  assert.match(response.headers.get("set-cookie"), /tde_access_token=new/);
  assert.equal(calls[0].url, "http://backend.test/api/auth/refresh");
  assert.equal(calls[0].init.headers.get("x-csrf-token"), "c");
});

test("an expired sign-in is renewed for the current request and the browser", async () => {
  const calls = backend(renewed);
  const response = await proxy(page("tde_refresh_token=r; tde_csrf=c"));
  assert.equal(calls.length, 1);
  assert.equal(calls[0].init.headers.get("origin"), "http://localhost:3000");
  assert.equal(calls[0].init.headers.get("x-csrf-token"), "c");
  assert.match(response.headers.get("set-cookie"), /tde_access_token=new/);
  assert.match(response.headers.get("x-middleware-request-cookie"), /tde_access_token=new/);
});

test("signed-in and signed-out visitors do not trigger a renewal", async () => {
  const calls = backend(renewed);
  await proxy(page("tde_access_token=a; tde_refresh_token=r; tde_csrf=c"));
  await proxy(page("tde_csrf=c"));
  assert.equal(calls.length, 0);
});

test("the page still loads when the renewal is refused or the backend is down", async () => {
  backend(() => Response.json({ detail: "expired" }, { status: 401 }));
  const refused = await proxy(page("tde_refresh_token=r; tde_csrf=c"));
  backend(() => { throw new Error("down"); });
  const down = await proxy(page("tde_refresh_token=r; tde_csrf=c"));
  for (const response of [refused, down]) {
    assert.equal(response.status, 200);
    assert.equal(response.headers.get("set-cookie"), null);
  }
});
