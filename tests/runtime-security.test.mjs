// Local hooks and virtual timers only. No OpenCode run or model request.
import assert from 'node:assert/strict';
import { createPlugin, SUBAGENT_TIMEOUT_MS } from '../.opencode/plugins/bounded-subagents/server.js';

assert.equal(SUBAGENT_TIMEOUT_MS, 240000);
for (const value of [0, -1, Infinity, NaN, 1.5, 2147479648])
  assert.throws(() => createPlugin(value), RangeError);

async function harness(plugin = createPlugin()) {
  const hooks = {};
  let interrupted = 0;
  const ctx = {
    tool: { hook: async (name, fn) => { hooks[name] = fn; } },
    session: {
      hook: async (name, fn) => { hooks[name] = fn; },
      wait: async () => {}, get: async () => ({outcome:'succeeded'}),
      context: async () => [{type:'assistant',content:[{type:'text',text:'status: complete\nresult'}]}],
      interrupt: async () => { interrupted++; }
    }
  };
  if (plugin) await plugin.setup(ctx);
  const before = (id, caller='coordinator', target='analyst', tool='subagent') =>
    hooks['execute.before']?.({id, agent:caller, tool, sessionID:'parent', input:{agent:target}});
  const after = (id, role='analyst') => hooks['execute.after']({id, agent:'coordinator', tool:'subagent',
    sessionID:'parent', input:{agent:role}, status:'completed',result:{metadata:{sessionID:'child'}}});
  return {ctx, hooks, before, after, interrupted:()=>interrupted};
}

const h = await harness();
for (const role of ['coordinator','analyst','designer','reviewer']) {
  for (const tool of ['edit','write','patch','apply_patch','shell','execute','webfetch','websearch',
    'opencode_worktree_create','unknown_mcp_tool'])
    await assert.rejects(h.before('denied',role,'analyst',tool),/не разрешён/);
  for (const tool of ['read','skill']) await h.before('safe',role,'analyst',tool);
}
for (const role of ['analyst','designer','reviewer','unknown'])
  await assert.rejects(h.before('child',role),/не разрешён/);
for (const target of ['general','build','coordinator','unknown',undefined])
  await assert.rejects(h.hooks['execute.before']({id:'target',agent:'coordinator',tool:'subagent',sessionID:'p',input:{agent:target}}),/не разрешён/);

const limits=await harness();
await limits.before('analysis'); await limits.after('analysis');
await assert.rejects(limits.before('extra-analysis'),/предел вызовов/);
for (const role of ['designer','reviewer']) {
  for(let n=1;n<=2;n++) {
    await limits.before(role+n,'coordinator',role);
    await limits.after(role+n,role);
  }
  await assert.rejects(limits.before(role+'3','coordinator',role),/предел вызовов.*partial/);
}

// Test the production 240-second deadline instantly, not by sleeping for minutes.
const realSet = globalThis.setTimeout, realClear = globalThis.clearTimeout;
const timers = new Map(); let seq = 0;
globalThis.setTimeout = (fn, ms) => { const id=++seq; timers.set(id,{fn,ms}); return id; };
globalThis.clearTimeout = id => timers.delete(id);
try {
  const t = await harness(); t.ctx.session.wait = () => new Promise(()=>{});
  await t.before('timeout');
  const pending = assert.rejects(t.after('timeout'),/время ожидания.*partial/);
  const deadline = [...timers.values()].find(x=>x.ms===240000);
  assert.ok(deadline, 'production wait deadline must be 240000 ms');
  deadline.fn(); await pending;
  assert.equal(t.interrupted(),1);
  await assert.rejects(t.before('retry','coordinator','reviewer'),/срок.*partial/);

  const stuck = await harness();
  await stuck.before('stuck');
  const queued = assert.rejects(stuck.before('queued','coordinator','reviewer'),/ожидание.*partial/);
  const queue = [...timers.values()].find(x=>x.ms===244000);
  assert.ok(queue); queue.fn(); await queued;

  const cancel = await harness();
  cancel.ctx.session.wait=()=>new Promise(()=>{});
  cancel.ctx.session.interrupt=()=>new Promise(()=>{});
  await cancel.before('cancel');
  const hanging = assert.rejects(cancel.after('cancel'),/время ожидания/);
  [...timers.values()].filter(x=>x.ms===240000).at(-1).fn();
  // Allow catch to schedule the bounded interrupt request.
  for(let i=0;i<5;i++) await Promise.resolve();
  const interrupt=[...timers.values()].filter(x=>x.ms===3000).at(-1);
  assert.ok(interrupt); interrupt.fn(); await hanging;
  await assert.rejects(cancel.before('again','coordinator','reviewer'),/срок/);

  const interrupted = await harness();
  interrupted.ctx.session.get=async()=>({outcome:'interrupted'});
  await interrupted.before('incomplete');
  await assert.rejects(interrupted.after('incomplete'),/без успешного/);
} finally {
  globalThis.setTimeout=realSet; globalThis.clearTimeout=realClear;
}

// Boundary demonstration: no hook cannot block a permission-free dummy tool.
// This does not execute a real tool or prove how third-party extensions behave.
const absent = await harness(null);
assert.equal(absent.hooks['execute.before'],undefined);
assert.equal(absent.hooks['execute.after'],undefined);
await absent.before('dummy','reviewer','analyst','opencode_worktree_create');
let dummyExecutions=0;
async function permissionFreeDummy(runtime) {
  await runtime.before('dummy','reviewer','analyst','opencode_worktree_create');
  dummyExecutions++;
}
await assert.rejects(permissionFreeDummy(h),/не разрешён/);
assert.equal(dummyExecutions,0);
await permissionFreeDummy(absent);
assert.equal(dummyExecutions,1, 'absence of hook leaves no extra barrier for actionless tools');
// Reinitialization loses the old process's lease; this remains a documented risk.
const reloaded = await harness();
await reloaded.before('new-lease','coordinator','reviewer');
console.log('PASS: all-role tool/target bans, 240s wait, 244s queue, 3s interrupt bound, interrupted result rejected; missing/reloaded plugin limitations demonstrated.');
