import test from 'node:test';
import assert from 'node:assert/strict';
import { spawn } from 'node:child_process';
import { createServer } from 'node:http';
import { createHash } from 'node:crypto';
import { mkdtempSync, mkdirSync, writeFileSync, readFileSync, existsSync, rmSync, utimesSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import { DatabaseSync } from 'node:sqlite';

const script = resolve(fileURLToPath(new URL('../scripts/boat/t3-prune-threads', import.meta.url)));
const active = '0.1.17-nightly.20261218.6431';
const newer = '0.1.17-nightly.20261219.6451';

async function fixture(t, options = {}) {
  const dir = mkdtempSync(join(tmpdir(), 't3-prune-test-'));
  const home = join(dir, 'home'), bin = join(dir, 'bin'), log = join(dir, 'cli.log');
  const rt = join(home, '.t3/runtime'), data = join(home, '.t3/userdata');
  mkdirSync(bin, { recursive: true }); mkdirSync(data, { recursive: true });
  for (const v of [active, newer]) {
    const version = join(rt, 'versions', v);
    mkdirSync(version, { recursive: true });
    writeFileSync(join(version, '.install-complete'), `${v}\n`);
    writeFileSync(join(version, 't3'), `#!/bin/sh\nprintf '%s %s\\n' '${v}' "$*" >> "$CLI_LOG"\nprintf '%s\\n' "$T3CODE_HOME" >> "$HOME/cli-home.log"\nif [ "$3" = issue ]; then printf '%s\\n' '{"token":"test-token","sessionId":"test-session"}'; fi\n`, { mode: 0o755 });
  }
  // findmnt also lists Boat's temporary mount when it is left under the real disk: it must not block a run.
  writeFileSync(join(bin, 'findmnt'), "#!/bin/sh\nprintf '%s\\n' 'ascii-lazyfs fuse' '/dev/real ext4'\n", { mode: 0o755 });
  writeFileSync(join(bin, 'stat'), `#!/bin/sh\nfor last do :; done\nif [ "$MOUNT_FAIL" = yes ]; then exit 1; fi\nif [ -n "$LAZY_FILE" ] && [ -f "$LAZY_FILE" ]; then LAZY_PATH=$(cat "$LAZY_FILE"); fi\nif [ -n "$LAZY_PATH" ] && [ "$last" = "$LAZY_PATH" ]; then echo fuseblk; else echo ext2/ext3; fi\n` , { mode: 0o755 });
  writeFileSync(join(rt, 'service-state.json'), JSON.stringify({ protocol: 4, activeVersion: active }));
  writeFileSync(join(data, 'environment-id'), 'test-environment\n');
  for (const file of ['statev2.sqlite-wal', 'statev2.sqlite-shm', 'server-owner.sqlite', 'server-owner.sqlite-journal']) writeFileSync(join(data, file), '');
  for (const file of ['service-serving.lock', 'service-serving.lock-journal', 'service-launcher.lock']) writeFileSync(join(rt, file), '');
  const db = new DatabaseSync(join(data, 'statev2.sqlite'));
  db.exec(`create table orchestration_v2_projection_threads (thread_id text, deleted_at text);
    create table orchestration_v2_projection_provider_threads (provider text, provider_thread_id text, thread_id text, provider_session_id text, payload_json text);`);
  db.close();
  const ctx = { dir, home, bin, log, rt, data, options, hits: [], dispatched: [] };
  const server = createServer((req, res) => {
    ctx.hits.push(req.url);
    res.setHeader('content-type', 'application/json');
    if (req.url === '/.well-known/t3/environment') {
      res.end(JSON.stringify(options.metadata !== undefined ? options.metadata : { environmentId: options.environmentId ?? 'test-environment', serverVersion: options.serverVersion ?? active, orchestrationProtocolVersion: 2 }));
    } else if (req.url === '/api/orchestration/shell') {
      options.onShell?.(ctx);
      res.end(JSON.stringify({ threads: options.threads ?? [], archivedThreads: [] }));
    } else if (req.url === '/api/auth/websocket-ticket') {
      res.statusCode = options.ticketStatus ?? 200;
      res.end(JSON.stringify(options.ticketBody !== undefined ? options.ticketBody : { ticket: 'ticket' }));
    } else { res.statusCode = 404; res.end('{}'); }
  });
  server.on('upgrade', (req, socket) => {
    const accept = createHash('sha1').update(`${req.headers['sec-websocket-key']}258EAFA5-E914-47DA-95CA-C5AB0DC85B11`).digest('base64');
    socket.write(`HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Accept: ${accept}\r\n\r\n`);
    let buffer = Buffer.alloc(0);
    socket.on('data', data => {
      buffer = Buffer.concat([buffer, data]);
      while (buffer.length >= 2) {
        const opcode = buffer[0] & 15;
        let len = buffer[1] & 127, offset = 2;
        if (len === 126) { if (buffer.length < 4) return; len = buffer.readUInt16BE(2); offset = 4; }
        if (len === 127) { if (buffer.length < 10) return; len = Number(buffer.readBigUInt64BE(2)); offset = 10; }
        if (buffer.length < offset + 4 + len) return;
        const mask = buffer.subarray(offset, offset + 4); offset += 4;
        const payload = Buffer.from(buffer.subarray(offset, offset + len));
        for (let i = 0; i < payload.length; i++) payload[i] ^= mask[i % 4];
        buffer = buffer.subarray(offset + len);
        if (opcode === 8) { socket.end(); return; }
        if (opcode !== 1) continue;
        const msg = JSON.parse(payload.toString()); ctx.dispatched.push(msg);
        const reply = Buffer.from(JSON.stringify({ _tag: 'Exit', requestId: msg.id, exit: { _tag: 'Success' } }));
        assert.ok(reply.length < 126); socket.write(Buffer.concat([Buffer.from([0x81, reply.length]), reply]));
      }
    });
  });
  await new Promise(ok => server.listen(0, '127.0.0.1', ok));
  ctx.origin = `http://127.0.0.1:${server.address().port}`;
  ctx.server = server;
  writeFileSync(join(data, 'server-runtime.json'), JSON.stringify({ pid: process.pid, origin: ctx.origin, serverVersion: active, startedAt: 'one', ownerId: 'one' }));
  t.after(async () => { if (server.listening) await new Promise(ok => server.close(ok)); rmSync(dir, { recursive: true, force: true }); });
  return ctx;
}
async function run(c, args = ['--dry-run'], extra = {}) {
  const result = await new Promise((done, fail) => {
    const child = spawn(process.execPath, [script, ...args], { cwd: c.home, env: {
      ...process.env, HOME: c.home, PATH: `${c.bin}:${process.env.PATH}`, T3_ORIGIN: c.origin, CLI_LOG: c.log, ...extra,
    }, stdio: ['ignore', 'pipe', 'pipe'] });
    let stdout = '', stderr = '';
    child.stdout.on('data', d => stdout += d); child.stderr.on('data', d => stderr += d);
    child.on('error', fail); child.on('close', (code, signal) => done({ code, signal, stdout, stderr }));
    const timeout = setTimeout(() => child.kill('SIGKILL'), 25_000);
    child.on('close', () => clearTimeout(timeout));
  });
  result.calls = existsSync(c.log) ? readFileSync(c.log, 'utf8').trim().split('\n') : [];
  return result;
}
function blocked(r, message) {
  assert.equal(r.code, 75, `${message ?? ''}\n${r.stderr}`);
  assert.deepEqual(r.calls, [], 'T3 CLI must not run');
}

test('lazy HOME fails before any T3 CLI call', async t => {
  const c = await fixture(t); blocked(await run(c, undefined, { LAZY_PATH: c.home }));
  assert.deepEqual(c.hits, []);
});

test('unknown mounts and lazy individual database, sidecar, state and lock files fail closed', async t => {
  for (const name of ['statev2.sqlite', 'statev2.sqlite-wal', 'statev2.sqlite-shm', 'server-owner.sqlite-journal',
    '../runtime/service-state.json', '../runtime/service-serving.lock-journal', '../runtime/service-launcher.lock']) {
    const c = await fixture(t); blocked(await run(c, undefined, { LAZY_PATH: resolve(c.data, name) }), name);
  }
  const c = await fixture(t); blocked(await run(c, undefined, { MOUNT_FAIL: 'yes' }), 'mount check failure');
});

test('server down, wrong environment or wrong version cannot issue a session', async t => {
  const down = await fixture(t); await new Promise(ok => down.server.close(ok)); blocked(await run(down));
  for (const opts of [{ environmentId: 'other' }, { serverVersion: newer }]) {
    const c = await fixture(t, opts); blocked(await run(c));
  }
});

test('selects active executable rather than newer staged version on a healthy dry run', async t => {
  const c = await fixture(t, { threads: [
    { id: 'old', updatedAt: '2020-01-01T00:00:00Z' },
    { id: 'pinned', updatedAt: '2020-01-01T00:00:00Z', pinnedAt: '2020-01-01T00:00:00Z' },
  ] });
  const r = await run(c);
  assert.equal(r.code, 0, r.stderr); assert.match(r.stdout, /threads: 2; to delete: 1/);
  assert.equal(r.calls.length, 2); assert.match(r.calls[0], new RegExp(`^${active.replaceAll('.', '\\.')} auth session issue`));
  assert.match(r.calls[1], new RegExp(`^${active.replaceAll('.', '\\.')} auth session revoke`));
  assert.ok(r.calls.every(s => !s.startsWith(newer)));
});

test('pending update, restart, stopping, missing installation or bad runtime record fails closed', async t => {
  for (const kind of ['pending', 'unknown', 'restart', 'stopping', 'selection lock', 'missing marker', 'version mismatch', 'dead pid']) {
    const c = await fixture(t);
    if (kind === 'pending' || kind === 'unknown') writeFileSync(join(c.rt, 'service-state.json'), JSON.stringify({ activeVersion: active, update: { status: kind } }));
    if (kind === 'restart') writeFileSync(join(c.rt, '.restart-pending'), '');
    if (kind === 'stopping') writeFileSync(join(c.rt, '.service-stopping'), '');
    if (kind === 'selection lock') mkdirSync(join(c.rt, 'service-state.json.selection-lock'));
    if (kind === 'missing marker') rmSync(join(c.rt, 'versions', active, '.install-complete'));
    if (kind === 'version mismatch') writeFileSync(join(c.data, 'server-runtime.json'), JSON.stringify({ pid: process.pid, origin: c.origin, serverVersion: newer }));
    if (kind === 'dead pid') writeFileSync(join(c.data, 'server-runtime.json'), JSON.stringify({ pid: 2147483647, origin: c.origin, serverVersion: active }));
    blocked(await run(c), kind);
  }
});

test('stop or restart during the run prevents both DB cleanup and unsafe revoke', async t => {
  for (const change of ['stop', 'restart', 'update', 'server-replaced']) {
    const c = await fixture(t, { onShell: c => {
      if (change === 'stop' || change === 'restart') writeFileSync(join(c.rt, change === 'stop' ? '.service-stopping' : '.restart-pending'), '');
      if (change === 'update') writeFileSync(join(c.rt, 'service-state.json'), JSON.stringify({ activeVersion: active, update: { status: 'pending' } }));
      if (change === 'server-replaced') writeFileSync(join(c.data, 'server-runtime.json'), JSON.stringify({ pid: process.pid, origin: c.origin, serverVersion: active, startedAt: 'two', ownerId: 'two' }));
    } });
    mkdirSync(join(c.data, 'providers/antigravity'), { recursive: true });
    // An invalid database would make the script fail if cleanAntigravity opened it.
    writeFileSync(join(c.data, 'statev2.sqlite'), 'must not be opened');
    const r = await run(c);
    assert.equal(r.code, 75, `${change}: ${r.stderr}`);
    assert.equal(r.calls.length, 1, `${change}: ${r.calls}`); assert.match(r.calls[0], /auth session issue/);
    assert.match(r.stderr, /skipped session revoke/);
  }
});

test('malformed state, runtime and metadata are retryable and never issue a session', async t => {
  for (const file of ['service-state.json', '../userdata/server-runtime.json']) {
    for (const value of ['null', '[]', '"text"']) {
      const c = await fixture(t); writeFileSync(resolve(c.rt, file), value); blocked(await run(c));
    }
  }
  for (const metadata of [null, [], 'text']) {
    const c = await fixture(t, { metadata }); blocked(await run(c));
  }
  const c = await fixture(t);
  const executable = join(c.rt, 'versions', active, 't3'); rmSync(executable); mkdirSync(executable);
  blocked(await run(c));
});

test('T3CODE_HOME is pinned for issue and revoke and origin is normalized', async t => {
  const c = await fixture(t); c.origin += '/';
  const r = await run(c, undefined, { T3CODE_HOME: join(c.dir, 'unchecked') });
  assert.equal(r.code, 0, r.stderr);
  assert.deepEqual(readFileSync(join(c.home, 'cli-home.log'), 'utf8').trim().split('\n'), [join(c.home, '.t3'), join(c.home, '.t3')]);
});

test('bad websocket ticket responses never dispatch a delete', async t => {
  for (const options of [{ ticketStatus: 500 }, { ticketBody: null }, { ticketBody: {} }]) {
    const c = await fixture(t, { ...options, threads: [{ id: 'old', updatedAt: '2020-01-01T00:00:00Z' }] });
    const r = await run(c, []); assert.equal(r.code, 1, r.stderr);
    assert.equal(c.dispatched.length, 0); assert.equal(r.calls.length, 2);
  }
});

test('lazy provider mounts stop cleanup without removing files', async t => {
  const c = await fixture(t);
  const root = join(c.data, 'providers/antigravity'); mkdirSync(root, { recursive: true });
  const r = await run(c, undefined, { LAZY_PATH: root });
  assert.equal(r.code, 75, r.stderr); assert.equal(r.calls.length, 2);
  assert.match(r.stderr, /temporary or unknown mount/);
});

test('a mount becoming lazy during the run prevents DB access and session revoke', async t => {
  const c = await fixture(t, { onShell: c => writeFileSync(join(c.dir, 'lazy-path'), join(c.data, 'statev2.sqlite-wal')) });
  mkdirSync(join(c.data, 'providers/antigravity'), { recursive: true });
  writeFileSync(join(c.data, 'statev2.sqlite'), 'must not be opened');
  const r = await run(c, undefined, { LAZY_FILE: join(c.dir, 'lazy-path') });
  assert.equal(r.code, 75, r.stderr); assert.equal(r.calls.length, 1);
  assert.match(r.stderr, /skipped session revoke/);
});

test('server disappearing during the run prevents session revoke', async t => {
  const c = await fixture(t, { onShell: c => setTimeout(() => { c.server.close(); c.server.closeAllConnections(); }, 10) });
  const r = await run(c); assert.equal(r.code, 75, r.stderr);
  assert.equal(r.calls.length, 1); assert.match(r.stderr, /skipped session revoke/);
});

test('a committed update and relative --ids file still allow dry-run selection', async t => {
  const c = await fixture(t, { threads: [{ id: 'chosen', updatedAt: '2026-12-18T00:00:00Z' }] });
  writeFileSync(join(c.rt, 'service-state.json'), JSON.stringify({ activeVersion: active, update: { status: 'committed', targetVersion: active } }));
  writeFileSync(join(c.home, 'ids.txt'), 'chosen\n');
  const r = await run(c, ['--dry-run', '--ids', 'ids.txt']);
  assert.equal(r.code, 0, r.stderr); assert.match(r.stdout, /listed 1 of 1/);
});

test('normal cleanup sends thread.delete to a healthy server', async t => {
  const c = await fixture(t, { threads: [{ id: 'old-thread', updatedAt: '2020-01-01T00:00:00Z' }] });
  const r = await run(c, []);
  assert.equal(r.code, 0, r.stderr); assert.match(r.stdout, /deleted 1, failed 0/);
  assert.equal(c.dispatched.length, 1); assert.equal(c.dispatched[0].payload.type, 'thread.delete');
  assert.equal(c.dispatched[0].payload.threadId, 'old-thread'); assert.equal(r.calls.length, 2);
});

test('large cleanups use periodic rather than per-thread readiness checks', async t => {
  const threads = Array.from({ length: 51 }, (_, i) => ({ id: `old-${i}`, updatedAt: '2020-01-01T00:00:00Z' }));
  const c = await fixture(t, { threads });
  const r = await run(c, []); assert.equal(r.code, 0, r.stderr);
  assert.equal(c.dispatched.length, 51); assert.match(r.stdout, /deleted 51, failed 0/);
  assert.ok(c.hits.filter(p => p === '/.well-known/t3/environment').length <= 8, 'readiness checks should be batched');
});

test('normal cleanup preserves live conversation files and removes old deleted ones', async t => {
  const c = await fixture(t);
  const uuid = '12345678-1234-1234-1234-123456789abc', gone = '22345678-1234-1234-1234-123456789abc';
  const folder = join(c.data, 'providers/antigravity/instance/antigravity-acp/conversations');
  mkdirSync(folder, { recursive: true });
  const old = new Date(Date.now() - 7200_000);
  for (const id of [uuid, gone]) { writeFileSync(join(folder, id), 'data'); utimesSync(join(folder, id), old, old); }
  const db = new DatabaseSync(join(c.data, 'statev2.sqlite'));
  const thread = db.prepare('insert into orchestration_v2_projection_threads values (?, ?)');
  thread.run('live', null); thread.run('deleted', '2020-01-01');
  const provider = db.prepare('insert into orchestration_v2_projection_provider_threads values (?, ?, ?, ?, ?)');
  provider.run('antigravity', uuid, 'live', '', ''); provider.run('antigravity', gone, 'deleted', '', '');
  db.close();
  const r = await run(c, []); assert.equal(r.code, 0, r.stderr);
  assert.match(r.stdout, /antigravity: removed 1 entries/); assert.ok(existsSync(join(folder, uuid)));
  assert.ok(!existsSync(join(folder, gone))); assert.equal(r.calls.length, 2);
});
