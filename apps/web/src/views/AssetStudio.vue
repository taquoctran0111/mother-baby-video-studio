<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import type { VoiceProfile } from '@mother-baby/shared-types'
import {
  getAssetPreview, generateSceneImage, generateSceneVoice, listAssets, listAssetJobs,
  listProviderUsage, listSubtitleTracks, retryAssetJob, reviewAsset, saveSubtitleTrack,
  uploadAsset, type Asset, type AssetJob, type ProviderUsage, type SubtitleCue, type SubtitleTrack,
} from '../api/assets'
import { listResources } from '../api/channels'
import { errorMessage } from '../api/errors'
import {
  listProjects, listVersions, moveToAssets,
  type Project, type ScriptVersion, type Scene,
} from '../api/content'

const channelId = String(useRoute().params.channelId)
const projects = ref<Project[]>([])
const projectId = ref('')
const voices = ref<VoiceProfile[]>([])
const voiceId = ref('')
const assets = ref<Asset[]>([])
const jobs = ref<AssetJob[]>([])
const usages = ref<ProviderUsage[]>([])
const tracks = ref<SubtitleTrack[]>([])
const versions = ref<ScriptVersion[]>([])
const visualBriefs = ref<Record<string, string>>({})
const previews = ref<Record<string, string>>({})
const cueDrafts = ref<Record<string, SubtitleCue[]>>({})
const loading = ref(true)
const busy = ref('')
const error = ref('')
const notice = ref('')
const uploadLicense = ref('')
const uploadFile = ref<File | null>(null)
const project = computed(() => projects.value.find((item) => item.id === projectId.value) ?? null)
const currentVersion = computed(() => versions.value.find(
  (version) => version.id === project.value?.currentScriptVersionId && version.status === 'approved',
) ?? versions.value.find((version) => version.status === 'approved') ?? null)
const scenes = computed(() => currentVersion.value?.scenes ?? [])
const readyForGeneration = computed(() => project.value?.status === 'assets')
const approvedImages = computed(() => assets.value.filter((asset) => asset.type === 'image' && asset.status === 'approved').length)
const approvedAudio = computed(() => assets.value.filter((asset) => asset.type === 'audio' && asset.status === 'approved').length)
const subtitleCount = computed(() => tracks.value.length)
const readySceneCount = computed(() => scenes.value.filter((scene) => sceneReady(scene)).length)
let pollTimer: number | undefined

onMounted(async () => {
  loading.value = true
  try {
    const [projectList, voiceList] = await Promise.all([
      listProjects(channelId),
      listResources(channelId, 'voice-profiles'),
    ])
    projects.value = projectList.filter(
      (item) => !item.deletedAt && (item.status === 'approved' || item.status === 'assets'),
    )
    voices.value = voiceList.filter((voice) =>
      voice.provider === 'elevenlabs'
        && ['vi', 'vi-vn'].includes(voice.language.toLowerCase())
        && voice.gender === 'female'
        && voice.accent === 'northern',
    )
    voiceId.value = voices.value.find((voice) => voice.isDefault)?.id ?? voices.value[0]?.id ?? ''
    projectId.value = projects.value[0]?.id ?? ''
  } catch (reason) {
    error.value = errorMessage(reason)
  } finally {
    loading.value = false
  }
})

onUnmounted(() => {
  if (pollTimer !== undefined) window.clearTimeout(pollTimer)
  Object.values(previews.value).forEach(URL.revokeObjectURL)
})

watch(projectId, async (nextId) => {
  if (pollTimer !== undefined) window.clearTimeout(pollTimer)
  Object.values(previews.value).forEach(URL.revokeObjectURL)
  previews.value = {}
  assets.value = []
  jobs.value = []
  tracks.value = []
  usages.value = []
  versions.value = []
  visualBriefs.value = {}
  cueDrafts.value = {}
  if (nextId) await loadWorkspace()
})

async function loadWorkspace(): Promise<void> {
  if (!projectId.value) return
  try {
    const [nextAssets, nextJobs, nextUsages, nextTracks, nextVersions] = await Promise.all([
      listAssets(channelId, projectId.value),
      listAssetJobs(channelId, projectId.value),
      listProviderUsage(channelId, projectId.value),
      listSubtitleTracks(channelId, projectId.value),
      listVersions(channelId, projectId.value),
    ])
    assets.value = nextAssets
    jobs.value = nextJobs
    usages.value = nextUsages
    tracks.value = nextTracks
    versions.value = nextVersions
    const approvedVersion = nextVersions.find(
      (version) => version.id === project.value?.currentScriptVersionId && version.status === 'approved',
    ) ?? nextVersions.find((version) => version.status === 'approved')
    if (approvedVersion) {
      for (const scene of approvedVersion.scenes) {
        if (!(scene.id in visualBriefs.value)) {
          visualBriefs.value[scene.id] = scene.visualBrief
            || 'Minh họa trung tính mẹ và bé trong sinh hoạt thường ngày.'
        }
      }
    }
    for (const track of nextTracks) {
      if (!(track.audioAssetId in cueDrafts.value)) {
        cueDrafts.value[track.audioAssetId] = track.cues.map((cue) => ({ ...cue }))
      }
    }
    const missing = nextAssets.filter((asset) => !(asset.id in previews.value))
    const results = await Promise.allSettled(
      missing.map((asset) => getAssetPreview(channelId, projectId.value, asset.id)),
    )
    results.forEach((result, index) => {
      if (result.status === 'fulfilled') previews.value[missing[index].id] = result.value
    })
    if (results.some((result) => result.status === 'rejected')) {
      error.value = 'Một số file asset chưa tải được. Hãy thử tải lại.'
    }
    if (nextJobs.some((job) => job.status === 'queued' || job.status === 'running')) schedulePoll()
  } catch (reason) {
    error.value = errorMessage(reason)
  }
}

function schedulePoll(): void {
  if (pollTimer !== undefined) window.clearTimeout(pollTimer)
  pollTimer = window.setTimeout(async () => {
    await loadWorkspace()
  }, 2500)
}

async function startAssetStage(): Promise<void> {
  if (!project.value) return
  busy.value = 'stage'
  error.value = ''
  try {
    await moveToAssets(channelId, project.value.id)
    projects.value = projects.value.map((item) =>
      item.id === project.value?.id ? { ...item, status: 'assets' } : item,
    )
    notice.value = 'Kịch bản đã duyệt được chuyển sang giai đoạn asset.'
  } catch (reason) {
    error.value = errorMessage(reason)
  } finally {
    busy.value = ''
  }
}

function sceneAssets(scene: Scene, kind: Asset['type']): Asset[] {
  return assets.value
    .filter((asset) => asset.sceneId === scene.id && asset.type === kind)
    .sort((left, right) => right.createdAt.localeCompare(left.createdAt))
}

function sceneReady(scene: Scene): boolean {
  const approvedAudio = sceneAssets(scene, 'audio').find((asset) => asset.status === 'approved')
  return sceneAssets(scene, 'image').some((asset) => asset.status === 'approved')
    && Boolean(approvedAudio && tracks.value.some((track) => track.audioAssetId === approvedAudio.id))
}

function sceneJob(scene: Scene, kind: AssetJob['type']): AssetJob | undefined {
  return jobs.value.find(
    (job) => job.type === kind && job.input.sceneId === scene.id
      && (job.status === 'queued' || job.status === 'running'),
  )
}

async function generate(scene: Scene, kind: 'image' | 'voice'): Promise<void> {
  if (!project.value) return
  const key = `${kind}:${scene.id}`
  busy.value = key
  error.value = ''
  notice.value = ''
  try {
    if (kind === 'image') {
      await generateSceneImage(
        channelId, project.value.id, scene.id, visualBriefs.value[scene.id] ?? scene.visualBrief,
      )
    } else {
      if (!voiceId.value) throw new Error('Hãy tạo voice profile ElevenLabs tiếng Việt cho channel.')
      await generateSceneVoice(channelId, project.value.id, scene.id, voiceId.value)
    }
    notice.value = kind === 'image'
      ? `Đã xếp hàng tạo ảnh riêng cho scene ${scene.orderNo}.`
      : `Đã xếp hàng tạo audio riêng cho scene ${scene.orderNo}.`
    await loadWorkspace()
  } catch (reason) {
    error.value = errorMessage(reason)
  } finally {
    busy.value = ''
  }
}

async function runReview(asset: Asset, status: 'approved' | 'rejected'): Promise<void> {
  if (!project.value) return
  busy.value = asset.id
  error.value = ''
  try {
    await reviewAsset(channelId, project.value.id, asset.id, status)
    notice.value = status === 'approved' ? 'Asset đã được duyệt.' : 'Asset đã bị từ chối.'
    await loadWorkspace()
  } catch (reason) {
    error.value = errorMessage(reason)
  } finally {
    busy.value = ''
  }
}

async function retry(job: AssetJob): Promise<void> {
  if (!project.value) return
  busy.value = job.id
  error.value = ''
  try {
    await retryAssetJob(channelId, project.value.id, job.id)
    notice.value = 'Đã xếp hàng retry; lần gọi provider mới sẽ được tính chi phí riêng.'
    await loadWorkspace()
  } catch (reason) {
    error.value = errorMessage(reason)
  } finally {
    busy.value = ''
  }
}

function updateFile(event: Event): void {
  const target = event.target
  uploadFile.value = target instanceof HTMLInputElement ? target.files?.[0] ?? null : null
}

async function upload(): Promise<void> {
  if (!project.value || !uploadFile.value) return
  busy.value = 'upload'
  error.value = ''
  try {
    await uploadAsset(channelId, project.value.id, uploadFile.value, uploadLicense.value)
    uploadFile.value = null
    uploadLicense.value = ''
    notice.value = 'Asset đã được lưu vào thư viện và đang chờ review.'
    await loadWorkspace()
  } catch (reason) {
    error.value = errorMessage(reason)
  } finally {
    busy.value = ''
  }
}

function addCue(audioAssetId: string): void {
  const cues = cueDrafts.value[audioAssetId] ?? []
  const startMs = cues[cues.length - 1]?.endMs ?? 0
  cueDrafts.value[audioAssetId] = [...cues, { startMs, endMs: startMs + 1000, text: '' }]
}

function removeCue(audioAssetId: string, index: number): void {
  cueDrafts.value[audioAssetId]?.splice(index, 1)
}

async function saveCues(audioAssetId: string): Promise<void> {
  if (!project.value) return
  busy.value = `subtitles:${audioAssetId}`
  error.value = ''
  try {
    const track = await saveSubtitleTrack(
      channelId, project.value.id, audioAssetId, cueDrafts.value[audioAssetId] ?? [],
    )
    tracks.value = tracks.value.map((item) => item.id === track.id ? track : item)
    notice.value = 'Đã lưu phụ đề chỉnh sửa thủ công.'
  } catch (reason) {
    error.value = errorMessage(reason)
  } finally {
    busy.value = ''
  }
}

function subtitleTrack(asset: Asset): SubtitleTrack | undefined {
  return tracks.value.find((track) => track.audioAssetId === asset.id)
}

function formatCost(record: ProviderUsage): string {
  return record.costAmount === null ? 'Chưa xác định' : `${record.costAmount} ${record.currency}`
}
</script>

<template>
  <main class="page asset-studio">
    <header class="page-heading">
      <div>
        <p class="eyebrow">
          Asset & Voice
        </p>
        <h1>Thư viện hình ảnh, giọng đọc & phụ đề</h1>
        <p>Tạo lại từng scene độc lập. Ảnh AI không chứa chữ; chữ hiển thị được dựng riêng.</p>
      </div>
      <label class="asset-project-select">Dự án
        <select
          v-model="projectId"
          :disabled="loading || !projects.length"
        >
          <option
            v-for="item in projects"
            :key="item.id"
            :value="item.id"
          >
            {{ item.title }} · {{ item.status }}
          </option>
        </select>
      </label>
    </header>

    <p
      v-if="loading"
      class="card"
    >
      Đang tải thư viện asset…
    </p>
    <template v-else-if="project">
      <p
        v-if="error"
        role="alert"
        class="error"
      >
        {{ error }}
      </p>
      <p
        v-if="notice"
        class="success"
      >
        {{ notice }}
      </p>
      <section
        v-if="scenes.length"
        class="asset-overview card"
      >
        <div class="asset-overview-stats">
          <div><span>Total Scenes</span><strong>{{ scenes.length }}</strong></div>
          <div><span>Image Approved</span><strong>{{ approvedImages }} / {{ scenes.length }}</strong></div>
          <div><span>Audio Approved</span><strong>{{ approvedAudio }} / {{ scenes.length }}</strong></div>
          <div><span>Subtitle Available</span><strong>{{ subtitleCount }} / {{ scenes.length }}</strong></div>
          <div class="asset-stat-primary">
            <span>Scenes Ready for Video</span><strong>{{ readySceneCount }} / {{ scenes.length }}</strong>
          </div>
        </div>
        <div class="asset-progress">
          <div><span>Tiến độ hoàn thiện tài nguyên</span><strong>{{ Math.round(readySceneCount / scenes.length * 100) }}%</strong></div>
          <span class="progress-track"><span :style="{ width: `${readySceneCount / scenes.length * 100}%` }" /></span>
        </div>
        <nav
          class="asset-scene-jump"
          aria-label="Chọn nhanh scene"
        >
          <span>Chọn nhanh Scene:</span>
          <a
            v-for="scene in scenes"
            :key="scene.id"
            :href="`#asset-scene-${scene.id}`"
            :class="{ 'scene-ready': sceneReady(scene) }"
          >{{ String(scene.orderNo).padStart(2, '0') }} · {{ sceneReady(scene) ? 'Ready' : 'Pending' }}</a>
        </nav>
      </section>
      <section
        v-if="project.status === 'approved'"
        class="card asset-stage-callout"
      >
        <div>
          <h2>Kịch bản đã duyệt</h2>
          <p>Chuyển dự án sang giai đoạn asset trước khi tạo hoặc tải media.</p>
        </div>
        <button
          :disabled="busy === 'stage'"
          @click="startAssetStage"
        >
          {{ busy === 'stage' ? 'Đang chuyển…' : 'Bắt đầu sản xuất asset' }}
        </button>
      </section>

      <section class="card asset-toolbar">
        <label v-if="voices.length">Giọng nữ miền Bắc (cấu hình channel)
          <select v-model="voiceId">
            <option
              v-for="voice in voices"
              :key="voice.id"
              :value="voice.id"
            >
              {{ voice.name }}{{ voice.isDefault ? ' · mặc định' : '' }}
            </option>
          </select>
        </label>
        <p
          v-else
          class="empty"
        >
          Chưa có voice profile ElevenLabs khai báo nữ, miền Bắc, tiếng Việt.
          <RouterLink :to="`/c/${channelId}/voice`">Cấu hình giọng đọc</RouterLink>.
        </p>
        <form
          class="asset-upload-form"
          @submit.prevent="upload"
        >
          <label>Tải PNG hoặc WAV có quyền sử dụng
            <input
              type="file"
              accept="image/png,audio/wav"
              @change="updateFile"
            >
          </label>
          <label>License / quyền sở hữu
            <input
              v-model="uploadLicense"
              required
              minlength="5"
              maxlength="1000"
              placeholder="Ví dụ: Ảnh do channel tự tạo"
            >
          </label>
          <button :disabled="busy === 'upload' || !uploadFile || !readyForGeneration">
            {{ busy === 'upload' ? 'Đang tải…' : 'Tải vào thư viện' }}
          </button>
        </form>
      </section>

      <section class="asset-scene-list">
        <article
          v-for="scene in scenes"
          :id="`asset-scene-${scene.id}`"
          :key="scene.id"
          class="card asset-scene"
        >
          <header class="asset-scene-heading">
            <div>
              <p class="eyebrow">
                Scene {{ scene.orderNo }}
              </p>
              <h2>{{ scene.narrationText }}</h2>
              <p
                v-if="scene.visualBrief"
                class="empty"
              >
                {{ scene.visualBrief }}
              </p>
              <label class="scene-prompt">Mô tả ảnh (không tạo chữ)
                <textarea
                  v-model="visualBriefs[scene.id]"
                  maxlength="2000"
                  rows="2"
                />
              </label>
            </div>
            <div class="actions">
              <button
                :disabled="!readyForGeneration || !!sceneJob(scene, 'image') || busy === `image:${scene.id}`"
                @click="generate(scene, 'image')"
              >
                {{ sceneAssets(scene, 'image').length ? 'Tạo lại ảnh scene' : 'Tạo ảnh scene' }}
              </button>
              <button
                class="secondary"
                :disabled="!readyForGeneration || !voices.length || !!sceneJob(scene, 'tts') || busy === `voice:${scene.id}`"
                @click="generate(scene, 'voice')"
              >
                {{ sceneAssets(scene, 'audio').length ? 'Tạo lại audio scene' : 'Tạo audio scene' }}
              </button>
            </div>
          </header>
          <p
            v-if="sceneJob(scene, 'image') || sceneJob(scene, 'tts')"
            class="badge"
          >
            {{ sceneJob(scene, 'image') ? 'Đang tạo ảnh…' : 'Đang tạo audio…' }}
          </p>
          <div class="asset-media-grid">
            <section
              v-for="asset in sceneAssets(scene, 'image')"
              :key="asset.id"
              class="asset-preview"
            >
              <img
                v-if="previews[asset.id]"
                :src="previews[asset.id]"
                :alt="`Ảnh scene ${scene.orderNo}`"
              >
              <p>{{ asset.status }} · {{ asset.width }}×{{ asset.height }} · {{ asset.provider }}</p>
              <p class="empty">
                {{ asset.licenseNote }}
              </p>
              <div class="actions">
                <button
                  class="small"
                  :disabled="busy === asset.id"
                  @click="runReview(asset, 'approved')"
                >
                  Duyệt
                </button>
                <button
                  class="danger small"
                  :disabled="busy === asset.id"
                  @click="runReview(asset, 'rejected')"
                >
                  Từ chối
                </button>
              </div>
            </section>
            <section
              v-for="asset in sceneAssets(scene, 'audio')"
              :key="asset.id"
              class="asset-preview"
            >
              <audio
                v-if="previews[asset.id]"
                :src="previews[asset.id]"
                controls
                preload="metadata"
              />
              <p>{{ asset.status }} · {{ (asset.durationMs ?? 0) / 1000 }} giây · {{ asset.provider }}</p>
              <div class="actions">
                <button
                  class="small"
                  :disabled="busy === asset.id"
                  @click="runReview(asset, 'approved')"
                >
                  Duyệt
                </button>
                <button
                  class="danger small"
                  :disabled="busy === asset.id"
                  @click="runReview(asset, 'rejected')"
                >
                  Từ chối
                </button>
              </div>
              <div
                v-if="subtitleTrack(asset)"
                class="subtitle-editor"
              >
                <h3>Phụ đề · {{ subtitleTrack(asset)?.source === 'manual' ? 'đã chỉnh tay' : 'theo alignment' }}</h3>
                <div
                  v-for="(cue, index) in cueDrafts[asset.id] ?? []"
                  :key="index"
                  class="subtitle-cue"
                >
                  <label>Bắt đầu (ms)<input
                    v-model.number="cue.startMs"
                    type="number"
                    min="0"
                  ></label>
                  <label>Kết thúc (ms)<input
                    v-model.number="cue.endMs"
                    type="number"
                    min="1"
                  ></label>
                  <label>Nội dung<input
                    v-model="cue.text"
                    maxlength="200"
                  ></label>
                  <button
                    class="danger small"
                    type="button"
                    @click="removeCue(asset.id, index)"
                  >
                    Xóa
                  </button>
                </div>
                <div class="actions">
                  <button
                    class="secondary small"
                    @click="addCue(asset.id)"
                  >
                    Thêm đoạn
                  </button>
                  <button
                    class="small"
                    :disabled="busy === `subtitles:${asset.id}`"
                    @click="saveCues(asset.id)"
                  >
                    Lưu phụ đề
                  </button>
                </div>
              </div>
            </section>
          </div>
        </article>
        <p
          v-if="!scenes.length"
          class="card empty"
        >
          Dự án này chưa có phiên bản kịch bản được duyệt.
        </p>
      </section>

      <section class="resource-layout asset-bottom">
        <section class="card">
          <h2>Asset chưa gắn scene / thư viện</h2>
          <p
            v-if="!assets.some((asset) => !asset.sceneId)"
            class="empty"
          >
            Chưa có asset dùng chung.
          </p>
          <div
            v-for="asset in assets.filter((item) => !item.sceneId)"
            :key="asset.id"
            class="asset-library-item"
          >
            <img
              v-if="asset.type === 'image' && previews[asset.id]"
              :src="previews[asset.id]"
              alt="Asset thư viện"
            >
            <audio
              v-else-if="asset.type === 'audio' && previews[asset.id]"
              :src="previews[asset.id]"
              controls
            />
            <div><strong>{{ asset.type }} · {{ asset.status }}</strong><p>{{ asset.licenseNote }}</p></div>
            <div class="actions">
              <button
                class="small"
                @click="runReview(asset, 'approved')"
              >
                Duyệt
              </button>
              <button
                class="danger small"
                @click="runReview(asset, 'rejected')"
              >
                Từ chối
              </button>
            </div>
          </div>
        </section>
        <section class="card">
          <h2>Provider usage & production cost</h2>
          <p
            v-if="!usages.length"
            class="empty"
          >
            Chưa có lần gọi provider.
          </p>
          <ul
            v-else
            class="item-list"
          >
            <li
              v-for="usage in usages"
              :key="usage.id"
            >
              <span>{{ usage.provider }} · {{ usage.kind }} · {{ usage.status }}</span>
              <strong>{{ formatCost(usage) }}</strong>
            </li>
          </ul>
        </section>
      </section>

      <section
        v-if="jobs.some((job) => job.status === 'failed')"
        class="card resource-section"
      >
        <h2>Tác vụ lỗi</h2>
        <ul class="item-list">
          <li
            v-for="job in jobs.filter((item) => item.status === 'failed')"
            :key="job.id"
          >
            <span>{{ job.type }} · lần {{ job.attempt }}/{{ job.maxAttempts }} · {{ job.errorMessage }}</span>
            <button
              class="secondary small"
              :disabled="busy === job.id || job.attempt >= job.maxAttempts"
              @click="retry(job)"
            >
              Retry (có thể phát sinh chi phí)
            </button>
          </li>
        </ul>
      </section>
    </template>
    <p
      v-else-if="!loading"
      class="card empty"
    >
      Chưa có dự án ở trạng thái đã duyệt. Hãy duyệt kịch bản trong Content Studio trước.
    </p>
  </main>
</template>
