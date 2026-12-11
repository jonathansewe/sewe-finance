// Serve the exported web app (dist/) like Vercel does: real files as they
// are, every other path → index.html (the app's router takes it from there).
// Used by the CI smoke test; `npx expo start --web` is for development.
import { createReadStream, existsSync, readFileSync, statSync } from 'node:fs';
import { createServer } from 'node:http';
import { extname, join, normalize } from 'node:path';

const root = new URL('../dist/', import.meta.url).pathname;
const port = Number(process.env.PORT ?? 8081);
// The real Content-Security-Policy from vercel.json, with the production API
// origin swapped for the local one, so the smoke test runs under the same
// rules the browser enforces in production.
const production = JSON.parse(readFileSync(new URL('../vercel.json', import.meta.url), 'utf8'));
const csp = production.headers
  .flatMap((h) => h.headers)
  .find((h) => h.key === 'Content-Security-Policy')
  .value.replace('https://api.finance.jonathansewe.com', process.env.API_ORIGIN ?? 'http://localhost:8000');
const types = { '.html': 'text/html', '.js': 'text/javascript', '.css': 'text/css', '.json': 'application/json', '.png': 'image/png', '.ico': 'image/x-icon', '.ttf': 'font/ttf', '.woff2': 'font/woff2' };

createServer((req, res) => {
  const path = normalize(decodeURIComponent(new URL(req.url, 'http://x').pathname)).replace(/^(\.\.[/\\])+/, '');
  let file = join(root, path);
  if (!file.startsWith(root) || !existsSync(file) || statSync(file).isDirectory()) file = join(root, 'index.html');
  res.writeHead(200, { 'Content-Type': types[extname(file)] ?? 'application/octet-stream', 'Content-Security-Policy': csp });
  createReadStream(file).pipe(res);
}).listen(port, () => console.log(`serving ${root} on http://localhost:${port}`));
