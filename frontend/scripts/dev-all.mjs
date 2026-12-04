/**
 * 一键启动两个进程：Python Controller + Vite。
 * Ctrl+C 时按进程树清理（Windows 用 taskkill /T /F），避免留下 adapter 孤儿进程。
 *
 * Windows 上不用 shell:true（避免多包一层 cmd.exe），直接 spawn python/npm.cmd。
 */
import { spawn, spawnSync } from 'node:child_process'
import { fileURLToPath } from 'node:url'
import path from 'node:path'

const here = path.dirname(fileURLToPath(import.meta.url))
const webDir = path.resolve(here, '..')
const rootDir = path.resolve(webDir, '..')
const isWin = process.platform === 'win32'
const python = process.env.SKILLHUB_PYTHON || (isWin ? 'python.exe' : 'python3')

const children = []
let shuttingDown = false

function launch(name, command, args, cwd) {
  const child = spawn(command, args, {
    cwd,
    stdio: ['ignore', 'pipe', 'pipe'],
    detached: !isWin,  // Windows 不用 detached（避免独立进程组）
    env: process.env,
  })
  children.push({ name, child })

  const prefix = `[${name}] `
  const forward = (stream, target) => {
    let buffer = ''
    stream.setEncoding('utf8')
    stream.on('data', (chunk) => {
      buffer += chunk
      let index
      while ((index = buffer.indexOf('\n')) >= 0) {
        target.write(prefix + buffer.slice(0, index) + '\n')
        buffer = buffer.slice(index + 1)
      }
    })
  }
  forward(child.stdout, process.stdout)
  forward(child.stderr, process.stderr)

  child.on('exit', (code, signal) => {
    if (shuttingDown) return
    console.log(`${prefix}进程退出（code=${code} signal=${signal}）`)
    shutdown(code ?? 1)
  })
  return child
}

function stopChild(child) {
  if (!child || child.exitCode !== null) return
  if (isWin) {
    // taskkill /T 杀整棵进程树（包括 adapter 子进程）
    spawnSync('taskkill', ['/pid', String(child.pid), '/T', '/F'], { stdio: 'ignore' })
  } else {
    try {
      process.kill(-child.pid, 'SIGINT')
    } catch {
      try { child.kill('SIGINT') } catch { /* ignore */ }
    }
  }
}

function shutdown(code = 0) {
  if (shuttingDown) return
  shuttingDown = true
  for (const { child } of children) stopChild(child)
  // 给进程一点时间退出，然后强制退出
  setTimeout(() => process.exit(code), 800)
}

// 确保任何退出路径都清理子进程
process.on('SIGINT', () => shutdown(0))
process.on('SIGTERM', () => shutdown(0))
process.on('exit', () => {
  if (!shuttingDown) {
    for (const { child } of children) stopChild(child)
  }
})

console.log(`workspace : ${rootDir}`)
launch('api', python, [path.join('backend', 'main.py')], rootDir)
launch('web', isWin ? 'npm.cmd' : 'npm', ['run', 'dev'], webDir)