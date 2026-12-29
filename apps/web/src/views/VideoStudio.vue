<script setup lang="ts">
import { Player } from '@remotion/player'
import { DemoVideo } from '@mother-baby/video-engine'
import type { VideoSpec } from '@mother-baby/video-contracts'
import { createElement } from 'react'
import { createRoot, type Root } from 'react-dom/client'
import type { AnyZodObject } from 'remotion'
import { nextTick, onMounted, onUnmounted, ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import { getAssetPreview } from '../api/assets'
import { listProjects, type Project } from '../api/content'
import { errorMessage } from '../api/errors'
import { renderAction, renderedVideo, renderJobs, startRender, videoSpec, videoStatus, watchRenderJob, type RenderJob, type VideoStatus } from '../api/video'

const channelId = String(useRoute().params.channelId)
const projects = ref<Project[]>([])
const projectId = ref('')
const jobs = ref<RenderJob[]>([])
const status = ref<VideoStatus | null>(null)
const loading = ref(false)
const busy = ref('')
const error = ref('')
const streamError = ref('')
const notice = ref('')
const playerElement = ref<HTMLElement | null>(null)
const videoUrl = ref('')
let root: Root | undefined
let assetUrls: string[] = []
let timer: number | undefined
const streams = new Map<string, AbortController>()
let generation = 0
let disposed = false

const statusLabels: Record<VideoStatus['state'] | RenderJob['status'], string> = {
  not_rendered: 'Chưa render',
  queued: 'Đang chờ',
  running: 'Đang render',
  cancelling: 'Đang hủy',
  cancelled: 'Đã hủy',
  succeeded: 'Hoàn tất',
  failed: 'Thất bại',
  in_review: 'Chờ duyệt',
  approved: 'Đã duyệt',
  stale: 'Không còn hợp lệ',
}

const active = (job: RenderJob) => ['queued', 'running', 'cancelling'].includes(job.status)

function clearStreams(): void {
  streams.forEach((controller) => controller.abort())
  streams.clear()
}

function clearPreview(): void {
  root?.unmount()
  root = undefined
  assetUrls.forEach(URL.revokeObjectURL)
  assetUrls = []
  if (videoUrl.value) URL.revokeObjectURL(videoUrl.value)
  videoUrl.value = ''
}

onMounted(async () => {
  try {
    projects.value = (await listProjects(channelId))
      .filter((project) => !project.deletedAt && project.status === 'assets')
    projectId.value = projects.value[0]?.id ?? ''
  } catch (reason) {
    error.value = errorMessage(reason)
  }
})

onUnmounted(() => {
  disposed = true
  generation++
  if (timer !== undefined) window.clearTimeout(timer)
  clearStreams()
  clearPreview()
})

watch(projectId, async (id) => {
  generation++
  loading.value = false
  if (timer !== undefined) window.clearTimeout(timer)
  clearStreams()
  clearPreview()
  jobs.value = []
  status.value = null
  error.value = ''
  streamError.value = ''
  notice.value = ''
  if (id) await loadJobs(id)
})

async function loadJobs(id = projectId.value): Promise<void> {
  if (!id) return
  try {
    const [next, nextStatus] = await Promise.all([renderJobs(channelId, id), videoStatus(channelId, id)])
    if (disposed || projectId.value !== id) return
    jobs.value = next
    status.value = nextStatus
    if (timer !== undefined) window.clearTimeout(timer)
    for (const [jobId, controller] of streams) {
      if (!next.some((job) => job.id === jobId && active(job))) {
        controller.abort()
        streams.delete(jobId)
      }
    }
    for (const job of next.filter(active)) {
      if (streams.has(job.id)) continue
      const controller = new AbortController()
      streams.set(job.id, controller)
      void watchRenderJob(channelId, id, job.id, controller.signal, (update) => {
        if (disposed || projectId.value !== id) return
        streamError.value = ''
        jobs.value = jobs.value.map((item) => item.id === update.id ? update : item)
        if (status.value?.jobId === update.id && (
          update.status === 'queued' || update.status === 'running' || update.status === 'cancelling'
        )) status.value.state = update.status
        if (!active(update)) void loadJobs(id)
      }).catch((reason: unknown) => {
        if (!controller.signal.aborted && !disposed && projectId.value === id) {
          streamError.value = `Mất kết nối theo dõi render: ${errorMessage(reason)}`
        }
      }).finally(() => {
        if (streams.get(job.id) === controller) streams.delete(job.id)
        if (!controller.signal.aborted && !disposed && projectId.value === id) {
          timer = window.setTimeout(() => { void loadJobs(id) }, 2500)
        }
      })
    }
  } catch (reason) {
    if (!disposed && projectId.value === id) error.value = errorMessage(reason)
  }
}

async function preview(): Promise<void> {
  const id = projectId.value
  const request = ++generation
  clearPreview()
  loading.value = true
  error.value = ''
  const urls: string[] = []
  try {
    const spec = await videoSpec(channelId, id)
    for (const [ref, asset] of Object.entries(spec.assets)) {
      const url = await getAssetPreview(channelId, id, ref)
      urls.push(url)
      asset.path = url
    }
    if (disposed || request !== generation) return
    assetUrls = urls.splice(0)
    await nextTick()
    if (disposed || request !== generation) return
    if (!playerElement.value) throw new Error('Không thể mở trình xem trước.')
    root = createRoot(playerElement.value)
    root.render(createElement(Player<AnyZodObject, { spec: VideoSpec }>, {
      component: DemoVideo,
      inputProps: { spec },
      durationInFrames: Math.round(spec.output.durationMs * spec.output.fps / 1000),
      compositionWidth: spec.output.width,
      compositionHeight: spec.output.height,
      fps: spec.output.fps,
      controls: true,
      style: { width: '100%', maxWidth: 360, aspectRatio: '9 / 16' },
    }))
  } catch (reason) {
    if (!disposed && request === generation) error.value = errorMessage(reason)
  } finally {
    urls.forEach(URL.revokeObjectURL)
    if (!disposed && request === generation) loading.value = false
  }
}

async function run(action: 'start' | 'retry' | 'rerender' | 'approve' | 'cancel', job?: RenderJob): Promise<void> {
  const id = projectId.value
  busy.value = job?.id ?? action
  error.value = ''
  notice.value = ''
  try {
    if (action === 'start') await startRender(channelId, id)
    else if (job) await renderAction(channelId, id, job.id, action)
    if (projectId.value !== id) return
    notice.value = action === 'approve'
      ? 'Đã ghi nhận duyệt video.'
      : action === 'cancel' ? 'Đã yêu cầu hủy render.' : 'Đã xếp hàng render.'
    await loadJobs(id)
  } catch (reason) {
    if (projectId.value === id) error.value = errorMessage(reason)
    await loadJobs(id)
  } finally {
    busy.value = ''
  }
}

async function showVideo(job: RenderJob): Promise<void> {
  const id = projectId.value
  busy.value = job.id
  error.value = ''
  try {
    const url = await renderedVideo(channelId, id, job.id)
    if (disposed || projectId.value !== id) {
      URL.revokeObjectURL(url)
      return
    }
    if (videoUrl.value) URL.revokeObjectURL(videoUrl.value)
    videoUrl.value = url
  } catch (reason) {
    if (!disposed && projectId.value === id) error.value = errorMessage(reason)
  } finally {
    busy.value = ''
  }
}
</script>

<template>
  <section class="page video-studio">
    <header class="page-heading video-studio-heading">
      <div>
        <p class="eyebrow">
          Content Studio / Video Studio
        </p>
        <h1>Video Studio</h1>
        <p>Xem trước dữ liệu đã duyệt, render MP4 và duyệt thành phẩm.</p>
      </div>
      <label class="asset-project-select">Dự án
        <select
          v-model="projectId"
          :disabled="loading || !projects.length"
        >
          <option value="">Chọn dự án</option>
          <option
            v-for="project in projects"
            :key="project.id"
            :value="project.id"
          >{{ project.title }}</option>
        </select>
      </label>
    </header>
    <p
      v-if="error"
      class="error"
      role="alert"
    >
      {{ error }}
    </p>
    <p
      v-if="streamError"
      class="error"
      role="alert"
    >
      {{ streamError }}
    </p>
    <p
      v-if="notice"
      class="success"
      role="status"
    >
      {{ notice }}
    </p>
    <p
      v-if="!projects.length"
      class="empty"
    >
      Chưa có dự án ở giai đoạn asset.
    </p>
    <template v-if="projectId">
      <section
        v-if="status"
        class="card video-readiness"
      >
        <div>
          <p class="eyebrow">
            Render Status
          </p>
          <strong>{{ statusLabels[status.state] }}</strong>
        </div>
        <span
          class="badge"
          :class="status.publishable ? 'badge-success' : 'badge-warning'"
        >
          {{ status.publishable ? 'Đủ điều kiện' : 'Chưa đủ điều kiện' }}
        </span>
      </section>
      <div class="actions video-actions video-toolbar">
        <button
          class="secondary"
          :disabled="loading || !!busy"
          @click="preview"
        >
          {{ loading ? 'Đang tải…' : 'Xem trước' }}
        </button>
        <button
          class="secondary"
          :disabled="!!busy"
          @click="loadJobs()"
        >
          Làm mới trạng thái
        </button>
        <button
          :disabled="!!busy || jobs.some(active)"
          @click="run('start')"
        >
          Render MP4
        </button>
      </div>
      <div class="video-grid">
        <div class="card">
          <h2>Xem trước</h2>
          <div ref="playerElement" />
          <video
            v-if="videoUrl"
            :src="videoUrl"
            controls
            class="video-output"
          />
          <a
            v-if="videoUrl"
            :href="videoUrl"
            download="video.mp4"
          >Tải MP4</a>
        </div>
        <div class="card">
          <h2>Lịch sử render</h2>
          <p
            v-if="!jobs.length"
            class="empty"
          >
            Chưa có render job.
          </p>
          <div
            v-for="job in jobs"
            :key="job.id"
            class="video-job"
          >
            <strong>{{ statusLabels[job.status] }} · {{ job.progressPct }}%</strong>
            <p>{{ new Date(job.createdAt).toLocaleString('vi-VN') }} · lần {{ job.attempt }}/{{ job.maxAttempts }}</p>
            <p
              v-if="job.errorMessage"
              class="error"
            >
              Lỗi {{ job.errorCode }}: {{ job.errorMessage }}
            </p>
            <p>Thời gian: {{ job.renderSeconds ?? '—' }} giây · Chi phí: {{ job.costAmount === null ? (job.costRatePerMinute === null ? 'Chưa cấu hình' : 'Chưa xác định') : `${job.costAmount} ${job.currency}` }}</p>
            <p v-if="job.output">
              MP4: {{ (job.output.durationMs / 1000).toFixed(2) }} giây · {{ (job.output.sizeBytes / 1024 / 1024).toFixed(2) }} MB
            </p>
            <p v-if="job.reviewedBy">
              Đã được duyệt
            </p>
            <div class="actions video-actions">
              <button
                v-if="job.status === 'queued' || job.status === 'running'"
                class="small secondary"
                :disabled="!!busy"
                @click="run('cancel', job)"
              >
                Hủy render
              </button>
              <button
                v-if="job.status === 'succeeded'"
                class="small secondary"
                :disabled="!!busy"
                @click="showVideo(job)"
              >
                Xem MP4
              </button>
              <button
                v-if="job.status === 'succeeded' && !job.reviewedBy"
                class="small secondary"
                :disabled="!!busy"
                @click="run('approve', job)"
              >
                Duyệt
              </button>
              <button
                v-if="job.status === 'succeeded'"
                class="small secondary"
                :disabled="!!busy"
                @click="run('rerender', job)"
              >
                Render lại bản này
              </button>
              <button
                v-if="job.status === 'failed' && (job.errorCode === 4 || job.errorCode === 5) && job.attempt < job.maxAttempts"
                class="small secondary"
                :disabled="!!busy"
                @click="run('retry', job)"
              >
                Thử lại
              </button>
            </div>
          </div>
        </div>
      </div>
    </template>
  </section>
</template>
