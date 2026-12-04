/** 公共业务组件对外的契约类型 */

export interface DataColumn {
  key: string
  label: string
  sortable?: boolean
  align?: 'left' | 'right' | 'center'
  width?: string
  wrap?: boolean
}

export interface FilterSelect {
  key: string
  placeholder: string
  value: string
  options: { label: string; value: string }[]
}

export interface StatHint {
  label: string
  value: string | number
  tone?: 'running' | 'stopped' | 'starting' | 'error' | 'muted'
}
