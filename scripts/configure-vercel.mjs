import { spawnSync } from 'node:child_process';

const endpoint = process.env.QDRANT_URL;
const apiKey = process.env.QDRANT_API_KEY;
const npx = String.raw`C:\Program Files\nodejs\npx.cmd`;

if (!endpoint || !apiKey) {
  console.error('QDRANT_URL and QDRANT_API_KEY must exist in this PowerShell window.');
  process.exit(1);
}

function run(args, input) {
  const result = spawnSync(npx, ['vercel', ...args], {
    cwd: process.cwd(),
    input,
    encoding: 'utf8',
    stdio: input === undefined ? 'inherit' : ['pipe', 'inherit', 'inherit'],
  });
  if (result.error) throw result.error;
  if (result.status !== 0) process.exit(result.status ?? 1);
}

run(['env', 'add', 'QDRANT_URL', '--environment', 'preview', '--value', endpoint, '--yes', '--force']);
run(['env', 'add', 'QDRANT_API_KEY', '--environment', 'preview', '--sensitive', '--force'], `${apiKey}\n`);
console.log('Vercel Qdrant settings added.');
