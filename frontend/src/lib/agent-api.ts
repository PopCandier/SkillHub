/**
 * Agent 同步 API（/api/backend/agents）。
 */
const BASE = '/api/backend'

export interface AgentInfo {
  id: string
  name: string
  kind: string
  skillDirs: { path: string; global?: boolean; default?: boolean }[]
  integration?: string
  path?: string
  found?: boolean
}

export interface SyncResult {
  ok: boolean
  synced?: number
  removed?: number
  errors?: string[]
  index_count?: number
  agentId?: string
  error?: string
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${BASE}${path}`, {
    headers: { 'Content-Type': 'application/json' },
    ...init,
  })
  const text = await res.text()
  let data: any = {}
  try {
    data = text ? JSON.parse(text) : {}
  } catch {
    throw new Error(`HTTP ${res.status}: ${text.slice(0, 120)}`)
  }
  if (!res.ok) throw new Error(data?.error || `HTTP ${res.status}`)
  return data as T
}

export const listAgents = () =>
  request<{ ok: boolean; agents: AgentInfo[] }>('/agents')

export const syncAgent = (agentId: string) =>
  request<SyncResult>('/agents/sync', {
    method: 'POST',
    body: JSON.stringify({ agentId }),
  })

export const unsyncAgent = (agentId: string) =>
  request<SyncResult>('/agents/unsync', {
    method: 'POST',
    body: JSON.stringify({ agentId }),
  })

export const listInstalled = () =>
  request<{ ok: boolean; installed: AgentInfo[] }>('/agents/installed')

export const createCustomAgent = (data: { name: string; skillDir: string; integration: string }) =>
  request<{ ok: boolean; agentId: string }>('/agents/custom', {
    method: 'POST',
    body: JSON.stringify({
      id: data.name.toLowerCase().replace(/\s+/g, '-'),
      name: data.name,
      skillDirs: [{ path: data.skillDir }],
      integration: data.integration,
    }),
  })