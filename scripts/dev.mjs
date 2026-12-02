import { spawn } from 'node:child_process';
import { randomBytes } from 'node:crypto';
import { existsSync } from 'node:fs';
import { createServer } from 'node:net';
import { homedir } from 'node:os';
import { join } from 'node:path';
import { fileURLToPath } from 'node:url';

const root = fileURLToPath(new URL('../', import.meta.url));
const candidate = join(homedir(), 'anaconda3', 'envs', 'book-recommender-system', process.platform === 'win32' ? 'python.exe' : 'bin/python');
const python = process.env.BOOK_PYTHON || (existsSync(candidate) ? candidate : 'python');
const nextBin = join(root, 'node_modules', 'next', 'dist', 'bin', 'next');
if (!existsSync(nextBin)) {
  console.error('Install the web dependencies first: npm install');
  process.exit(1);
}

if (process.env.BOOK_API_MODE === 'qdrant-cloud') {
  if (!process.env.QDRANT_URL || !process.env.QDRANT_API_KEY) {
    console.error('Set QDRANT_URL and QDRANT_API_KEY for cloud mode.');
    process.exit(1);
  }
  const cloudWeb = spawn(process.execPath, [nextBin, 'dev', '--hostname', '127.0.0.1'], {
    cwd: root, env: process.env, stdio: 'inherit'
  });
  process.on('SIGINT', () => cloudWeb.kill());
  process.on('SIGTERM', () => cloudWeb.kill());
  cloudWeb.on('exit', code => process.exit(code ?? 0));
  await new Promise(() => {});
}

function freePort() {
  return new Promise((resolve, reject) => {
    const server = createServer();
    server.once('error', reject);
    server.listen(0, '127.0.0.1', () => {
      const { port } = server.address();
      server.close(() => resolve(port));
    });
  });
}

const port = await freePort();
const secret = randomBytes(32).toString('hex');
const backendUrl = `http://127.0.0.1:${port}`;
const env = {
  ...process.env,
  BACKEND_API_KEY: secret,
  INTERNAL_BACKEND_URL: backendUrl,
  NEXT_TELEMETRY_DISABLED: '1'
};
let web;
let backendFailed = false;
let stopping = false;
const backend = spawn(python, ['-m', 'uvicorn', 'backend.app:app', '--host', '127.0.0.1', '--port', String(port), '--no-access-log'], {
  cwd: root, env, stdio: 'inherit'
});
backend.on('error', error => {
  backendFailed = true;
  console.error(`Could not start Python: ${error.message}`);
  process.exitCode = 1;
});
backend.on('exit', code => {
  if (!stopping) {
    backendFailed = true;
    console.error(`Book engine stopped unexpectedly (${code ?? 'signal'}).`);
    web?.kill();
  }
});

function stop() {
  stopping = true;
  web?.kill();
  backend.kill();
}
process.on('SIGINT', stop);
process.on('SIGTERM', stop);

let ready = false;
for (let attempt = 0; attempt < 120; attempt++) {
  if (backendFailed || backend.exitCode !== null) break;
  try {
    const response = await fetch(`${backendUrl}/health`, { signal: AbortSignal.timeout(1500) });
    if (response.ok) { ready = true; break; }
  } catch { /* model and index are still loading */ }
  await new Promise(resolve => setTimeout(resolve, 1000));
}
if (!ready) {
  console.error('The book engine did not become ready. Check the Python output above.');
  stop();
  process.exit(1);
}
console.log('Book engine ready. Starting Next.js…');
web = spawn(process.execPath, [nextBin, 'dev', '--hostname', '127.0.0.1'], { cwd: root, env, stdio: 'inherit' });
web.on('exit', code => {
  stop();
  process.exit(code ?? 0);
});
