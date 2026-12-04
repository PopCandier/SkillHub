/**
 * Host API 垃圾站流程自测（不碰真实 adapter）：
 *   建临时 plugin → 脚手架（含 @profile）→ 放入垃圾站 → 列表 → 恢复 → 直接删除
 *
 * 用法：node scripts/test-trash.mjs
 * 需要先启动 host api：node server/index.mjs（或 npm run dev）
 */
const BASE = process.env.HOST_API ?? 'http://127.0.0.1:5275/api/host'
const ID = '__smoke-trash'

async function call(path, { method = 'GET', body } = {}) {
  const res = await fetch(`${BASE}${path}`, {
    method,
    headers: { 'Content-Type': 'application/json' },
    body: body === undefined ? undefined : JSON.stringify(body),
  })
  let data = null
  try {
    data = await res.json()
  } catch {
    data = null
  }
  return { status: res.status, data }
}

function fail(step, detail) {
  console.error(`\n[FAIL] ${step}`)
  console.error(JSON.stringify(detail, null, 2))
  process.exitCode = 1
  throw new Error(step)
}

async function main() {
  // 清掉上次残留（目录 + 垃圾站条目）
  await call(`/plugins/${ID}/remove`, { method: 'POST', body: { mode: 'delete' } })
  const leftovers = await call('/plugins/trash')
  for (const item of leftovers.data?.entries ?? []) {
    if (item.adapterId === ID) {
      await call(`/plugins/trash/${item.entry}/purge`, { method: 'POST', body: {} })
    }
  }

  const scaffold = await call(`/plugins/${ID}/scaffold`, {
    method: 'POST',
    body: {
      profile: {
        name: 'Smoke Adapter',
        description: '垃圾站自测',
        version: '0.0.1',
        runtime: 'embedded',
        python: '3.11',
      },
    },
  })
  if (!scaffold.data?.ok || !scaffold.data.created.includes('adapter.py')) {
    fail('scaffold 失败', scaffold)
  }
  console.log('[1/6] scaffold   created =', scaffold.data.created)

  const again = await call(`/plugins/${ID}/scaffold`, {
    method: 'POST',
    body: { profile: { name: 'X' } },
  })
  if (!again.data?.existed || again.data.created.length) fail('重复脚手架应标记 existed', again)
  console.log('[2/6] scaffold#2 existed =', again.data.existed)

  // 写一条平台记录
  const record = {
    id: ID,
    name: 'Smoke Adapter',
    description: '垃圾站自测',
    environmentId: 'env_0b4ouk',
    runtimeType: 'embedded',
    projectPath: `plugin/${ID}`,
  }
  const saved = await call(`/config/adapters/${ID}`, { method: 'PUT', body: record })
  if (!saved.data?.ok) fail('写配置失败', saved)
  console.log('[3/6] config     written')

  const trashed = await call(`/plugins/${ID}/remove`, { method: 'POST', body: { mode: 'trash' } })
  if (!trashed.data?.ok || !trashed.data.trashed) fail('放入垃圾站失败', trashed)
  console.log('[4/6] trash      entry =', trashed.data.entry)

  const list = await call('/plugins/trash')
  const entry = (list.data?.entries ?? []).find((item) => item.adapterId === ID)
  if (!entry) fail('垃圾站列表里没有条目', list.data)
  console.log('[5/6] list       found =', entry.entry, 'records =', entry.records)

  const restored = await call(`/plugins/trash/${entry.entry}/restore`, {
    method: 'POST',
    body: {},
  })
  if (!restored.data?.ok) fail('恢复失败', restored)
  const configAfter = await call(`/config/adapters/${ID}`)
  if (configAfter.data?.id !== ID || configAfter.data?.environmentId !== 'env_0b4ouk') {
    fail('恢复后配置记录不完整', configAfter.data)
  }
  console.log('[6/6] restore    ok，记录已还原')

  const deleted = await call(`/plugins/${ID}/remove`, { method: 'POST', body: { mode: 'delete' } })
  if (!deleted.data?.ok || !deleted.data.deleted) fail('直接删除失败', deleted)

  const finalList = await call('/plugins/trash')
  if ((finalList.data?.entries ?? []).some((item) => item.adapterId === ID)) {
    fail('直接删除后垃圾站仍有条目', finalList.data)
  }
  const gone = await call(`/config/adapters/${ID}`)
  if (gone.status !== 404) fail('直接删除后配置记录仍在', gone)

  console.log('\n[OK] 垃圾站流程通过')
}

main().catch((err) => {
  console.error(err.message)
  process.exitCode = 1
})