export interface HealthResponse {
  status: 'ok'
  database: 'ok' | 'unavailable'
  redis: 'ok' | 'unavailable'
}
