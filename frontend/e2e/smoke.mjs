/**
 * 端到端冒烟：真浏览器把主要页面点一遍并断言界面结果。
 *
 * 覆盖那些单测/类型检查发现不了的问题（漏 import、目录被当成 Adapter、
 * 相对路径解析失败、按钮点了没反应等）。
 *
 * 用法：
 *   npm run e2e                 # 自己拉起 Controller(:8300) 与前端(:5199)
 *   npm run e2e -- --keep       # 跑完不关服务（调试用）
 *   npm run e2e -- --web http://localhost:5273 --api http://127.0.0.1:8300
 *
 * 浏览器默认找系统 Edge/Chrome，可用 --browser 指定可执行文件路径。
 */
import { spawn } from 'node:child_process'
import { existsSync } from 'node:fs'
import { dirname, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'
import puppeteer from 'puppeteer-core'

const HERE = dirname(fileURLToPath(import.meta.url))
const FRONTEND = resolve(HERE, '..')
const ROOT = resolve(FRONTEND, '..')

const args = process.argv.slice(2)
const flag = (name) => args.includes(`--${name}`)
const opt = (name, fallback = '') => {
  const i = args.indexOf(`--${name}`)
  return i >= 0 && args[i + 1] ? args[i + 1] : fallback
}

const API = opt('api', 'http://127.0.0.1:8300')
const WEB = opt('web', 'http://localhost:5199')
const KEEP = flag('keep')

const BROWSERS = [
  opt('browser', ''),
  'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe',
  'C:/Program Files/Microsoft/Edge/Application/msedge.exe',
  'C:/Program Files/Google/Chrome/Application/chrome.exe',
  '/usr/bin/google-chrome',
  '/usr/bin/chromium',
].filter(Boolean)

const children = []
const results = []
const sleep = (ms) => new Promise((r) => setTimeout(r, ms))

function findBrowser() {
  return BROWSERS.find((p) => existsSync(p)) ?? ''
}

function start(cmd, cmdArgs, cwd) {
  // Windows 下用一条命令行 + shell，避免参数转义告警
  const child =
    process.platform === 'win32'
      ? spawn([cmd, ...cmdArgs].join(' '), { cwd, shell: true, stdio: 'ignore' })
      : spawn(cmd, cmdArgs, { cwd, stdio: 'ignore' })
  children.push(child)
  return child
}

async function waitFor(url, timeoutMs, label) {
  const started = Date.now()
  while (Date.now() - started < timeoutMs) {
    try {
      const res = await fetch(url, { signal: AbortSignal.timeout(3000) })
      if (res.ok) return true
    } catch {
      /* 还没起来 */
    }
    await sleep(500)
  }
  throw new Error(`${label} 未在 ${timeoutMs / 1000}s 内就绪：${url}`)
}

function check(name, ok, detail = '') {
  results.push({ name, ok, detail })
  console.log(`${ok ? '  ok  ' : ' FAIL '} ${name}${detail ? ` — ${detail}` : ''}`)
}

async function main() {
  const browserPath = findBrowser()
  if (!browserPath) throw new Error('找不到 Edge/Chrome，用 --browser 指定路径')

  let spawned = false
  try {
    await fetch(`${API}/api/backend/health`, { signal: AbortSignal.timeout(1500) })
    console.log('复用已运行的 Controller')
  } catch {
    console.log('启动 Controller…')
    start('python', ['backend/main.py'], ROOT)
    spawned = true
  }
  await waitFor(`${API}/api/backend/health`, 40000, 'Controller')

  try {
    await fetch(WEB, { signal: AbortSignal.timeout(1500) })
    console.log('复用已运行的前端')
  } catch {
    console.log('启动前端…')
    start('npx', ['vite', '--port', '5199', '--strictPort'], FRONTEND)
    spawned = true
  }
  await waitFor(WEB, 40000, '前端')

  const browser = await puppeteer.launch({
    executablePath: browserPath,
    headless: 'new',
    args: ['--disable-gpu', '--no-first-run'],
    defaultViewport: { width: 1600, height: 950 },
  })
  const page = await browser.newPage()
  const errors = []
  page.on('pageerror', (e) => errors.push(String(e.message)))
  page.on('console', (m) => {
    if (/Failed to resolve component/i.test(m.text())) errors.push(m.text())
  })

  // 直接注入登录态，跳过 mock 登录
  await page.evaluateOnNewDocument(() => {
    localStorage.setItem(
      'skillhub.session',
      JSON.stringify({ username: 'admin', displayName: 'Admin', role: '平台管理员' }),
    )
  })

  const go = async (path, wait = 4000) => {
    await page
      .goto(`${WEB}${path}`, { waitUntil: 'domcontentloaded', timeout: 60000 })
      .catch(() => {})
    await sleep(wait)
  }

  /* ── 1. 工作台：不轮询，手动刷新 ── */
  await go('/dashboard')
  check('工作台标题', (await page.$eval('h1', (el) => el.innerText)) === '工作台')
  const stamp1 = await page.$eval('body', (b) => (b.innerText.match(/最后更新 [\d:]+/) || [''])[0])
  await sleep(6500)
  const stamp2 = await page.$eval('body', (b) => (b.innerText.match(/最后更新 [\d:]+/) || [''])[0])
  check('工作台不自动轮询', stamp1 !== '' && stamp1 === stamp2, `${stamp1} → ${stamp2}`)
  check('工作台无报错', errors.length === 0, errors.slice(0, 2).join(' | '))

  /* ── 2. Adapter 列表：_composite 不能出现 ── */
  await go('/adapters')
  const adapterText = await page.$eval('body', (b) => b.innerText)
  check('Adapter 列表有数据', adapterText.length > 200)
  check('Adapter 列表不含 _composite', !/_composite|(^|\s)composite(\s|$)/m.test(adapterText))

  /* ── 3. Skill 列表与组合详情 ── */
  await go('/skills')
  const compositeId = await page.evaluate(async (web) => {
    // 组合 Skill 存在 config/skills 里，读 Host API（前端同源）
    const res = await fetch(`${web}/api/host/config/skills`).catch(() => null)
    if (!res?.ok) return ''
    const data = await res.json().catch(() => ({}))
    const list = Array.isArray(data) ? data : (data.items ?? data.skills ?? [])
    return list.find((s) => s.type === 'composite')?.id ?? ''
  }, WEB)

  if (compositeId) {
    await go(`/skills/${compositeId}`, 6000)
    const tabs = await page.$$eval('[role="tab"]', (els) => els.map((e) => e.innerText.trim()))
    check('组合详情有工作区页签', tabs.some((t) => t.startsWith('工作区')), tabs.join(' / '))
    check('组合详情无「未关联 Adapter」', !(await page.$eval('body', (b) => b.innerText)).includes('未关联 Adapter'))

    const wsTab = await page.$('[role="tab"][value="workspace"], [role="tab"]:nth-child(6)')
    const wsHandle = await page.$$('[role="tab"]')
    for (const tab of wsHandle) {
      const text = await tab.evaluate((el) => el.innerText)
      if (text.trim().startsWith('工作区')) {
        await tab.click()
        break
      }
    }
    await sleep(2500)
    const wsText = await page.$eval('body', (b) => b.innerText)
    check('组合工作区有上传按钮', wsText.includes('上传') && wsText.includes('工作区占用'))
    check('组合工作区不显示配额', !wsText.includes('配额'))
  } else {
    check('存在组合 Skill', false, '没有可用的组合 Skill，跳过该组断言')
  }

  /* ── 4. 组合编辑页回填 ── */
  if (compositeId) {
    await go(`/skills/create-composite?id=${encodeURIComponent(compositeId)}`, 8000)
    const title = await page.$eval('h1', (el) => el.innerText)
    check('编辑页标题正确', title.includes('编辑组合 Skill'), title)
    const keyDisabled = await page.$eval('#c-key', (el) => el.disabled)
    check('编辑时标识只读', keyDisabled === true)
    const graph = await page.evaluate(() => ({
      nodes: document.querySelectorAll('.vue-flow__node').length,
      edges: document.querySelectorAll('.vue-flow__edge').length,
    }))
    check('画布回填了节点与连线', graph.nodes >= 3 && graph.edges >= 1, JSON.stringify(graph))
    check('编辑页没有底部返回按钮', !(await page.$eval('body', (b) => b.innerText)).includes('返回列表'))
  }

  /* ── 5. 任务记录：单天选择 ── */
  await go('/tasks', 6000)
  const hasDay = await page.$('input[type="date"]')
  check('任务页有单天日期选择', !!hasDay)
  const rangeGone = !(await page.$eval('body', (b) => b.innerText)).includes('最近 7 天')
  check('任务页已移除近 N 天选项', rangeGone)

  /* ── 6. 设置：平台限制即时生效提示 ── */
  await go('/settings', 6000)
  const navHandles = await page.$$('nav button')
  for (const item of navHandles) {
    const text = await item.evaluate((el) => el.innerText)
    if (text.includes('运行默认值')) {
      await item.click()
      break
    }
  }
  await sleep(1500)
  const settingsText = await page.$eval('body', (b) => b.innerText)
  check('设置页有平台限制区块', settingsText.includes('平台限制'))
  check('设置页提示即时生效', settingsText.includes('无需重启 Controller'))
  check('设置页有预览上限', !!(await page.$('#preview-max')))

  /* ── 7. 组合画布：结束节点的回调配置 ── */
  console.log('> 组合画布回调配置')
  if (compositeId) {
    await go(`/skills/create-composite?id=${encodeURIComponent(compositeId)}`, 8000)
    const returnBox = await page.evaluate(() => {
      const el = document.querySelector('.vue-flow__node[data-id="node-return"]')
      if (!el) return null
      const r = el.getBoundingClientRect()
      return { x: r.x + 30, y: r.y + r.height / 2 }
    })
    if (returnBox) {
      await page.mouse.click(returnBox.x, returnBox.y)
      await sleep(1200)
    }
    const sheetText = await page.evaluate(() => {
      const sheet = document.querySelector('[data-slot="sheet-content"]')
      return sheet ? sheet.innerText.replace(/\s+/g, ' ') : ''
    })
    check('结束节点有回调配置', sheetText.includes('结束回调'), sheetText.slice(0, 120))
    check(
      '回调分成功/失败两组',
      sheetText.includes('on_complete') && sheetText.includes('on_error'),
    )
  }

  /* ── 8. 组合任务详情：链路聚合 ── */
  console.log('> 组合任务链路')
  const compositeTaskId = await page.evaluate(async (web) => {
    const today = new Date()
    const day = `${today.getFullYear()}-${String(today.getMonth() + 1).padStart(2, '0')}-${String(today.getDate()).padStart(2, '0')}`
    const res = await fetch(`${web}/api/backend/tasks?day=${day}`).catch(() => null)
    if (!res?.ok) return ''
    const data = await res.json().catch(() => ({}))
    return (data.tasks || []).find((t) => t.type === 'composite')?.id ?? ''
  }, WEB)

  if (compositeTaskId) {
    await go('/tasks', 6000)
    const opened = await page.evaluate((id) => {
      const row = [...document.querySelectorAll('tbody tr')].find((tr) =>
        tr.innerText.includes(id),
      )
      if (!row) return false
      row.click()
      return true
    }, compositeTaskId)
    await sleep(1500)
    const chain = await page.evaluate(() => {
      const sheet = document.querySelector('[data-slot="sheet-content"]')
      return sheet ? sheet.innerText.replace(/\s+/g, ' ') : ''
    })
    check('组合任务详情有执行链路', opened && chain.includes('执行链路'), compositeTaskId)
  } else {
    console.log('  (今天没有组合任务记录，跳过链路断言)')
  }

  check('全流程无页面报错', errors.length === 0, errors.slice(0, 3).join(' | '))

  await browser.close()
}

main()
  .then(() => {
    const failed = results.filter((r) => !r.ok)
    console.log(`\n${results.length - failed.length}/${results.length} 通过`)
    if (failed.length) {
      console.log('失败项：')
      for (const f of failed) console.log(` - ${f.name}${f.detail ? ` (${f.detail})` : ''}`)
    }
    process.exitCode = failed.length ? 1 : 0
  })
  .catch((err) => {
    console.error('E2E 失败：', err.message)
    process.exitCode = 1
  })
  .finally(() => {
    if (KEEP) return
    for (const child of children) {
      if (child.killed || child.exitCode !== null) continue
      try {
        if (process.platform === 'win32') {
          spawn('taskkill', ['/PID', String(child.pid), '/T', '/F'], { stdio: 'ignore' })
        } else {
          child.kill('SIGTERM')
        }
      } catch {
        /* 忽略清理失败 */
      }
    }
  })
