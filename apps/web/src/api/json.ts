import type { JsonValue } from '@mother-baby/shared-types'

function isJsonValue(value: unknown): value is JsonValue {
  if (value === null || typeof value === 'string' || typeof value === 'boolean') return true
  if (typeof value === 'number') return Number.isFinite(value)
  if (Array.isArray(value)) return value.every(isJsonValue)
  return typeof value === 'object' && Object.values(value).every(isJsonValue)
}

export function parseJsonObject(text: string): Record<string, JsonValue> {
  const parsed: unknown = JSON.parse(text)
  if (!isJsonObject(parsed)) {
    throw new Error('Dữ liệu JSON phải là một object hợp lệ.')
  }
  return parsed
}

function isJsonObject(value: unknown): value is Record<string, JsonValue> {
  return value !== null && typeof value === 'object'
    && !Array.isArray(value) && Object.values(value).every(isJsonValue)
}
