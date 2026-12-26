import { readFile } from 'node:fs/promises'
import { compileFromFile } from 'json-schema-to-typescript'

const generated = await compileFromFile('video-spec.schema.json', { maxItems: -1 })
const committed = await readFile('src/video-spec.generated.ts', 'utf8')
if (generated.replaceAll('\r\n', '\n') !== committed.replaceAll('\r\n', '\n')) {
  console.error('VideoSpec types are out of date. Run pnpm --filter @mother-baby/video-contracts generate.')
  process.exitCode = 1
}
