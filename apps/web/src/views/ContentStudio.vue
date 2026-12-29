<script setup lang="ts">
import { isAxiosError } from 'axios'
import { computed, nextTick, onMounted, onUnmounted, ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import {
  createClaim, createProject, decideVersion, generateScript, getJob, listClaims, listProjects,
  listJobs, listSources, listVersions, moveToAssets, researchProject, reviewClaim, saveVersion, updateProject,
  deleteProject, startAutoPipeline,
  type AiJob, type Claim, type Project, type ProjectStatus, type Scene, type ScriptVersion, type Source,
} from '../api/content'
import { errorMessage } from '../api/errors'
import { useAuthStore } from '../stores/authStore'
import { useChannelStore } from '../stores/channelStore'
import StatusBadge from '../components/content-workflow/StatusBadge.vue'
import WorkflowStepper from '../components/content-workflow/WorkflowStepper.vue'

const channelId = String(useRoute().params.channelId)
const auth = useAuthStore()
const channelStore = useChannelStore()
const projects = ref<Project[]>([])
const selectedId = ref('')
const sources = ref<Source[]>([])
const claims = ref<Claim[]>([])
const versions = ref<ScriptVersion[]>([])
const jobs = ref<AiJob[]>([])
const activeJob = ref<AiJob | null>(null)
const selectedVersionId = ref('')
const selectedClaimId = ref('')
const inspectedSourceId = ref('')
const selectedSceneIndex = ref(0)
const loading = ref(true)
const busy = ref(false)
const error = ref('')
const notice = ref('')
const taskError = ref('')
const activeTab = ref<'idea' | 'sources' | 'claims' | 'script'>('idea')
const projectSearch = ref('')
const projectStatusFilter = ref<ProjectStatus | 'all' | 'deleted'>('all')
const sourceSearch = ref('')
const claimSearch = ref('')
const claimStatusFilter = ref<Claim['status'] | 'all'>('all')
const claimCarouselIndex = ref(0)
const ideaFormOpen = ref(false)
const taskCenterOpen = ref(false)
const claimFormOpen = ref(false)
const showUnsavedDialog = ref(false)
const showAssetsDialog = ref(false)
const showRejectDialog = ref(false)
const reviewComment = ref('')
const pendingProjectId = ref('')
const currentTime = ref(Date.now())
const projectForm = ref({ title: '', topic: '', idea: '', targetDurationSec: 60 })
const newProject = ref({ title: '', topic: '', idea: '', targetDurationSec: 60 })
const seedUrls = ref('')
const selectedSourceId = ref('')
const claimText = ref('')
const claimQuote = ref('')
const draftTitle = ref('')
const draftScenes = ref<Scene[]>([])
interface ToastItem {
  id: number
  type: 'success' | 'error'
  message: string
}
const toasts = ref<ToastItem[]>([])
let toastSequence = 0
const autoDialogOpen = ref(false)
const autoForm = ref({ topic: '', targetDurationSec: 60 })
const autoRun = ref<{ projectId: string; status: AiJob['status']; startedAt: number } | null>(null)
const resultProjectId = ref('')
const deleteTarget = ref<Project | null>(null)
let autoPollTimer: number | undefined
let disposed = false
let pollTimer: number | undefined
let pollAttempts = 0
let clockTimer: number | undefined

const selectedProject = computed(() => projects.value.find((item) => item.id === selectedId.value) ?? null)
const resultProject = computed(() => projects.value.find((item) => item.id === resultProjectId.value) ?? null)
const isAutoProject = computed(() => selectedProject.value?.creationMode === 'auto')
const isDeletedProject = computed(() => Boolean(selectedProject.value?.deletedAt))
const activeProjectCount = computed(() => projects.value.filter((project) => !project.deletedAt).length)
const autoRunProject = computed(() => projects.value.find((item) => item.id === autoRun.value?.projectId) ?? null)
const autoRunStage = computed(() => autoRun.value?.status === 'running'
  ? 'Đang tạo ý tưởng, tìm nguồn và viết kịch bản nháp…'
  : 'Đang chờ worker xử lý…')
const autoRunElapsed = computed(() => autoRun.value ? formatElapsed(autoRun.value.startedAt) : '')
const scriptEmptyMessage = computed(() => {
  if (!isAutoProject.value) return 'Chưa có version. Tạo kịch bản từ ít nhất một claim đã xác nhận.'
  if (autoRun.value?.projectId === selectedId.value) return 'Đang tự động tạo kịch bản, vui lòng chờ…'
  const failed = jobs.value.find((job) => job.type === 'pipeline' && job.status === 'failed')
  return `Chưa có kịch bản.${failed?.errorMessage ? ` Lỗi: ${failed.errorMessage}.` : ''} Nếu tạo tự động không thành công, hãy xóa dự án và tạo lại.`
})
const selectedVersion = computed(() => versions.value.find((item) => item.id === selectedVersionId.value) ?? null)
const totalDuration = computed(() => draftScenes.value.reduce((sum, scene) => sum + scene.estDurationMs, 0))
const approvedClaims = computed(() => claims.value.filter((claim) => claim.status === 'supported'))
const selectedClaim = computed(() => claims.value.find((claim) => claim.id === selectedClaimId.value) ?? null)
const inspectedSource = computed(() => sources.value.find((source) => source.id === inspectedSourceId.value) ?? null)
const claimsForInspectedSource = computed(() => inspectedSource.value
  ? claims.value.filter((claim) => claim.sources.some((evidence) => evidence.id === inspectedSource.value?.id))
  : [])
const selectedScene = computed(() => draftScenes.value[selectedSceneIndex.value] ?? null)
const selectedSceneClaims = computed(() => selectedScene.value
  ? selectedScene.value.claimIds.flatMap((claimId) => {
    const claim = claims.value.find((item) => item.id === claimId)
    return claim ? [{
      claim,
      evidence: claim.sources.map((item) => ({
        ...item,
        source: sources.value.find((source) => source.id === item.id),
      })),
    }] : []
  })
  : [])
const role = computed(() => channelStore.channels.find((channel) => channel.id === channelId)?.role)
const canCreate = computed(() => role.value === 'editor' || role.value === 'owner')
const canEdit = computed(() => canCreate.value && !isDeletedProject.value)
const canReview = computed(() => !isDeletedProject.value && (role.value === 'reviewer' || role.value === 'owner'))
const filteredProjects = computed(() => {
  const query = projectSearch.value.trim().toLocaleLowerCase()
  const filter = projectStatusFilter.value
  return projects.value
    .filter((project) => filter === 'all'
      || (filter === 'deleted' ? Boolean(project.deletedAt) : !project.deletedAt && project.status === filter))
    .filter((project) => !query || `${project.title} ${project.topic}`.toLocaleLowerCase().includes(query))
    .sort((a, b) => Number(Boolean(a.deletedAt)) - Number(Boolean(b.deletedAt))
      || b.updatedAt.localeCompare(a.updatedAt))
})
const filteredSources = computed(() => {
  const query = sourceSearch.value.trim().toLocaleLowerCase()
  return sources.value.filter((source) =>
    !query || `${source.title} ${source.publisher} ${source.url}`.toLocaleLowerCase().includes(query))
})
const filteredClaims = computed(() => {
  const query = claimSearch.value.trim().toLocaleLowerCase()
  return claims.value.filter((claim) =>
    (claimStatusFilter.value === 'all' || claim.status === claimStatusFilter.value)
    && (!query || claim.text.toLocaleLowerCase().includes(query)))
})
watch(filteredClaims, (nextClaims) => {
  if (!nextClaims.length) {
    claimCarouselIndex.value = 0
    return
  }
  const selectedIndex = nextClaims.findIndex((claim) => claim.id === selectedClaimId.value)
  claimCarouselIndex.value = selectedIndex >= 0 ? selectedIndex : 0
  selectedClaimId.value = nextClaims[claimCarouselIndex.value].id
}, { immediate: true })
const projectDirty = computed(() => Boolean(selectedProject.value && (
  projectForm.value.title !== selectedProject.value.title
  || projectForm.value.topic !== selectedProject.value.topic
  || projectForm.value.idea !== selectedProject.value.idea
  || projectForm.value.targetDurationSec !== selectedProject.value.targetDurationSec
)))
const scriptDirty = computed(() => Boolean(selectedVersion.value && (
  draftTitle.value !== selectedVersion.value.title
  || JSON.stringify(draftScenes.value) !== JSON.stringify(selectedVersion.value.scenes)
)))
const hasUnsavedChanges = computed(() => projectDirty.value || scriptDirty.value)
const stageOrder: ProjectStatus[] = ['idea', 'research', 'script_draft', 'in_review', 'approved', 'assets']
const projectTabs = computed(() => isAutoProject.value
  ? [{ id: 'script', label: `Script & Approval (${versions.value.length})`, icon: 'description' }] as const
  : [
    { id: 'idea', label: 'Idea', icon: 'lightbulb' },
    { id: 'sources', label: `Sources (${sources.value.length})`, icon: 'menu_book' },
    { id: 'claims', label: `Claims (${claims.value.length})`, icon: 'fact_check' },
    { id: 'script', label: `Script & Approval (${versions.value.length})`, icon: 'description' },
  ] as const)
const channelName = computed(() => channelStore.channels.find((channel) => channel.id === channelId)?.name ?? '')
const selectedClaimEvidence = computed(() => (selectedClaim.value?.sources ?? []).map((evidence) => ({
  ...evidence,
  source: sources.value.find((source) => source.id === evidence.id),
})))
const selectedClaimScenes = computed(() => selectedClaim.value ? claimScenes(selectedClaim.value.id) : [])
const approvalChecks = computed(() => {
  const sceneCountValid = draftScenes.value.length >= 6 && draftScenes.value.length <= 10
  const durationValid = totalDuration.value >= 60_000 && totalDuration.value <= 90_000
  const everySceneHasClaim = draftScenes.value.length > 0 && draftScenes.value.every((scene) => scene.claimIds.length > 0)
  const usedClaimIds = [...new Set(draftScenes.value.flatMap((scene) => scene.claimIds))]
  const usedClaims = claims.value.filter((claim) => usedClaimIds.includes(claim.id))
  const evidenceValid = usedClaimIds.length > 0
    && usedClaims.length === usedClaimIds.length
    && usedClaims.every((claim) => claim.status === 'supported' && claim.sources.some((evidence) => {
      const source = sources.value.find((item) => item.id === evidence.id)
      return source?.credibility === 'trusted' && sourceContainsQuote(source, evidence.quote)
    }))
  return [
    { label: 'Số lượng scene: 6–10', passed: sceneCountValid, detail: `${draftScenes.value.length} scene` },
    { label: 'Thời lượng: 60–90 giây', passed: durationValid, detail: `${(totalDuration.value / 1000).toFixed(1)} giây` },
    { label: 'Mỗi scene có claim liên kết', passed: everySceneHasClaim, detail: everySceneHasClaim ? 'Đã liên kết' : 'Còn scene chưa gắn claim' },
    { label: 'Claim đã xác nhận và có chứng cứ đáng tin cậy', passed: evidenceValid, detail: evidenceValid ? `${usedClaims.length} claim hợp lệ` : 'Kiểm tra trạng thái và trích dẫn nguồn' },
  ]
})
const approvalReady = computed(() => approvalChecks.value.every((check) => check.passed))
const activeJobDuration = computed(() => {
  if (!activeJob.value) return ''
  const elapsed = Math.max(0, Math.floor((currentTime.value - Date.parse(activeJob.value.createdAt)) / 1000))
  return `${Math.floor(elapsed / 60)}:${String(elapsed % 60).padStart(2, '0')}`
})
const claimsByStatus = computed(() => ({
  total: claims.value.length,
  verified: claims.value.filter((claim) => claim.status === 'supported').length,
  pending: claims.value.filter((claim) => claim.status === 'needs_review').length,
  unsupported: claims.value.filter((claim) => claim.status === 'unsupported').length,
}))

function stageProgress(status: ProjectStatus, creationMode: 'manual' | 'auto' = 'manual'): number {
  if (creationMode === 'auto') {
    if (status === 'idea' || status === 'research') return 25
    if (status === 'script_draft') return 70
    if (status === 'in_review') return 85
    if (status === 'approved') return 100
    if (status === 'assets') return 100
  }
  return (stageOrder.indexOf(status) + 1) / stageOrder.length * 100
}

function relativeTime(value: string): string {
  const minutes = Math.max(0, Math.floor((currentTime.value - Date.parse(value)) / 60_000))
  if (minutes < 1) return 'Vừa xong'
  if (minutes < 60) return `${minutes} phút trước`
  if (minutes < 1440) return `${Math.floor(minutes / 60)} giờ trước`
  if (minutes < 43_200) return `${Math.floor(minutes / 1440)} ngày trước`
  return new Date(value).toLocaleDateString()
}

function shortCode(prefix: string, id: string): string {
  return `${prefix}-${id.slice(0, 6).toUpperCase()}`
}

function normalizedSourceQuote(value: string): string {
  return value.normalize('NFC').replace(/\s+/g, ' ').trim().toLocaleLowerCase()
}

function sourceContainsQuote(source: Source | undefined, quote: string): boolean {
  if (!source) return false
  const normalizedQuote = normalizedSourceQuote(quote)
  if (!normalizedQuote) return false
  if (normalizedSourceQuote(source.excerpt).includes(normalizedQuote)) return true
  const cleaned = source.metadata?.cleanedArticle
  if (!cleaned || typeof cleaned !== 'object' || !('paragraphs' in cleaned)) return false
  const paragraphs = (cleaned as { paragraphs?: unknown }).paragraphs
  if (!Array.isArray(paragraphs)) return false
  return paragraphs.some((paragraph) => {
    if (!paragraph || typeof paragraph !== 'object' || !('text' in paragraph)) return false
    return typeof paragraph.text === 'string'
      && normalizedSourceQuote(paragraph.text).includes(normalizedQuote)
  })
}

function formatElapsed(startedAt: number): string {
  const elapsed = Math.max(0, Math.floor((currentTime.value - startedAt) / 1000))
  return `${Math.floor(elapsed / 60)}:${String(elapsed % 60).padStart(2, '0')}`
}

function pushToast(type: 'success' | 'error', message: string): void {
  if (!message.trim()) return
  const id = ++toastSequence
  toasts.value.push({ id, type, message })
  window.setTimeout(() => {
    toasts.value = toasts.value.filter((toast) => toast.id !== id)
  }, type === 'error' ? 7000 : 4500)
}

function dismissToast(id: number): void {
  toasts.value = toasts.value.filter((toast) => toast.id !== id)
}

// The refs are cleared so that an identical follow-up message raises a new toast.
watch(error, (message) => {
  if (!message) return
  pushToast('error', message)
  error.value = ''
})
watch(notice, (message) => {
  if (!message) return
  pushToast('success', message)
  notice.value = ''
})

function claimScenes(claimId: string): string[] {
  return draftScenes.value
    .filter((scene) => scene.claimIds.includes(claimId))
    .map((scene) => `Scene ${String(scene.orderNo).padStart(2, '0')}`)
}

function claimSummaryLine(claim: Claim): string {
  const scenes = claimScenes(claim.id)
  const publisher = claim.sources
    .map((evidence) => sources.value.find((source) => source.id === evidence.id)?.publisher)
    .find(Boolean)
  if (!claim.sources.length) return `${scenes.length ? scenes.join(', ') : 'Chưa liên kết Scene'} · Không có trích dẫn hợp lệ`
  return `${scenes.length ? `Liên kết: ${scenes.join(', ')}` : 'Chưa liên kết Scene'} · Nguồn: ${publisher ?? claim.sources[0].title}`
}

function formatClock(value: string): string {
  return new Date(value).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', hour12: false })
}

onMounted(async () => {
  clockTimer = window.setInterval(() => { currentTime.value = Date.now() }, 1000)
  window.addEventListener('beforeunload', warnBeforeUnload)
  await loadProjects()
  await resumeAutoRun()
})
onUnmounted(() => {
  disposed = true
  if (pollTimer !== undefined) window.clearTimeout(pollTimer)
  if (autoPollTimer !== undefined) window.clearTimeout(autoPollTimer)
  if (clockTimer !== undefined) window.clearInterval(clockTimer)
  window.removeEventListener('beforeunload', warnBeforeUnload)
})

watch(selectedId, async (projectId) => {
  jobs.value = []
  activeJob.value = null
  sources.value = []
  claims.value = []
  versions.value = []
  draftScenes.value = []
  selectedVersionId.value = ''
  if (!projectId) return
  syncProjectForm()
  activeTab.value = selectedProject.value?.creationMode === 'auto' ? 'script' : 'idea'
  await loadWorkspace()
})
watch(selectedVersion, (version) => {
  if (!version) return
  draftTitle.value = version.title
  draftScenes.value = version.scenes.map((scene) => ({
    ...scene,
    onScreenText: scene.narrationText,
    claimIds: [...scene.claimIds],
  }))
  void nextTick(autoSizeSceneTextareas)
})

function syncProjectForm(): void {
  const project = selectedProject.value
  if (project) projectForm.value = {
    title: project.title,
    topic: project.topic,
    idea: project.idea,
    targetDurationSec: project.targetDurationSec,
  }
}

async function loadProjects(): Promise<void> {
  loading.value = true
  error.value = ''
  try {
    projects.value = await listProjects(channelId)
  } catch (reason) {
    error.value = errorMessage(reason)
  } finally {
    loading.value = false
  }
}

function warnBeforeUnload(event: BeforeUnloadEvent): void {
  if (!hasUnsavedChanges.value) return
  event.preventDefault()
  event.returnValue = ''
}

function selectProject(projectId: string): void {
  if (projectId === selectedId.value) return
  if (hasUnsavedChanges.value) {
    pendingProjectId.value = projectId
    showUnsavedDialog.value = true
    return
  }
  selectedId.value = projectId
}

function closeProject(): void {
  selectProject('')
}

function discardAndSwitchProject(): void {
  selectedId.value = pendingProjectId.value
  pendingProjectId.value = ''
  showUnsavedDialog.value = false
}

function useSourceForClaim(source: Source): void {
  selectedSourceId.value = source.id
  claimQuote.value = source.excerpt.slice(0, 500)
  claimText.value = ''
  activeTab.value = 'claims'
}

function openScene(index: number): void {
  selectedSceneIndex.value = index
  void nextTick(autoSizeSceneTextareas)
}

function updateSceneDuration(scene: Scene, event: Event): void {
  const target = event.target
  if (target instanceof HTMLInputElement) {
    scene.estDurationMs = Number(target.value) * 1000
  }
}

function syncTextOverlay(scene: Scene): void {
  scene.onScreenText = scene.narrationText
}

function autoResizeTextarea(event: Event): void {
  const target = event.target
  if (!(target instanceof HTMLTextAreaElement)) return
  target.style.height = 'auto'
  target.style.height = `${Math.min(target.scrollHeight, 360)}px`
}

function autoSizeSceneTextareas(): void {
  document.querySelectorAll<HTMLTextAreaElement>('.scene-fields textarea').forEach((textarea) => {
    textarea.style.height = 'auto'
    textarea.style.height = `${Math.min(textarea.scrollHeight, 360)}px`
  })
}

function addNewScene(): void {
  addScene()
  selectedSceneIndex.value = draftScenes.value.length - 1
}

async function loadJobs(): Promise<void> {
  if (!selectedId.value) {
    jobs.value = []
    activeJob.value = null
    return
  }
  taskError.value = ''
  try {
    jobs.value = (await listJobs(channelId, selectedId.value))
      .sort((a, b) => b.createdAt.localeCompare(a.createdAt))
    activeJob.value = jobs.value.find((job) => job.status === 'queued' || job.status === 'running') ?? null
  } catch (reason) {
    taskError.value = errorMessage(reason)
    error.value = taskError.value
  }
}

async function loadWorkspace(): Promise<void> {
  const projectId = selectedId.value
  if (!projectId) return
  error.value = ''
  try {
    const [nextSources, nextClaims, nextVersions] = await Promise.all([
      listSources(channelId, projectId),
      listClaims(channelId, projectId),
      listVersions(channelId, projectId),
    ])
    if (projectId !== selectedId.value) return
    sources.value = nextSources
    claims.value = nextClaims
    versions.value = nextVersions
    selectedSourceId.value = nextSources[0]?.id ?? ''
    inspectedSourceId.value = ''
    if (!nextClaims.some((item) => item.id === selectedClaimId.value)) {
      selectedClaimId.value = nextClaims[0]?.id ?? ''
    }
    if (!selectedVersionId.value || !nextVersions.some((item) => item.id === selectedVersionId.value)) {
      selectedVersionId.value = nextVersions[0]?.id ?? ''
    }
    selectedSceneIndex.value = 0
    void nextTick(autoSizeSceneTextareas)
  } catch (reason) {
    error.value = errorMessage(reason)
  }
  await loadJobs()
}

async function createIdea(): Promise<void> {
  if (!canCreate.value) return
  busy.value = true
  error.value = ''
  try {
    const project = await createProject(channelId, newProject.value)
    projects.value.unshift(project)
    ideaFormOpen.value = false
    selectProject(project.id)
    newProject.value = { title: '', topic: '', idea: '', targetDurationSec: 60 }
    notice.value = 'Đã tạo ý tưởng mới.'
  } catch (reason) {
    error.value = errorMessage(reason)
  } finally {
    busy.value = false
  }
}

async function startAutoRun(): Promise<void> {
  if (!canCreate.value || autoRun.value) return
  busy.value = true
  error.value = ''
  try {
    const topic = autoForm.value.topic.trim()
    const result = await startAutoPipeline(channelId, {
      topic: topic || undefined,
      targetDurationSec: autoForm.value.targetDurationSec,
    })
    projects.value.unshift(result.project)
    autoDialogOpen.value = false
    autoForm.value = { topic: '', targetDurationSec: 60 }
    trackAutoRun(result.project.id, result.jobId, Date.now())
  } catch (reason) {
    error.value = errorMessage(reason)
  } finally {
    busy.value = false
  }
}

function trackAutoRun(projectId: string, jobId: string, startedAt: number): void {
  if (autoPollTimer !== undefined) window.clearTimeout(autoPollTimer)
  autoRun.value = { projectId, status: 'queued', startedAt }
  let attempts = 0
  let failures = 0
  const poll = async (): Promise<void> => {
    try {
      const job = await getJob(channelId, projectId, jobId)
      if (disposed) return
      failures = 0
      attempts += 1
      if (job.status === 'queued' || job.status === 'running') {
        if (attempts < 150) {
          autoRun.value = { projectId, status: job.status, startedAt }
          autoPollTimer = window.setTimeout(() => void poll(), 2000)
          return
        }
        autoRun.value = null
        error.value = 'Tác vụ vẫn đang chạy. Tải lại trang để tiếp tục theo dõi.'
        return
      }
      await loadProjects()
      autoRun.value = null
      if (selectedId.value === projectId) {
        syncProjectForm()
        await loadWorkspace()
      }
      if (job.status === 'succeeded') {
        resultProjectId.value = projectId
        notice.value = 'Đã tạo xong dự án và kịch bản nháp; claims đang chờ duyệt.'
      } else {
        error.value = job.errorMessage || 'Tạo dự án tự động không hoàn tất.'
      }
    } catch (reason) {
      if (disposed) return
      failures += 1
      if (failures < 3) {
        autoPollTimer = window.setTimeout(() => void poll(), 2000)
        return
      }
      autoRun.value = null
      error.value = errorMessage(reason)
    }
  }
  void poll()
}

async function resumeAutoRun(): Promise<void> {
  const candidates = projects.value.filter(
    (project) => project.creationMode === 'auto' && project.status === 'research' && !project.deletedAt,
  )
  try {
    for (const project of candidates) {
      const job = (await listJobs(channelId, project.id)).find(
        (item) => item.type === 'pipeline' && (item.status === 'queued' || item.status === 'running'),
      )
      if (job) {
        trackAutoRun(project.id, job.id, Date.parse(job.createdAt))
        return
      }
    }
  } catch (reason) {
    error.value = errorMessage(reason)
  }
}

function openResultDetail(): void {
  const projectId = resultProjectId.value
  resultProjectId.value = ''
  selectProject(projectId)
}

async function confirmDelete(): Promise<void> {
  const target = deleteTarget.value
  if (!target) return
  busy.value = true
  error.value = ''
  try {
    await deleteProject(channelId, target.id)
    if (selectedId.value === target.id) selectedId.value = ''
    if (resultProjectId.value === target.id) resultProjectId.value = ''
    deleteTarget.value = null
    await loadProjects()
    notice.value = `Đã xóa dự án “${target.title}”.`
  } catch (reason) {
    deleteTarget.value = null
    error.value = isAxiosError(reason) && reason.response?.status === 409
      ? 'Không thể xóa: dự án đang có tác vụ chạy hoặc đã bị xóa trước đó.'
      : errorMessage(reason)
  } finally {
    busy.value = false
  }
}

async function saveProjectDetails(): Promise<void> {
  if (!selectedProject.value) return
  busy.value = true
  error.value = ''
  try {
    const updated = await updateProject(channelId, selectedProject.value.id, projectForm.value)
    projects.value = projects.value.map((item) => item.id === updated.id ? updated : item)
    notice.value = 'Đã lưu thông tin ý tưởng.'
  } catch (reason) {
    error.value = errorMessage(reason)
  } finally {
    busy.value = false
  }
}

function trackJob(jobId: string, projectId: string): void {
  if (pollTimer !== undefined) window.clearTimeout(pollTimer)
  pollAttempts = 0
  const poll = async (): Promise<void> => {
    try {
      const job: AiJob = await getJob(channelId, projectId, jobId)
      if (selectedId.value === projectId) activeJob.value = job
      if (job.status === 'succeeded') {
        notice.value = job.type === 'research' ? 'Nghiên cứu đã hoàn tất.' : 'Bản nháp kịch bản đã được tạo.'
        await loadProjects()
        if (selectedId.value === projectId) {
          await loadWorkspace()
          if (job.type === 'script') activeTab.value = 'script'
        } else {
          await loadJobs()
        }
        return
      }
      if (job.status === 'failed' || job.status === 'cancelled') {
        error.value = job.errorMessage || 'Tác vụ AI không hoàn tất.'
        await loadJobs()
        return
      }
      pollAttempts += 1
      if (pollAttempts < 60) pollTimer = window.setTimeout(() => void poll(), 2000)
      else error.value = 'Tác vụ vẫn đang chạy. Tải lại nội dung để xem trạng thái mới.'
    } catch (reason) {
      error.value = errorMessage(reason)
    }
  }
  void poll()
}

async function startResearch(): Promise<void> {
  if (!selectedProject.value) return
  busy.value = true
  error.value = ''
  try {
    const urls = seedUrls.value.split(/\r?\n/).map((url) => url.trim()).filter(Boolean)
    const projectId = selectedProject.value.id
    const { jobId } = await researchProject(channelId, projectId, urls)
    notice.value = 'Đã đưa nghiên cứu vào hàng đợi.'
    await loadJobs()
    trackJob(jobId, projectId)
  } catch (reason) {
    error.value = errorMessage(reason)
  } finally {
    busy.value = false
  }
}

async function addClaim(): Promise<void> {
  if (!selectedProject.value || !selectedSourceId.value) return
  busy.value = true
  error.value = ''
  try {
    await createClaim(channelId, selectedProject.value.id, {
      text: claimText.value,
      sourceId: selectedSourceId.value,
      quote: claimQuote.value,
      riskLevel: 'medium',
    })
    claims.value = await listClaims(channelId, selectedProject.value.id)
    claimText.value = ''
    claimQuote.value = ''
    notice.value = 'Claim đã được lưu và đang chờ chuyên gia xác nhận.'
  } catch (reason) {
    error.value = errorMessage(reason)
  } finally {
    busy.value = false
  }
}

async function setClaimReview(claimId: string, status: 'supported' | 'unsupported'): Promise<void> {
  if (!selectedProject.value) return
  busy.value = true
  error.value = ''
  try {
    await reviewClaim(channelId, selectedProject.value.id, claimId, status)
    claims.value = await listClaims(channelId, selectedProject.value.id)
    notice.value = status === 'supported'
      ? 'Claim đã được xác minh.'
      : 'Claim đã được đánh dấu không hỗ trợ.'
  } catch (reason) {
    error.value = errorMessage(reason)
  } finally {
    busy.value = false
  }
}

async function unverifyClaim(claimId: string): Promise<void> {
  if (!selectedProject.value) return
  busy.value = true
  error.value = ''
  try {
    await reviewClaim(channelId, selectedProject.value.id, claimId, 'needs_review')
    claims.value = await listClaims(channelId, selectedProject.value.id)
    notice.value = 'Đã bỏ xác minh claim. Claim quay lại trạng thái chờ duyệt.'
  } catch (reason) {
    error.value = errorMessage(reason)
  } finally {
    busy.value = false
  }
}

function moveClaimCarousel(delta: number): void {
  if (!filteredClaims.value.length) return
  claimCarouselIndex.value = (
    claimCarouselIndex.value + delta + filteredClaims.value.length
  ) % filteredClaims.value.length
  selectedClaimId.value = filteredClaims.value[claimCarouselIndex.value].id
}

async function createScript(): Promise<void> {
  if (!selectedProject.value) return
  busy.value = true
  error.value = ''
  try {
    const projectId = selectedProject.value.id
    const { jobId } = await generateScript(channelId, projectId)
    notice.value = 'Đã đưa tạo kịch bản vào hàng đợi. Chỉ claim được chuyên gia xác nhận mới được sử dụng.'
    await loadJobs()
    trackJob(jobId, projectId)
  } catch (reason) {
    error.value = errorMessage(reason)
  } finally {
    busy.value = false
  }
}

function addScene(): void {
  const firstClaim = approvedClaims.value[0]?.id
  if (!firstClaim || draftScenes.value.length >= 10) return
  draftScenes.value.push({
    id: `new-${Date.now()}`,
    orderNo: draftScenes.value.length + 1,
    narrationText: '',
    onScreenText: '',
    visualBrief: '',
    estDurationMs: 10000,
    claimIds: [firstClaim],
  })
}

function removeScene(index: number): void {
  if (draftScenes.value.length <= 6) return
  draftScenes.value.splice(index, 1)
  draftScenes.value.forEach((scene, position) => { scene.orderNo = position + 1 })
}

async function saveScript(): Promise<void> {
  if (!selectedProject.value) return
  busy.value = true
  error.value = ''
  try {
    const version = await saveVersion(channelId, selectedProject.value.id, {
      title: draftTitle.value,
      scenes: draftScenes.value,
    })
    versions.value = [version, ...versions.value]
    selectedVersionId.value = version.id
    projects.value = await listProjects(channelId)
    notice.value = `Đã lưu phiên bản ${version.versionNo}; lịch sử cũ được giữ nguyên.`
  } catch (reason) {
    error.value = errorMessage(reason)
  } finally {
    busy.value = false
  }
}

async function reviewVersion(action: 'submit' | 'approve' | 'reject', comment = ''): Promise<void> {
  if (!selectedProject.value || !selectedVersion.value) return
  busy.value = true
  error.value = ''
  try {
    const updated = await decideVersion(
      channelId, selectedProject.value.id, selectedVersion.value.id, action, comment,
    )
    versions.value = versions.value.map((version) => version.id === updated.id ? updated : version)
    projects.value = await listProjects(channelId)
    notice.value = action === 'approve'
      ? 'Kịch bản đã được duyệt.'
      : action === 'reject' ? 'Kịch bản bị từ chối; có thể chỉnh sửa và lưu version mới.' : 'Đã gửi kịch bản để duyệt.'
    showRejectDialog.value = false
    reviewComment.value = ''
  } catch (reason) {
    error.value = errorMessage(reason)
  } finally {
    busy.value = false
  }
}

async function proceedToAssets(): Promise<void> {
  if (!selectedProject.value) return
  busy.value = true
  error.value = ''
  try {
    await moveToAssets(channelId, selectedProject.value.id)
    projects.value = await listProjects(channelId)
    notice.value = 'Dự án đã qua cổng duyệt và được chuyển sang giai đoạn assets.'
  } catch (reason) {
    error.value = errorMessage(reason)
  } finally {
    busy.value = false
  }
}

async function confirmReject(): Promise<void> {
  await reviewVersion('reject', reviewComment.value.trim())
}

async function confirmMoveToAssets(): Promise<void> {
  showAssetsDialog.value = false
  await proceedToAssets()
}
</script>

<template>
  <section
    class="page content-studio"
    :class="{ 'list-mode': !selectedProject }"
  >
    <aside class="project-sidebar">
      <div class="sidebar-head">
        <div class="sidebar-title-row">
          <h2>Dự án ({{ activeProjectCount }})</h2>
          <div
            v-if="canCreate"
            class="sidebar-title-actions"
          >
            <button
              class="secondary new-project"
              type="button"
              :disabled="busy || autoRun !== null"
              :title="autoRun ? 'Đang có một dự án được tạo tự động' : 'Tạo dự án tự động'"
              @click="autoDialogOpen = true"
            >
              <span
                class="material-symbols-outlined icon-16"
                aria-hidden="true"
              >auto_awesome</span>
              Tạo tự động
            </button>
            <button
              class="new-project"
              type="button"
              @click="ideaFormOpen = !ideaFormOpen"
            >
              <span
                class="material-symbols-outlined icon-16"
                aria-hidden="true"
              >{{ ideaFormOpen ? 'close' : 'add' }}</span>
              {{ ideaFormOpen ? 'Đóng' : 'Tạo mới' }}
            </button>
          </div>
        </div>
        <div class="search-field">
          <span
            class="material-symbols-outlined icon-16"
            aria-hidden="true"
          >search</span>
          <input
            id="project-search"
            v-model="projectSearch"
            type="search"
            placeholder="Tìm dự án..."
            aria-label="Tìm dự án"
          >
        </div>
        <select
          id="project-status-filter"
          v-model="projectStatusFilter"
          aria-label="Lọc theo trạng thái"
        >
          <option value="all">
            Tất cả trạng thái
          </option>
          <option value="idea">
            Idea
          </option>
          <option value="research">
            Research
          </option>
          <option value="script_draft">
            Script Draft
          </option>
          <option value="in_review">
            Pending Approval
          </option>
          <option value="approved">
            Approved
          </option>
          <option value="assets">
            Assets
          </option>
          <option value="archived">
            Archived
          </option>
          <option value="deleted">
            Đã xóa
          </option>
        </select>
      </div>
      <div class="sidebar-body">
        <form
          v-if="ideaFormOpen"
          class="form idea-form"
          @submit.prevent="createIdea"
        >
          <h3>Tạo ý tưởng</h3>
          <label>Tiêu đề <input
            v-model="newProject.title"
            required
            maxlength="240"
          ></label>
          <label>Chủ đề <input
            v-model="newProject.topic"
            required
            maxlength="4000"
          ></label>
          <label>Ghi chú ý tưởng <textarea
            v-model="newProject.idea"
            rows="3"
          /></label>
          <label>Thời lượng mục tiêu
            <select v-model.number="newProject.targetDurationSec">
              <option :value="60">60 giây</option><option :value="75">75 giây</option><option :value="90">90 giây</option>
            </select>
          </label>
          <button :disabled="busy || !canCreate">
            Tạo dự án
          </button>
        </form>
        <div
          v-for="project in filteredProjects"
          :key="project.id"
          class="project-item"
          :class="{ deleted: project.deletedAt }"
        >
          <button
            class="project-card"
            :class="{ active: selectedId === project.id }"
            type="button"
            @click="selectProject(project.id)"
          >
            <strong>{{ project.title }}</strong>
            <span class="project-card-meta">
              <span
                v-if="project.deletedAt"
                class="deleted-project-tag"
              >
                <span
                  class="material-symbols-outlined"
                  aria-hidden="true"
                >delete</span>
                Đã xóa
              </span>
              <StatusBadge
                v-else
                kind="project"
                :status="project.status"
              />
              <span
                v-if="project.creationMode === 'auto'"
                class="auto-project-tag"
              >
                <span
                  class="material-symbols-outlined"
                  aria-hidden="true"
                >auto_awesome</span>
                Tự động
              </span>
              <span
                v-if="autoRun?.projectId === project.id"
                class="running-project-tag"
              >
                <span
                  class="pipeline-spinner"
                  aria-hidden="true"
                />
                Đang tạo
              </span>
              <small>{{ relativeTime(project.deletedAt ?? project.updatedAt) }}</small>
            </span>
            <span
              class="progress-track"
              aria-hidden="true"
            >
              <span
                class="progress-fill"
                :style="{ width: `${stageProgress(project.status, project.creationMode)}%` }"
              />
            </span>
          </button>
          <button
            v-if="canCreate && !project.deletedAt"
            class="project-delete"
            type="button"
            :aria-label="`Xóa dự án ${project.title}`"
            title="Xóa dự án"
            @click="deleteTarget = project"
          >
            <span
              class="material-symbols-outlined icon-16"
              aria-hidden="true"
            >delete</span>
          </button>
        </div>
        <p
          v-if="!projects.length && !loading"
          class="empty"
        >
          Chưa có dự án. Tạo ý tưởng đầu tiên.
        </p>
        <p
          v-else-if="!filteredProjects.length && !loading"
          class="empty"
        >
          Không tìm thấy dự án phù hợp.
        </p>
        <p
          v-if="!canCreate"
          class="permission-note"
        >
          Bạn có quyền xem. Chỉ Editor hoặc Owner mới có thể tạo và sửa nội dung.
        </p>
      </div>
    </aside>

    <div
      v-if="selectedProject"
      class="workspace"
    >
      <header class="workspace-header">
        <button
          class="back-to-list"
          type="button"
          @click="closeProject"
        >
          <span
            class="material-symbols-outlined icon-16"
            aria-hidden="true"
          >arrow_back</span>
          Danh sách dự án
        </button>
        <div class="header-top">
          <div class="header-meta">
            <div class="header-chips">
              <span class="mono-code">{{ shortCode('PRJ', selectedProject.id) }}</span>
              <span
                v-if="channelName"
                class="pill pill-neutral"
              >{{ channelName }}</span>
              <span
                v-if="isDeletedProject"
                class="deleted-project-tag"
              >Đã xóa · chỉ xem</span>
              <StatusBadge
                v-else
                kind="project"
                :status="selectedProject.status"
                prefix="Project: "
              />
            </div>
            <h1>{{ selectedProject.title }}</h1>
          </div>
          <div class="header-actions">
            <span class="script-target">Mục tiêu: {{ selectedProject.targetDurationSec }}s</span>
            <button
              v-if="canCreate && !isDeletedProject"
              class="secondary delete-project-button"
              type="button"
              :disabled="busy"
              @click="deleteTarget = selectedProject"
            >
              <span
                class="material-symbols-outlined icon-16"
                aria-hidden="true"
              >delete</span>
              Xóa dự án
            </button>
          </div>
        </div>
        <WorkflowStepper
          :status="selectedProject.status"
          :creation-mode="selectedProject.creationMode"
          @select="activeTab = $event"
        />
        <div
          role="tablist"
          aria-label="Các bước làm việc"
          class="workflow-tabs"
        >
          <button
            v-for="tab in projectTabs"
            :key="tab.id"
            role="tab"
            type="button"
            :aria-selected="activeTab === tab.id"
            :class="{ active: activeTab === tab.id }"
            @click="activeTab = tab.id"
          >
            <span
              class="material-symbols-outlined"
              :style="activeTab === tab.id ? { fontVariationSettings: `'FILL' 1` } : undefined"
              aria-hidden="true"
            >{{ tab.icon }}</span>
            {{ tab.label }}
          </button>
        </div>
      </header>

      <div class="workspace-panels">
        <section
          v-if="activeTab === 'idea'"
          class="idea-panel"
        >
          <div class="idea-card">
            <div class="idea-card-head">
              <div>
                <h2>Thông tin ý tưởng (Idea)</h2>
                <p>Tạo {{ new Date(selectedProject.createdAt).toLocaleDateString() }} · Cập nhật lần cuối {{ relativeTime(selectedProject.updatedAt) }}</p>
              </div>
              <StatusBadge
                kind="project"
                :status="selectedProject.status"
              />
            </div>
            <form
              class="idea-form-grid"
              @submit.prevent="saveProjectDetails"
            >
              <label class="idea-full">Tiêu đề dự án
                <input
                  v-model="projectForm.title"
                  required
                  :disabled="!canEdit"
                >
              </label>
              <label>Chủ đề (Topic)
                <input
                  v-model="projectForm.topic"
                  required
                  :disabled="!canEdit"
                >
              </label>
              <label>Thời lượng mục tiêu
                <select
                  v-model.number="projectForm.targetDurationSec"
                  :disabled="!canEdit"
                >
                  <option :value="60">60 giây</option>
                  <option :value="75">75 giây</option>
                  <option :value="90">90 giây</option>
                </select>
              </label>
              <label class="idea-full">Ghi chú sản xuất (Notes)
                <textarea
                  v-model="projectForm.idea"
                  rows="3"
                  :disabled="!canEdit"
                />
              </label>
              <div class="idea-actions">
                <button
                  type="submit"
                  :disabled="busy || !canEdit"
                >
                  Lưu thay đổi
                </button>
              </div>
            </form>
          </div>
        </section>

        <section
          v-if="activeTab === 'sources'"
          class="panel"
          role="tabpanel"
        >
          <div class="panel-split sources-split">
            <div class="surface research-input">
              <h2>Thu thập nguồn tài liệu (Research)</h2>
              <p class="hint">
                Nhập danh sách URL HTTPS (mỗi dòng một URL). Chỉ hỗ trợ Viện Dinh dưỡng,
                UNICEF Việt Nam, WHO Việt Nam và Bệnh viện Nhi Trung ương.
              </p>
              <textarea
                v-model="seedUrls"
                class="mono-field"
                rows="4"
                aria-label="URL nguồn chính thức"
                placeholder="https://viendinhduong.vn/..."
                :disabled="!canEdit"
              />
              <button
                class="start-research"
                :disabled="busy || !canEdit || !seedUrls.trim()"
                @click="startResearch"
              >
                <span
                  class="material-symbols-outlined"
                  aria-hidden="true"
                >travel_explore</span>
                Start Research
              </button>
            </div>
            <div
              class="surface task-monitor"
              aria-labelledby="task-monitor-title"
            >
              <div class="surface-head">
                <h2 id="task-monitor-title">
                  Theo dõi tác vụ Research
                </h2>
                <button
                  class="secondary small"
                  type="button"
                  :disabled="!selectedProject"
                  @click="loadJobs"
                >
                  Làm mới
                </button>
              </div>
              <p
                v-if="taskError"
                class="error"
                role="alert"
              >
                {{ taskError }}
              </p>
              <p
                v-if="!jobs.length && !taskError"
                class="empty"
              >
                Chưa có tác vụ AI cho dự án này.
              </p>
              <ul
                v-else
                class="job-list"
              >
                <li
                  v-for="job in jobs.slice(0, 5)"
                  :key="job.id"
                >
                  <div>
                    <span class="mono-code">{{ shortCode('TSK', job.id) }} · {{ job.type === 'research' ? 'Research' : 'Script' }}</span>
                    <small>
                      Bắt đầu: {{ formatClock(job.createdAt) }}<template v-if="activeJob?.id === job.id"> · Thời gian chạy: {{ activeJobDuration }}</template>
                    </small>
                    <small
                      v-if="job.errorMessage"
                      class="job-error"
                    >{{ job.errorMessage }}</small>
                  </div>
                  <StatusBadge
                    kind="job"
                    :status="job.status"
                  />
                </li>
              </ul>
            </div>
          </div>
          <div class="surface library">
            <div class="library-head">
              <h2>Thư viện nguồn ({{ sources.length }})</h2>
              <div class="search-field library-search">
                <span
                  class="material-symbols-outlined icon-16"
                  aria-hidden="true"
                >search</span>
                <input
                  v-model="sourceSearch"
                  type="search"
                  placeholder="Tìm tiêu đề, đơn vị phát hành hoặc URL"
                  aria-label="Tìm trong thư viện nguồn"
                >
              </div>
            </div>
            <div
              v-if="filteredSources.length"
              class="table-wrap"
            >
              <table class="source-table">
                <thead>
                  <tr>
                    <th>Tiêu đề nguồn</th>
                    <th>Đơn vị phát hành</th>
                    <th>Loại nguồn</th>
                    <th>Độ tin cậy</th>
                  </tr>
                </thead>
                <tbody>
                  <tr
                    v-for="source in filteredSources"
                    :key="source.id"
                    tabindex="0"
                    :class="{ active: inspectedSourceId === source.id }"
                    @click="inspectedSourceId = source.id"
                    @keydown.enter="inspectedSourceId = source.id"
                  >
                    <td class="source-title">
                      {{ source.title }}
                    </td>
                    <td>{{ source.publisher }}</td>
                    <td>{{ source.sourceType }}</td>
                    <td>
                      <StatusBadge
                        kind="source"
                        :status="source.credibility"
                      />
                    </td>
                  </tr>
                </tbody>
              </table>
            </div>
            <p
              v-else
              class="empty library-empty"
            >
              {{ sources.length ? 'Không tìm thấy nguồn phù hợp.' : 'Chưa có nguồn nghiên cứu.' }}
            </p>
          </div>
          <aside
            v-if="inspectedSource"
            class="surface source-detail"
            aria-label="Chi tiết nguồn"
          >
            <div class="surface-head">
              <h2>{{ inspectedSource.title }}</h2>
              <button
                class="secondary small"
                type="button"
                aria-label="Đóng chi tiết nguồn"
                @click="inspectedSourceId = ''"
              >
                <span
                  class="material-symbols-outlined"
                  aria-hidden="true"
                >close</span>
              </button>
            </div>
            <p class="hint">
              {{ inspectedSource.publisher }} · {{ inspectedSource.sourceType }} · Truy cập {{ new Date(inspectedSource.accessedAt).toLocaleDateString() }}
            </p>
            <div class="source-link-row">
              <a
                class="mono-code"
                :href="inspectedSource.url"
                target="_blank"
                rel="noopener noreferrer"
              >{{ inspectedSource.url }}</a>
              <StatusBadge
                kind="source"
                :status="inspectedSource.credibility"
                prefix="Trust: "
              />
            </div>
            <blockquote>{{ inspectedSource.excerpt }}</blockquote>
            <h3>Claims sử dụng nguồn này</h3>
            <ul
              v-if="claimsForInspectedSource.length"
              class="evidence-list"
            >
              <li
                v-for="claim in claimsForInspectedSource"
                :key="claim.id"
              >
                <span>{{ claim.text }}</span>
                <StatusBadge
                  kind="claim"
                  :status="claim.status"
                />
              </li>
            </ul>
            <p
              v-else
              class="hint"
            >
              Chưa có claim nào gắn với nguồn này.
            </p>
            <button
              v-if="canEdit"
              class="secondary small source-claim-action"
              type="button"
              @click="useSourceForClaim(inspectedSource)"
            >
              Dùng nguồn tạo claim
            </button>
          </aside>
        </section>

        <section
          v-if="activeTab === 'claims'"
          class="panel panel-claims"
          role="tabpanel"
        >
          <div class="claim-metrics">
            <div class="metric">
              <span>Tổng số Claims</span>
              <strong>{{ claimsByStatus.total }}</strong>
            </div>
            <div class="metric metric-success">
              <span>Verified</span>
              <strong>{{ claimsByStatus.verified }}</strong>
            </div>
            <div class="metric metric-warning">
              <span>Pending</span>
              <strong>{{ claimsByStatus.pending }}</strong>
            </div>
            <div class="metric metric-error">
              <span>Unsupported</span>
              <strong>{{ claimsByStatus.unsupported }}</strong>
            </div>
          </div>
          <div class="panel-split claims-split">
            <div class="surface claim-list-column">
              <div class="claim-filters">
                <input
                  v-model="claimSearch"
                  type="search"
                  placeholder="Tìm Claim hoặc ID..."
                  aria-label="Tìm Claim"
                >
                <select
                  v-model="claimStatusFilter"
                  aria-label="Lọc Claim"
                >
                  <option value="all">
                    Tất cả
                  </option>
                  <option value="needs_review">
                    Pending
                  </option>
                  <option value="supported">
                    Verified
                  </option>
                  <option value="unsupported">
                    Unsupported
                  </option>
                </select>
              </div>
              <p class="hint">
                Claim mới luôn cần reviewer xác nhận. Trích dẫn phải khớp nguyên văn với nội dung nguồn đã crawl.
              </p>
              <button
                v-if="sources.length && canEdit"
                class="secondary small claim-add-toggle"
                type="button"
                @click="claimFormOpen = !claimFormOpen"
              >
                <span
                  class="material-symbols-outlined icon-16"
                  aria-hidden="true"
                >{{ claimFormOpen ? 'close' : 'add' }}</span>
                {{ claimFormOpen ? 'Đóng form' : 'Thêm claim' }}
              </button>
              <form
                v-if="claimFormOpen && sources.length && canEdit"
                class="form claim-create-form"
                @submit.prevent="addClaim"
              >
                <label>Nguồn
                  <select
                    v-model="selectedSourceId"
                    required
                  >
                    <option
                      v-for="source in sources"
                      :key="source.id"
                      :value="source.id"
                    >{{ source.title }}</option>
                  </select>
                </label>
                <label>Trích dẫn nguyên văn từ nguồn <textarea
                  v-model="claimQuote"
                  required
                  minlength="10"
                  rows="2"
                /></label>
                <label>Claim cần chuyên gia xác nhận <textarea
                  v-model="claimText"
                  required
                  minlength="10"
                  rows="2"
                /></label>
                <button :disabled="busy">
                  Lưu claim chờ duyệt
                </button>
              </form>
              <div
                v-if="filteredClaims.length"
                class="claim-carousel"
                aria-roledescription="carousel"
                :aria-label="`Danh sách claim, claim ${claimCarouselIndex + 1} trên ${filteredClaims.length}`"
              >
                <button
                  type="button"
                  class="claim-choice claim-carousel-card"
                  :aria-label="`Claim ${claimCarouselIndex + 1} trên ${filteredClaims.length}`"
                  @click="selectedClaimId = filteredClaims[claimCarouselIndex].id"
                >
                  <span class="claim-choice-top">
                    <span class="mono-code mono-primary">
                      {{ shortCode('CLM', filteredClaims[claimCarouselIndex].id) }}
                    </span>
                    <span class="claim-choice-status">
                      <StatusBadge
                        kind="risk"
                        :status="filteredClaims[claimCarouselIndex].riskLevel"
                      />
                      <StatusBadge
                        kind="claim"
                        :status="filteredClaims[claimCarouselIndex].status"
                      />
                    </span>
                  </span>
                  <strong>{{ filteredClaims[claimCarouselIndex].text }}</strong>
                  <small>{{ claimSummaryLine(filteredClaims[claimCarouselIndex]) }}</small>
                </button>
                <div class="claim-carousel-controls">
                  <button
                    class="secondary small"
                    type="button"
                    :disabled="filteredClaims.length < 2 || busy"
                    @click="moveClaimCarousel(-1)"
                  >
                    <span
                      class="material-symbols-outlined icon-16"
                      aria-hidden="true"
                    >arrow_back</span>
                    Back
                  </button>
                  <span class="claim-carousel-position">
                    {{ claimCarouselIndex + 1 }} / {{ filteredClaims.length }}
                  </span>
                  <button
                    class="secondary small"
                    type="button"
                    :disabled="filteredClaims.length < 2 || busy"
                    @click="moveClaimCarousel(1)"
                  >
                    Next
                    <span
                      class="material-symbols-outlined icon-16"
                      aria-hidden="true"
                    >arrow_forward</span>
                  </button>
                </div>
              </div>
              <p
                v-if="!filteredClaims.length"
                class="empty"
              >
                {{ claims.length ? 'Không tìm thấy claim phù hợp.' : 'Chưa có claim. Mỗi claim cần gắn với trích dẫn nguồn cụ thể.' }}
              </p>
              <p
                v-if="!canReview"
                class="permission-note"
              >
                Chỉ Reviewer hoặc Owner mới có thể xác nhận hoặc đánh dấu claim không hỗ trợ.
              </p>
              <button
                class="create-script"
                type="button"
                :disabled="busy || !canEdit || !approvedClaims.length"
                @click="createScript"
              >
                Tạo kịch bản từ claims đã xác nhận
              </button>
            </div>
            <div
              v-if="selectedClaim"
              class="surface claim-detail"
            >
              <div class="claim-detail-head">
                <div class="claim-detail-chips">
                  <span class="mono-code mono-chip">{{ shortCode('CLM', selectedClaim.id) }}</span>
                  <StatusBadge
                    kind="claim"
                    :status="selectedClaim.status"
                    :suffix="selectedClaim.status === 'needs_review' ? ' Review' : ''"
                  />
                  <StatusBadge
                    kind="risk"
                    :status="selectedClaim.riskLevel"
                  />
                </div>
                <div
                  v-if="canReview && selectedClaim.status === 'needs_review'"
                  class="claim-actions"
                >
                  <button
                    class="btn-reject"
                    type="button"
                    :disabled="busy"
                    @click="setClaimReview(selectedClaim.id, 'unsupported')"
                  >
                    <span
                      class="material-symbols-outlined"
                      aria-hidden="true"
                    >cancel</span>
                    Đánh dấu Unsupported
                  </button>
                  <button
                    class="btn-verify"
                    type="button"
                    :disabled="busy"
                    @click="setClaimReview(selectedClaim.id, 'supported')"
                  >
                    <span
                      class="material-symbols-outlined"
                      aria-hidden="true"
                    >verified</span>
                    Xác minh (Verify)
                  </button>
                </div>
                <div
                  v-else-if="canReview && selectedClaim.status === 'supported'"
                  class="claim-actions"
                >
                  <button
                    class="btn-unverify"
                    type="button"
                    :disabled="busy"
                    @click="unverifyClaim(selectedClaim.id)"
                  >
                    <span
                      class="material-symbols-outlined"
                      aria-hidden="true"
                    >undo</span>
                    Bỏ xác minh (Unverify)
                  </button>
                </div>
              </div>

              <div class="trace-path">
                <template v-if="selectedClaimScenes.length">
                  <span
                    v-for="scene in selectedClaimScenes"
                    :key="scene"
                    class="trace-chip"
                  >{{ scene }}</span>
                </template>
                <span
                  v-else
                  class="trace-chip trace-label"
                >Chưa liên kết Scene</span>
                <span
                  class="material-symbols-outlined icon-16 trace-arrow"
                  aria-hidden="true"
                >arrow_forward</span>
                <span class="trace-chip trace-claim">{{ shortCode('CLM', selectedClaim.id) }}</span>
                <template v-if="selectedClaimEvidence.length">
                  <span
                    class="material-symbols-outlined icon-16 trace-arrow"
                    aria-hidden="true"
                  >arrow_forward</span>
                  <span class="trace-chip trace-label">Trích dẫn nguyên văn</span>
                  <span
                    class="material-symbols-outlined icon-16 trace-arrow"
                    aria-hidden="true"
                  >arrow_forward</span>
                  <span class="trace-chip trace-trust">{{ selectedClaimEvidence[0].source?.publisher ?? selectedClaimEvidence[0].title }} · Trust: {{ selectedClaimEvidence[0].source?.credibility === 'trusted' ? 'High' : 'Unverified' }}</span>
                </template>
              </div>

              <div class="detail-field">
                <span class="field-label">Nội dung Claim</span>
                <p class="claim-text">
                  {{ selectedClaim.text }}
                </p>
              </div>

              <template v-if="selectedClaimEvidence.length">
                <template
                  v-for="evidence in selectedClaimEvidence"
                  :key="evidence.id"
                >
                  <div class="detail-field">
                    <span class="field-label">Trích đoạn nguyên văn (Exact Quote)</span>
                    <blockquote class="exact-quote">
                      “{{ evidence.quote }}”
                    </blockquote>
                  </div>
                  <div class="source-card">
                    <div class="source-card-copy">
                      <strong>{{ evidence.title }}</strong>
                      <a
                        class="mono-code"
                        :href="evidence.url"
                        target="_blank"
                        rel="noopener noreferrer"
                      >{{ evidence.url }}</a>
                    </div>
                    <div class="source-card-actions">
                      <StatusBadge
                        v-if="evidence.source"
                        kind="source"
                        :status="evidence.source.credibility"
                        prefix="Trust: "
                      />
                      <button
                        class="secondary small"
                        type="button"
                        @click="activeTab = 'sources'; inspectedSourceId = evidence.id"
                      >
                        Mở nguồn
                      </button>
                    </div>
                  </div>
                </template>
              </template>
              <p
                v-else
                class="hint"
              >
                Claim này chưa có trích dẫn nguồn hợp lệ.
              </p>
            </div>
            <p
              v-else-if="claims.length"
              class="surface empty claim-detail-empty"
            >
              Chọn claim để xem nội dung và chứng cứ.
            </p>
          </div>
        </section>

        <section
          v-if="activeTab === 'script'"
          class="script-panel"
        >
          <div class="script-layout">
            <aside class="version-history surface">
              <div class="version-history-head">
                <h2>Lịch sử phiên bản</h2>
                <button
                  class="icon-button"
                  type="button"
                  title="So sánh phiên bản"
                  aria-label="So sánh phiên bản"
                >
                  <span
                    class="material-symbols-outlined"
                    aria-hidden="true"
                  >compare_arrows</span>
                </button>
              </div>
              <button
                v-for="version in versions"
                :key="version.id"
                class="version-choice"
                :class="{ active: selectedVersionId === version.id }"
                type="button"
                @click="selectedVersionId = version.id"
              >
                <span class="version-choice-heading">
                  <span>v{{ version.versionNo }}</span>
                  <StatusBadge
                    kind="version"
                    :status="version.status"
                  />
                </span>
                <small>{{ version.origin === 'ai' ? 'AI Generated' : `Manual Edit · ${auth.user?.displayName ?? 'Người dùng'}` }}</small>
                <small>{{ new Date(version.createdAt).toLocaleString() }}</small>
              </button>
              <p
                v-if="!versions.length"
                class="empty"
              >
                Chưa có phiên bản.
              </p>
            </aside>

            <div class="script-editor-column">
              <div
                v-if="selectedVersion"
                class="script-edit-form"
              >
                <div class="script-meta-bar">
                  <div>
                    <strong>Kịch bản v{{ selectedVersion.versionNo }} ({{ selectedVersion.status === 'draft' ? 'Draft' : selectedVersion.status === 'in_review' ? 'Submitted' : selectedVersion.status === 'approved' ? 'Approved' : 'Rejected' }})</strong>
                    <div class="script-metrics">
                      <span :class="{ invalid: totalDuration < 60000 || totalDuration > 90000 }">
                        Thời lượng: {{ (totalDuration / 1000).toFixed(0) }}s / 60–90s
                      </span>
                      <span :class="{ invalid: draftScenes.length < 6 || draftScenes.length > 10 }">
                        Số Scene: {{ draftScenes.length }} / 6–10
                      </span>
                    </div>
                  </div>
                  <div class="script-meta-actions">
                    <button
                      class="secondary"
                      type="button"
                      :disabled="!canEdit || selectedVersion.status === 'approved' || selectedVersion.status === 'in_review' || draftScenes.length >= 10 || !approvedClaims.length"
                      @click="addNewScene"
                    >
                      <span
                        class="material-symbols-outlined"
                        aria-hidden="true"
                      >add</span>
                      Thêm Scene
                    </button>
                    <button
                      type="button"
                      :disabled="busy || !canEdit || selectedVersion.status === 'approved' || selectedVersion.status === 'in_review'"
                      @click="saveScript"
                    >
                      <span
                        class="material-symbols-outlined"
                        aria-hidden="true"
                      >save</span>
                      Lưu thành bản mới
                    </button>
                  </div>
                </div>

                <div class="scene-list">
                  <article
                    v-for="(scene, index) in draftScenes"
                    :key="scene.id"
                    class="scene-editor"
                    :class="{ selected: selectedSceneIndex === index }"
                    @click="openScene(index)"
                  >
                    <template v-if="selectedSceneIndex === index">
                      <header class="scene-editor-head">
                        <div class="scene-title">
                          <span class="scene-number">SCENE {{ String(index + 1).padStart(2, '0') }}</span>
                          <h3>{{ scene.onScreenText || `Scene ${index + 1}` }}</h3>
                        </div>
                        <div class="scene-actions">
                          <span class="scene-duration">{{ (scene.estDurationMs / 1000).toFixed(0) }}s</span>
                          <button
                            class="danger icon-delete"
                            type="button"
                            :disabled="!canEdit || selectedVersion.status === 'approved' || selectedVersion.status === 'in_review' || draftScenes.length <= 6"
                            @click.stop="removeScene(index)"
                          >
                            <span
                              class="material-symbols-outlined"
                              aria-hidden="true"
                            >delete</span>
                          </button>
                        </div>
                      </header>
                      <div class="scene-fields">
                        <label>Voice Over (Lời thoại)
                          <textarea
                            v-model="scene.narrationText"
                            rows="2"
                            :disabled="!canEdit || selectedVersion.status === 'approved' || selectedVersion.status === 'in_review'"
                            @input="syncTextOverlay(scene); autoResizeTextarea"
                          />
                        </label>
                        <div class="scene-field-row">
                          <label>Text Overlay (đồng bộ với Voice Over)
                            <textarea
                              v-model="scene.onScreenText"
                              rows="2"
                              readonly
                              @input="autoResizeTextarea"
                            />
                          </label>
                          <label>Linked Claim
                            <select
                              v-model="scene.claimIds"
                              multiple
                              size="2"
                              :disabled="!canEdit || selectedVersion.status === 'approved' || selectedVersion.status === 'in_review'"
                            >
                              <option
                                v-for="claim in approvedClaims"
                                :key="claim.id"
                                :value="claim.id"
                              >{{ shortCode('CLM', claim.id) }} · {{ claim.text.slice(0, 70) }} (Verified)</option>
                            </select>
                          </label>
                        </div>
                        <label>Visual Suggestion (Gợi ý hình ảnh)
                          <textarea
                            v-model="scene.visualBrief"
                            rows="2"
                            :disabled="!canEdit || selectedVersion.status === 'approved' || selectedVersion.status === 'in_review'"
                            @input="autoResizeTextarea"
                          />
                        </label>
                        <label class="scene-duration-field">Thời lượng (giây)
                          <input
                            :value="scene.estDurationMs / 1000"
                            type="number"
                            min="1"
                            max="90"
                            :disabled="!canEdit || selectedVersion.status === 'approved' || selectedVersion.status === 'in_review'"
                            @input="updateSceneDuration(scene, $event)"
                          >
                        </label>
                      </div>
                    </template>
                    <template v-else>
                      <header class="scene-collapsed-head">
                        <div>
                          <span class="scene-number">SCENE {{ String(index + 1).padStart(2, '0') }}</span>
                          <h3>{{ scene.onScreenText || scene.narrationText || `Scene ${index + 1}` }}</h3>
                        </div>
                        <div class="scene-collapsed-meta">
                          <span
                            v-for="claimId in scene.claimIds"
                            :key="claimId"
                            class="scene-claim-status"
                          >
                            {{ shortCode('CLM', claimId) }} · {{ claims.find((claim) => claim.id === claimId)?.status === 'supported' ? 'Verified' : 'Pending' }}
                          </span>
                          <span class="scene-duration">{{ (scene.estDurationMs / 1000).toFixed(0) }}s</span>
                          <span
                            class="material-symbols-outlined"
                            aria-hidden="true"
                          >expand_more</span>
                        </div>
                      </header>
                    </template>
                  </article>
                </div>
              </div>
              <p
                v-else
                class="empty"
              >
                {{ scriptEmptyMessage }}
              </p>
            </div>

            <aside
              v-if="selectedVersion"
              class="script-context"
            >
              <section class="context-card scene-properties">
                <div class="context-card-head">
                  <h2>Thuộc tính Scene {{ String((selectedScene?.orderNo ?? selectedSceneIndex + 1)).padStart(2, '0') }}</h2>
                  <span v-if="selectedScene">{{ (selectedScene.estDurationMs / 1000).toFixed(0) }}s</span>
                </div>
                <template v-if="selectedScene">
                  <div
                    v-if="selectedSceneClaims.length"
                    class="traceability"
                  >
                    <div class="traceability-head">
                      <span>Claim liên kết</span>
                      <StatusBadge
                        kind="claim"
                        :status="selectedSceneClaims[0].claim.status"
                      />
                    </div>
                    <article
                      v-for="entry in selectedSceneClaims"
                      :key="entry.claim.id"
                      class="linked-claim"
                    >
                      <div class="linked-claim-head">
                        <span>{{ shortCode('CLM', entry.claim.id) }}</span>
                        <StatusBadge
                          kind="claim"
                          :status="entry.claim.status"
                        />
                        <StatusBadge
                          kind="risk"
                          :status="entry.claim.riskLevel"
                        />
                      </div>
                      <p>“{{ entry.claim.text }}”</p>
                      <div
                        v-for="evidence in entry.evidence"
                        :key="evidence.id"
                        class="scene-evidence"
                      >
                        <div class="scene-evidence-source">
                          <span>Nguồn: {{ evidence.source?.publisher ?? evidence.title }}</span>
                          <span> · Trust: {{ evidence.source?.credibility === 'trusted' ? 'High' : 'Unverified' }}</span>
                        </div>
                        <div class="scene-evidence-actions">
                          <a
                            :href="evidence.url"
                            target="_blank"
                            rel="noopener noreferrer"
                          >{{ evidence.title }}</a>
                          <button
                            type="button"
                            @click="selectedClaimId = entry.claim.id; activeTab = 'claims'"
                          >
                            Xem nguồn
                          </button>
                        </div>
                      </div>
                      <div
                        v-if="canReview && entry.claim.status === 'needs_review'"
                        class="claim-actions"
                      >
                        <button
                          class="btn-reject"
                          type="button"
                          :disabled="busy"
                          @click="setClaimReview(entry.claim.id, 'unsupported')"
                        >
                          Không hỗ trợ
                        </button>
                        <button
                          class="btn-verify"
                          type="button"
                          :disabled="busy"
                          @click="setClaimReview(entry.claim.id, 'supported')"
                        >
                          Xác nhận claim
                        </button>
                      </div>
                    </article>
                  </div>
                  <p
                    v-if="!selectedScene.claimIds.length"
                    class="muted"
                  >
                    Scene chưa liên kết claim.
                  </p>
                </template>
                <p
                  v-else
                  class="muted"
                >
                  Chọn một scene để xem thuộc tính.
                </p>
              </section>

              <section class="context-card approval-checklist">
                <div class="context-card-head">
                  <h2>Kiểm tra điều kiện duyệt</h2>
                  <span :class="{ ready: approvalReady }">{{ approvalChecks.filter((check) => check.passed).length }}/{{ approvalChecks.length }} đạt</span>
                </div>
                <ul>
                  <li
                    v-for="check in approvalChecks"
                    :key="check.label"
                    :class="{ passed: check.passed }"
                  >
                    <span class="material-symbols-outlined">{{ check.passed ? 'check_circle' : 'error' }}</span>
                    <div><strong>{{ check.label }}</strong><small>{{ check.detail }}</small></div>
                  </li>
                </ul>

                <div
                  v-if="canEdit"
                  class="approval-actions"
                >
                  <div>
                    <button
                      class="secondary"
                      type="button"
                      :disabled="busy || !canEdit"
                      @click="saveScript"
                    >
                      Lưu bản nháp
                    </button>
                    <button
                      type="button"
                      :disabled="busy || !canEdit || !approvalReady"
                      :title="approvalReady ? 'Gửi kịch bản để duyệt' : 'Cần đáp ứng tất cả điều kiện trước khi gửi duyệt'"
                      @click="reviewVersion('submit')"
                    >
                      Gửi duyệt
                    </button>
                  </div>
                  <p>Nút Gửi duyệt sẽ mở khi tất cả điều kiện đạt.</p>
                </div>
                <div
                  v-if="canReview"
                  class="approval-actions"
                >
                  <div>
                    <button
                      class="danger"
                      type="button"
                      :disabled="busy"
                      @click="showRejectDialog = true"
                    >
                      Từ chối
                    </button>
                    <button
                      class="success"
                      type="button"
                      :disabled="busy || !approvalReady"
                      @click="reviewVersion('approve')"
                    >
                      Phê duyệt
                    </button>
                  </div>
                  <button
                    class="assets-action"
                    type="button"
                    :disabled="selectedProject.status !== 'approved' || busy"
                    @click="showAssetsDialog = true"
                  >
                    Chuyển sang Assets
                  </button>
                </div>
                <div
                  v-if="!canEdit && !canReview"
                  class="reader-notice"
                >
                  {{ isDeletedProject
                    ? 'Dự án đã xóa: chỉ xem, không thể chỉnh sửa hoặc phê duyệt.'
                    : 'Chế độ chỉ xem (Reader): bạn không có quyền chỉnh sửa hoặc phê duyệt.' }}
                </div>
              </section>
            </aside>
          </div>
        </section>
      </div>
    </div>

    <div
      v-if="taskCenterOpen"
      class="modal-backdrop"
      @click.self="taskCenterOpen = false"
    >
      <section
        class="workflow-modal task-center-modal"
        role="dialog"
        aria-modal="true"
        aria-labelledby="task-center-title"
      >
        <div class="section-heading">
          <div>
            <p class="eyebrow">
              AI TASK CENTER
            </p><h2 id="task-center-title">
              Tác vụ AI
            </h2>
          </div>
          <button
            class="icon-button"
            aria-label="Đóng"
            @click="taskCenterOpen = false"
          >
            ×
          </button>
        </div>
        <p class="muted">
          {{ selectedProject ? `Tác vụ của dự án “${selectedProject.title}”` : 'Chọn dự án để xem tác vụ.' }}
        </p>
        <p
          v-if="taskError"
          class="error"
          role="alert"
        >
          {{ taskError }}
        </p>
        <button
          v-if="selectedProject"
          class="secondary small"
          @click="loadJobs"
        >
          Làm mới trạng thái
        </button>
        <ul
          v-if="jobs.length"
          class="job-list task-center-list"
        >
          <li
            v-for="job in jobs"
            :key="job.id"
          >
            <div>
              <strong>{{ job.type === 'pipeline' ? 'Tự động toàn bộ' : job.type === 'research' ? 'Nghiên cứu' : 'Tạo kịch bản' }}</strong>
              <small>ID {{ job.id }}</small>
              <small>Bắt đầu {{ new Date(job.createdAt).toLocaleString() }}</small>
              <small
                v-if="job.errorMessage"
                class="job-error"
              >{{ job.errorMessage }}</small>
            </div>
            <StatusBadge
              kind="job"
              :status="job.status"
            />
          </li>
        </ul>
        <p
          v-else-if="!taskError"
          class="empty"
        >
          Chưa có tác vụ được ghi nhận cho dự án này.
        </p>
        <p class="muted">
          Backend hiện cung cấp thời điểm tạo và trạng thái; không có thời điểm hoàn tất, phần trăm tiến độ hoặc API thử lại.
        </p>
      </section>
    </div>

    <div
      v-if="showUnsavedDialog"
      class="modal-backdrop"
      @click.self="showUnsavedDialog = false"
    >
      <section
        class="workflow-modal"
        role="dialog"
        aria-modal="true"
        aria-labelledby="unsaved-title"
      >
        <p class="eyebrow">
          THAY ĐỔI CHƯA LƯU
        </p>
        <h2 id="unsaved-title">
          {{ pendingProjectId ? 'Chuyển sang dự án khác?' : 'Quay lại danh sách?' }}
        </h2>
        <p>Các thay đổi chưa lưu ở dự án hiện tại sẽ bị bỏ.</p>
        <div class="modal-actions">
          <button
            class="secondary"
            @click="showUnsavedDialog = false; pendingProjectId = ''"
          >
            Ở lại
          </button>
          <button
            class="danger"
            @click="discardAndSwitchProject"
          >
            Bỏ thay đổi và chuyển
          </button>
        </div>
      </section>
    </div>

    <div
      v-if="showRejectDialog"
      class="modal-backdrop"
      @click.self="showRejectDialog = false"
    >
      <section
        class="workflow-modal"
        role="dialog"
        aria-modal="true"
        aria-labelledby="reject-title"
      >
        <p class="eyebrow">
          SCRIPT REVIEW
        </p>
        <h2 id="reject-title">
          Từ chối kịch bản
        </h2>
        <p>Thêm nhận xét giúp biên tập viên hiểu lý do và tạo version tiếp theo.</p>
        <label>Nhận xét
          <textarea
            v-model="reviewComment"
            rows="4"
            maxlength="2000"
            placeholder="Nêu điểm cần chỉnh sửa (không bắt buộc)"
          />
        </label>
        <div class="modal-actions">
          <button
            class="secondary"
            @click="showRejectDialog = false"
          >
            Hủy
          </button>
          <button
            class="danger"
            :disabled="busy || !canReview"
            @click="confirmReject"
          >
            Xác nhận từ chối
          </button>
        </div>
      </section>
    </div>

    <div
      v-if="autoDialogOpen"
      class="modal-backdrop"
      @click.self="autoDialogOpen = false"
    >
      <section
        class="workflow-modal"
        role="dialog"
        aria-modal="true"
        aria-labelledby="auto-title"
      >
        <p class="eyebrow">
          TẠO TỰ ĐỘNG
        </p>
        <h2 id="auto-title">
          Tạo dự án tự động
        </h2>
        <p>AI sẽ lên ý tưởng, tìm nguồn và viết kịch bản nháp. Bạn chỉ cần duyệt kịch bản.</p>
        <form
          class="form"
          @submit.prevent="startAutoRun"
        >
          <label>Chủ đề (không bắt buộc)
            <input
              v-model="autoForm.topic"
              maxlength="4000"
              placeholder="Để trống để hệ thống tự đề xuất"
            >
          </label>
          <label>Thời lượng mục tiêu
            <select v-model.number="autoForm.targetDurationSec">
              <option :value="60">60 giây</option><option :value="75">75 giây</option><option :value="90">90 giây</option>
            </select>
          </label>
          <div class="modal-actions">
            <button
              class="secondary"
              type="button"
              @click="autoDialogOpen = false"
            >
              Hủy
            </button>
            <button :disabled="busy || !canCreate || autoRun !== null">
              Bắt đầu
            </button>
          </div>
        </form>
      </section>
    </div>

    <div
      v-if="resultProject"
      class="modal-backdrop"
      @click.self="resultProjectId = ''"
    >
      <section
        class="workflow-modal result-modal"
        role="dialog"
        aria-modal="true"
        aria-labelledby="result-title"
      >
        <p class="eyebrow">
          TẠO TỰ ĐỘNG HOÀN TẤT
        </p>
        <div class="result-head">
          <div>
            <h2 id="result-title">
              Thông tin ý tưởng (Idea)
            </h2>
            <p>Tạo {{ new Date(resultProject.createdAt).toLocaleDateString() }} · Cập nhật lần cuối {{ relativeTime(resultProject.updatedAt) }}</p>
          </div>
          <StatusBadge
            kind="project"
            :status="resultProject.status"
          />
        </div>
        <dl class="result-grid">
          <div class="result-full">
            <dt>Tiêu đề dự án</dt>
            <dd>{{ resultProject.title }}</dd>
          </div>
          <div>
            <dt>Chủ đề (Topic)</dt>
            <dd>{{ resultProject.topic }}</dd>
          </div>
          <div>
            <dt>Thời lượng mục tiêu</dt>
            <dd>{{ resultProject.targetDurationSec }} giây</dd>
          </div>
          <div class="result-full">
            <dt>Ghi chú sản xuất (Notes)</dt>
            <dd>{{ resultProject.idea || 'Chưa có ghi chú.' }}</dd>
          </div>
        </dl>
        <div class="modal-actions">
          <button
            class="secondary"
            type="button"
            @click="resultProjectId = ''"
          >
            Đóng
          </button>
          <button
            type="button"
            @click="openResultDetail"
          >
            Xem chi tiết
          </button>
        </div>
      </section>
    </div>

    <div
      v-if="deleteTarget"
      class="modal-backdrop"
      @click.self="deleteTarget = null"
    >
      <section
        class="workflow-modal"
        role="dialog"
        aria-modal="true"
        aria-labelledby="delete-title"
      >
        <p class="eyebrow">
          XÓA DỰ ÁN
        </p>
        <h2 id="delete-title">
          Xóa dự án này?
        </h2>
        <p class="delete-name">
          “{{ deleteTarget.title }}” sẽ được gắn nhãn Đã xóa và chỉ còn xem được.
          <template v-if="selectedId === deleteTarget.id && hasUnsavedChanges">
            Các thay đổi chưa lưu sẽ bị bỏ.
          </template>
        </p>
        <div class="modal-actions">
          <button
            class="secondary"
            type="button"
            @click="deleteTarget = null"
          >
            Hủy
          </button>
          <button
            class="danger"
            type="button"
            :disabled="busy"
            @click="confirmDelete"
          >
            Xóa dự án
          </button>
        </div>
      </section>
    </div>

    <aside
      v-if="autoRun"
      class="pipeline-progress-card"
      aria-live="polite"
    >
      <div class="pipeline-progress-head">
        <div>
          <span
            class="pipeline-spinner"
            aria-hidden="true"
          />
          <strong>Đang tạo dự án tự động</strong>
        </div>
        <span aria-hidden="true">{{ autoRunElapsed }}</span>
      </div>
      <p>{{ autoRunStage }}</p>
      <p
        v-if="autoRunProject"
        class="pipeline-project-name"
      >
        {{ autoRunProject.title }}
      </p>
      <div
        class="pipeline-progress-track"
        aria-hidden="true"
      >
        <span />
      </div>
    </aside>

    <div
      class="toast-region"
      role="region"
      aria-label="Thông báo"
    >
      <article
        v-for="toast in toasts"
        :key="toast.id"
        class="toast-item"
        :class="toast.type"
      >
        <span
          class="material-symbols-outlined"
          aria-hidden="true"
        >{{ toast.type === 'success' ? 'check_circle' : 'error' }}</span>
        <p>{{ toast.message }}</p>
        <button
          type="button"
          aria-label="Đóng thông báo"
          @click="dismissToast(toast.id)"
        >
          ×
        </button>
      </article>
    </div>

    <div
      v-if="showAssetsDialog"
      class="modal-backdrop"
      @click.self="showAssetsDialog = false"
    >
      <section
        class="workflow-modal"
        role="dialog"
        aria-modal="true"
        aria-labelledby="assets-title"
      >
        <p class="eyebrow">
          NEXT WORKFLOW STAGE
        </p>
        <h2 id="assets-title">
          Chuyển dự án sang Assets?
        </h2>
        <p>Chỉ thực hiện sau khi kịch bản đã được duyệt.</p>
        <div class="modal-actions">
          <button
            class="secondary"
            @click="showAssetsDialog = false"
          >
            Hủy
          </button>
          <button
            :disabled="busy || !canReview || selectedProject?.status !== 'approved'"
            @click="confirmMoveToAssets"
          >
            Chuyển sang Assets
          </button>
        </div>
      </section>
    </div>
  </section>
</template>

<style scoped>
.page.content-studio { display: grid; grid-template-columns: 276px minmax(0, 1fr); align-items: start; width: 100%; max-width: none; min-height: calc(100vh - 56px); margin: 0; padding: 0; background: #f8fafc; }
.project-sidebar { position: sticky; top: 56px; display: flex; flex-direction: column; min-width: 0; height: calc(100vh - 56px); border-right: 1px solid #e2e8f0; background: #f8fafc; }
.sidebar-head { display: grid; gap: 8px; padding: 12px; border-bottom: 1px solid #e2e8f0; background: #fff; }
.sidebar-title-row { display: flex; align-items: center; justify-content: space-between; gap: 8px; }
.sidebar-title-row h2 { margin: 0; font-size: 14px; line-height: 20px; font-weight: 600; }
.new-project { min-height: 0; gap: 4px; padding: 4px 8px; border-radius: 8px; font-size: 12px; line-height: 14px; letter-spacing: .2px; }
.search-field { position: relative; }
.search-field > .material-symbols-outlined { position: absolute; top: 50%; left: 10px; color: #64748b; pointer-events: none; transform: translateY(-50%); }
.search-field input, .sidebar-head select { min-height: 0; padding: 6px 8px; border-radius: 8px; background: #f8fafc; font-size: 12px; line-height: 18px; }
.search-field input { padding-left: 32px; }
.sidebar-body { display: flex; flex: 1; flex-direction: column; gap: 4px; padding: 8px; overflow: auto; }
.idea-form { gap: 10px; margin-bottom: 4px; padding: 12px; border: 1px solid #e2e8f0; border-radius: 8px; background: #fff; }
.idea-form h3 { margin: 0; font-size: 14px; line-height: 20px; }
.project-card { display: flex; flex-direction: column; align-items: stretch; justify-content: flex-start; gap: 8px; width: 100%; min-height: 0; padding: 12px; color: #0f172a; background: #fff; border: 1px solid #e2e8f0; border-radius: 8px; box-shadow: 0 1px 2px rgb(15 23 42 / 4%); text-align: left; font-weight: 400; }
.project-card:hover:not(:disabled) { color: #0f172a; background: #fff; border-color: #c7d2fe; }
.project-card.active, .project-card.active:hover:not(:disabled) { border-color: #4f46e5; }
.project-card strong { overflow-wrap: anywhere; font-size: 14px; line-height: 20px; font-weight: 600; }
.project-card-meta { display: flex; align-items: center; justify-content: space-between; gap: 4px; }
.project-card-meta small { color: #475569; font-size: 12px; line-height: 18px; font-variant-numeric: tabular-nums; }
.progress-track { display: block; width: 100%; height: 6px; overflow: hidden; border-radius: 999px; background: #f1f5f9; }
.progress-fill { display: block; height: 100%; border-radius: 999px; background: #4f46e5; }
.workspace { display: flex; flex-direction: column; min-width: 0; background: #f8fafc; }
.workspace-header { position: sticky; top: 56px; z-index: 20; padding: 16px 24px 0; border-bottom: 1px solid #e2e8f0; background: #fff; }
.header-top { display: flex; flex-wrap: wrap; align-items: flex-start; justify-content: space-between; gap: 12px; margin-bottom: 12px; }
.header-meta { display: grid; gap: 4px; min-width: 0; }
.header-chips { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; }
.mono-code { color: #475569; font-family: "Red Hat Mono", Consolas, monospace; font-size: 12px; line-height: 16px; font-weight: 500; overflow-wrap: anywhere; }
.mono-primary { color: #4f46e5; }
.pill { display: inline-flex; align-items: center; padding: 2px 8px; border-radius: 999px; font-size: 12px; font-weight: 600; letter-spacing: .2px; line-height: 14px; white-space: nowrap; }
.pill-neutral { color: #1e293b; background: #f1f5f9; }
.workspace-header h1 { margin: 0; font-size: 22px; line-height: 28px; letter-spacing: -.3px; font-weight: 600; }
.header-actions { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; }
.role-label { color: #475569; font-size: 12px; }
.workflow-tabs { display: flex; align-items: center; gap: 24px; overflow-x: auto; }
.workflow-tabs button { flex: 0 0 auto; gap: 4px; min-height: 0; padding: 0 0 12px; color: #475569; background: transparent; border: 0; border-bottom: 2px solid transparent; border-radius: 0; font-size: 13px; line-height: 18px; font-weight: 500; white-space: nowrap; }
.workflow-tabs button:hover:not(:disabled) { color: #0f172a; background: transparent; }
.workflow-tabs button.active, .workflow-tabs button.active:hover:not(:disabled) { color: #4f46e5; border-bottom-color: #4f46e5; }
.workspace-alert { margin: 16px 16px 0; }
.workspace-panels { display: grid; gap: 16px; min-width: 0; }
.workspace-panels > .card { margin: 16px; padding: 20px; }
.panel { display: grid; gap: 16px; min-width: 0; padding: 24px; }
.panel-claims { padding: 16px; }
.surface { display: flex; flex-direction: column; gap: 12px; min-width: 0; padding: 16px; border: 1px solid #e2e8f0; border-radius: 12px; background: #fff; }
.surface h2, .surface h3 { margin: 0; font-size: 14px; line-height: 20px; font-weight: 600; }
.surface-head { display: flex; align-items: center; justify-content: space-between; gap: 8px; }
.hint { margin: 0; color: #475569; font-size: 12px; line-height: 18px; }
.panel-split { display: grid; grid-template-columns: repeat(12, minmax(0, 1fr)); gap: 16px; align-items: start; }
.panel-split > :first-child { grid-column: span 5; }
.panel-split > :last-child { grid-column: span 7; }
.mono-field { padding: 8px; background: #f8fafc; font-family: "Red Hat Mono", Consolas, monospace; font-size: 12px; line-height: 16px; font-weight: 500; }
.start-research { align-self: flex-start; padding: 8px 16px; border-radius: 8px; font-size: 13px; line-height: 18px; }
.library { gap: 0; padding: 0; overflow: hidden; }
.library-head { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 12px; padding: 12px; border-bottom: 1px solid #e2e8f0; }
.library-search { width: min(320px, 100%); }
.library-search input { min-height: 0; padding: 6px 8px 6px 32px; background: #f8fafc; font-size: 12px; line-height: 18px; }
.library-empty { padding: 12px; }
.table-wrap { overflow-x: auto; }
.source-table { width: 100%; border-collapse: collapse; text-align: left; }
.source-table th { padding: 12px; color: #475569; background: #f8fafc; border-bottom: 1px solid #e2e8f0; font-size: 12px; font-weight: 600; letter-spacing: .2px; line-height: 14px; white-space: nowrap; }
.source-table td { padding: 12px; color: #475569; border-top: 1px solid #e2e8f0; font-size: 13px; line-height: 20px; }
.source-table tbody tr:first-child td { border-top: 0; }
.source-table tbody tr { cursor: pointer; }
.source-table tbody tr:hover, .source-table tbody tr:focus-visible { background: #f8fafc; }
.source-table tbody tr.active { background: rgb(238 242 255 / 50%); }
.source-table td.source-title { min-width: 220px; color: #0f172a; font-size: 14px; font-weight: 600; }
.source-link-row, .source-card-actions { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; }
.source-link-row { justify-content: space-between; }
.source-detail h3 { margin-top: 4px; }
.source-claim-action { align-self: flex-start; }
.claim-metrics { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 12px; }
.metric { display: flex; align-items: center; justify-content: space-between; gap: 8px; padding: 12px; border: 1px solid #e2e8f0; border-radius: 12px; background: #fff; }
.metric span { color: #475569; font-size: 13px; line-height: 18px; font-weight: 500; }
.metric strong { color: #0f172a; font-size: 22px; line-height: 28px; letter-spacing: -.3px; font-weight: 600; font-variant-numeric: tabular-nums; }
.metric-success span, .metric-success strong { color: #15803d; }
.metric-warning span, .metric-warning strong { color: #b45309; }
.metric-error span, .metric-error strong { color: #b91c1c; }
.claim-list-column { padding: 12px; }
.claim-filters { display: flex; flex-wrap: wrap; gap: 8px; }
.claim-filters input { flex: 1; min-width: 120px; }
.claim-filters input, .claim-filters select { width: auto; min-height: 0; padding: 8px; border-radius: 8px; background: #f8fafc; font-size: 12px; line-height: 18px; }
.claim-filters input { width: 0; }
.claim-add-toggle { align-self: flex-start; }
.claim-create-form { padding: 12px; border: 1px solid #e2e8f0; border-radius: 8px; background: #f8fafc; }
.claim-carousel { display: grid; width: 100%; min-width: 0; gap: 8px; }
.claim-carousel-card { width: 100%; min-height: 112px; }
.claim-carousel-controls { display: grid; grid-template-columns: minmax(72px, auto) 1fr minmax(72px, auto); align-items: center; gap: 8px; }
.claim-carousel-controls button { display: inline-flex; align-items: center; justify-content: center; gap: 4px; min-width: 72px; }
.claim-carousel-position { color: #64748b; font-size: 12px; line-height: 18px; font-variant-numeric: tabular-nums; text-align: center; }
.claim-choice { display: flex; flex-direction: column; align-items: stretch; justify-content: flex-start; gap: 4px; min-height: 0; padding: 12px; color: #0f172a; background: #fff; border: 1px solid #e2e8f0; border-radius: 8px; text-align: left; font-weight: 400; }
.claim-choice:hover:not(:disabled) { color: #0f172a; background: #f8fafc; }
.claim-choice.active, .claim-choice.active:hover:not(:disabled) { background: rgb(238 242 255 / 40%); border-color: #4f46e5; }
.claim-choice strong { overflow-wrap: anywhere; font-size: 14px; line-height: 20px; font-weight: 600; }
.claim-choice small { color: #475569; font-size: 12px; line-height: 18px; overflow-wrap: anywhere; }
.claim-choice-top { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 4px; }
.claim-choice-top .mono-code { white-space: nowrap; }
.claim-choice-status, .claim-detail-chips, .claim-actions { display: flex; flex-wrap: wrap; align-items: center; gap: 4px; }
.create-script { align-self: stretch; margin-top: 4px; }
.claim-detail { gap: 16px; padding: 24px; }
.claim-detail-head { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 12px; padding-bottom: 12px; border-bottom: 1px solid #e2e8f0; }
.claim-detail-chips { gap: 8px; }
.mono-chip { padding: 4px 8px; color: #4f46e5; background: #eef2ff; border-radius: 6px; }
.claim-actions { gap: 8px; }
.btn-reject, .btn-verify, .btn-unverify { padding: 8px 12px; border-radius: 8px; font-size: 13px; line-height: 18px; }
.btn-reject { color: #7f1d1d; background: #fee2e2; }
.btn-reject:hover:not(:disabled) { color: #fff; background: #b91c1c; }
.btn-verify, .btn-verify:hover:not(:disabled) { color: #fff; background: #15803d; }
.btn-verify:hover:not(:disabled) { opacity: .95; }
.btn-unverify { color: #92400e; background: #ffedd5; }
.btn-unverify:hover:not(:disabled) { color: #fff; background: #c2410c; }
.trace-path { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; padding: 12px; border: 1px solid #e2e8f0; border-radius: 8px; background: #f8fafc; }
.trace-chip { padding: 2px 8px; color: #0f172a; background: #fff; border: 1px solid #e2e8f0; border-radius: 6px; font-family: "Red Hat Mono", Consolas, monospace; font-size: 12px; line-height: 16px; font-weight: 500; }
.trace-chip.trace-claim { color: #3730a3; background: #eef2ff; border-color: transparent; }
.trace-chip.trace-label, .trace-chip.trace-trust { font-family: inherit; font-weight: 600; letter-spacing: .2px; line-height: 14px; }
.trace-chip.trace-trust { color: #14532d; background: #dcfce7; border-color: transparent; }
.trace-arrow { color: #64748b; }
.detail-field { display: grid; gap: 4px; }
.field-label { color: #475569; font-size: 12px; line-height: 14px; font-weight: 600; letter-spacing: .2px; }
.claim-text { margin: 0; overflow-wrap: anywhere; font-size: 16px; line-height: 22px; letter-spacing: -.15px; font-weight: 600; }
.exact-quote { max-height: none; margin: 0; padding: 12px; overflow: visible; overflow-wrap: anywhere; white-space: pre-wrap; color: #0f172a; background: #f8fafc; border: 1px solid #e2e8f0; border-radius: 8px; font-size: 13px; line-height: 20px; font-style: italic; }
.source-card { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 12px; padding: 12px; border: 1px solid #e2e8f0; border-radius: 12px; background: #f8fafc; }
.source-card-copy { display: grid; gap: 4px; min-width: 0; }
.source-card-copy strong { font-size: 14px; line-height: 20px; font-weight: 600; }
.claim-detail-empty { padding: 24px; }
.section-heading, .scene-title, .editor-footer, .review-actions, .version-choice-heading { display: flex; align-items: center; justify-content: space-between; gap: 10px; }
.section-heading { margin-bottom: 14px; }
.section-heading h2 { margin: 4px 0; }
.section-heading h3 { margin: 0; }
.full-width { grid-column: 1 / -1; }
.scene-list { display: grid; gap: 10px; margin-top: 14px; }
.scene-editor, .context-card { min-width: 0; border: 1px solid #e5e9f0; border-radius: 10px; padding: 14px; background: white; }
.source-detail a { color: #3451bc; overflow-wrap: anywhere; }
blockquote { margin: 10px 0; padding-left: 12px; border-left: 3px solid #aab8ef; color: #52617b; max-height: 180px; overflow: auto; overflow-wrap: anywhere; }
.muted { color: #667085; }
.live-dot { display: inline-block; width: 8px; height: 8px; border-radius: 50%; background: #4c63d2; box-shadow: 0 0 0 4px #e6eaff; }
.job-list, .approval-checklist ul, .evidence-list { display: grid; gap: 8px; margin: 0; padding: 0; list-style: none; }
.approval-checklist ul { margin: 10px 0; }
.job-list li { display: flex; justify-content: space-between; align-items: center; gap: 12px; padding: 12px; border: 1px solid #e2e8f0; border-radius: 8px; background: #f8fafc; }
.job-list li div { display: grid; gap: 4px; min-width: 0; }
.job-list small, .job-error { color: #475569; font-size: 12px; line-height: 18px; font-variant-numeric: tabular-nums; overflow-wrap: anywhere; }
.job-list .job-error { color: #b91c1c; }
.evidence-list li { display: flex; align-items: center; justify-content: space-between; gap: 8px; padding: 9px; border-radius: 8px; background: #f8fafc; font-size: 13px; }
.scene-editor { display: grid; gap: 12px; }
.scene-editor.selected { border-color: #4f46e5; box-shadow: 0 0 0 2px rgb(79 70 229 / 8%); }
.scene-evidence { display: grid; gap: 4px; padding: 8px; border-radius: 7px; background: #f6f8fc; font-size: .76rem; overflow-wrap: anywhere; }
.scene-evidence blockquote { margin: 0; }
.scene-title h3 { margin: 0; }
.script-layout { display: grid; grid-template-columns: minmax(150px, 190px) minmax(300px, 1fr) minmax(240px, 290px); gap: 14px; align-items: start; margin-top: 12px; }
.version-history, .script-context { display: grid; gap: 9px; min-width: 0; }
.version-history { position: sticky; top: 12px; }
.version-history .section-heading { margin: 0; }
.version-choice { display: grid; gap: 6px; width: 100%; padding: 10px; color: #25304a; background: #fff; border: 1px solid #e5e9f0; border-radius: 9px; text-align: left; }
.version-choice.active { border-color: #4f46e5; background: #eef2ff; }
.version-choice small { color: #667085; }
.script-editor-column { min-width: 0; }
.script-title-row { display: grid; grid-template-columns: minmax(0, 1fr) auto; gap: 12px; align-items: end; }
.script-summary { display: grid; grid-template-columns: auto auto; gap: 2px 7px; align-items: center; padding: 10px; border-radius: 8px; background: #f5f6fa; }
.script-summary strong { color: #3730a3; text-align: right; }
.script-summary span { color: #667085; font-size: .75rem; }
.context-card h3 { margin: 6px 0 12px; }
.context-card h4 { margin: 14px 0 8px; }
.linked-claim { display: grid; gap: 7px; padding: 10px 0; border-top: 1px solid #edf0f5; }
.linked-claim p { margin: 0; font-size: .82rem; overflow-wrap: anywhere; }
.approval-checklist ul { margin: 12px 0 0; }
.approval-checklist li { display: flex; gap: 9px; align-items: flex-start; padding: 8px; border-radius: 8px; background: #fff5e4; color: #87570a; }
.approval-checklist li.passed { color: #166534; background: #dcfce7; }
.approval-checklist li > span { display: grid; place-items: center; flex: 0 0 20px; height: 20px; border-radius: 50%; background: rgb(255 255 255 / 75%); font-weight: 800; }
.approval-checklist li div { display: grid; gap: 3px; }
.approval-checklist li strong { font-size: .75rem; }
.approval-checklist li small { font-size: .7rem; }
.editor-footer, .review-actions { flex-wrap: wrap; margin-top: 14px; }
.editor-footer span { color: #657187; margin-right: auto; }
.review-actions { position: sticky; bottom: 0; z-index: 2; justify-content: flex-start; padding: 12px 0 2px; background: #fff; }
.permission-note { padding: 9px 10px; border-radius: 8px; color: #596579; background: #f1f3f7; font-size: .78rem; }
.workspace-modal, .workflow-modal { width: min(520px, calc(100vw - 32px)); max-height: calc(100dvh - 32px); overflow: auto; padding: 22px; border: 1px solid #e1e6ef; border-radius: 14px; background: #fff; box-shadow: 0 20px 60px rgb(22 32 56 / 22%); }
.task-center-modal { width: min(680px, calc(100vw - 32px)); }
.workflow-modal h2 { margin: 5px 0 12px; }
.modal-backdrop { position: fixed; z-index: 100; inset: 0; display: grid; place-items: center; padding: 16px; background: rgb(19 29 49 / 45%); }
.modal-actions { display: flex; justify-content: flex-end; gap: 9px; flex-wrap: wrap; margin-top: 18px; }
.icon-button { min-width: 34px; min-height: 34px; padding: 5px 10px; color: #475467; background: #f1f3f7; font-size: 1.15rem; }
.visually-hidden { position: absolute; width: 1px; height: 1px; padding: 0; margin: -1px; overflow: hidden; clip: rect(0, 0, 0, 0); white-space: nowrap; border: 0; }
.workspace-panels button:focus-visible, .project-sidebar button:focus-visible { outline: 3px solid #9db5ff; outline-offset: 2px; }
@media (max-width: 1250px) {
  .script-layout { grid-template-columns: minmax(145px, 180px) minmax(0, 1fr); }
  .script-context { grid-column: 1 / -1; grid-template-columns: repeat(2, minmax(0, 1fr)); }
}
@media (max-width: 1100px) {
  .panel-split { grid-template-columns: minmax(0, 1fr); }
  .panel-split > :first-child, .panel-split > :last-child { grid-column: auto; }
  .claim-metrics { grid-template-columns: repeat(2, minmax(0, 1fr)); }
}
@media (max-width: 950px) {
  .version-history { position: static; }
}
@media (max-width: 760px) {
  .page.content-studio { grid-template-columns: minmax(0, 1fr); overflow-x: clip; }
  .project-sidebar { position: static; height: auto; max-height: 360px; border-right: 0; border-bottom: 1px solid #e2e8f0; }
  .workspace-header { position: static; padding: 16px 14px 0; }
  .panel { padding: 16px 14px; }
  .workspace-panels > .card { margin: 14px; }
  .script-layout { grid-template-columns: minmax(0, 1fr); }
  .version-history { grid-template-columns: repeat(auto-fit, minmax(135px, 1fr)); }
  .version-history .section-heading { grid-column: 1 / -1; }
  .script-context { grid-column: auto; grid-template-columns: minmax(0, 1fr); }
  .script-title-row { grid-template-columns: 1fr; }
  .editor-footer, .review-actions { align-items: stretch; }
  .review-actions button { flex: 1 1 auto; }
  .claim-detail { padding: 16px; }
}
@media (max-width: 420px) {
  .workspace-panels > .card { padding: 15px; }
  .claim-metrics { grid-template-columns: minmax(0, 1fr); }
  .claim-actions button { flex: 1 1 100%; }
  .modal-actions button { flex: 1 1 100%; }
}

.script-target { color: #475569; font-size: 12px; line-height: 18px; font-variant-numeric: tabular-nums; }

.idea-panel { width: 100%; max-width: 960px; padding: 24px; }
.idea-card { display: grid; gap: 16px; padding: 24px; border: 1px solid #e2e8f0; border-radius: 12px; background: #fff; }
.idea-card-head { display: flex; align-items: flex-start; justify-content: space-between; gap: 12px; padding-bottom: 12px; border-bottom: 1px solid #e2e8f0; }
.idea-card-head h2 { margin: 0 0 4px; font-size: 16px; line-height: 22px; }
.idea-card-head p { margin: 0; color: #475569; font-size: 12px; line-height: 18px; }
.idea-form-grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 16px; }
.idea-form-grid label { display: grid; gap: 4px; color: #0f172a; font-size: 13px; line-height: 18px; font-weight: 500; }
.idea-form-grid input, .idea-form-grid select, .idea-form-grid textarea { background: #fff; }
.idea-full { grid-column: 1 / -1; }
.idea-actions { grid-column: 1 / -1; display: flex; justify-content: flex-end; }

.script-panel { min-width: 0; padding: 16px; }
.script-layout { display: grid; grid-template-columns: 180px minmax(360px, 6fr) minmax(280px, 4fr); gap: 16px; align-items: start; }
.script-layout .surface { display: grid; }
.version-history { position: sticky; top: 224px; min-width: 0; gap: 8px; padding: 12px; }
.version-history-head { display: flex; align-items: center; justify-content: space-between; gap: 8px; }
.version-history-head h2 { margin: 0; font-size: 14px; line-height: 20px; }
.version-history-head .icon-button { min-width: 28px; min-height: 28px; padding: 4px; background: transparent; }
.version-choice { display: grid; align-items: stretch; gap: 4px; width: 100%; min-height: 0; padding: 8px; color: #0f172a; background: #fff; border: 1px solid #e2e8f0; border-radius: 8px; text-align: left; font-weight: 400; }
.version-choice:hover:not(:disabled) { color: #0f172a; background: #f8fafc; }
.version-choice.active, .version-choice.active:hover:not(:disabled) { background: #eef2ff; border-color: rgb(79 70 229 / 40%); }
.version-choice-heading { display: flex; align-items: center; justify-content: space-between; gap: 4px; font-family: "Red Hat Mono", Consolas, monospace; font-size: 12px; }
.version-choice small { color: #475569; font-size: 12px; line-height: 18px; font-variant-numeric: tabular-nums; }
.script-editor-column { min-width: 0; }
.script-edit-form { display: grid; gap: 16px; }
.script-meta-bar { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 12px; padding: 12px; border: 1px solid #e2e8f0; border-radius: 12px; background: #fff; }
.script-meta-bar strong { display: block; font-size: 14px; line-height: 20px; }
.script-metrics { display: flex; flex-wrap: wrap; gap: 12px; margin-top: 2px; color: #15803d; font-family: "Red Hat Mono", Consolas, monospace; font-size: 12px; line-height: 16px; font-variant-numeric: tabular-nums; }
.script-metrics .invalid { color: #b45309; }
.script-meta-actions { display: flex; flex-wrap: wrap; gap: 8px; }
.script-meta-actions button { flex: 0 0 auto; white-space: nowrap; }
.script-meta-actions .secondary { color: #0f172a; }
.scene-list { display: grid; gap: 12px; }
.scene-editor { display: grid; gap: 16px; min-width: 0; padding: 16px; border: 1px solid #e2e8f0; border-radius: 12px; background: #fff; cursor: pointer; box-shadow: none; }
.scene-editor.selected { border-color: #4f46e5; box-shadow: 0 1px 2px rgb(15 23 42 / 4%); }
.scene-editor-head, .scene-collapsed-head { display: flex; align-items: center; justify-content: space-between; gap: 8px; }
.scene-editor-head { align-items: flex-start; }
.scene-title { display: flex; align-items: flex-start; gap: 8px; min-width: 0; flex: 1 1 auto; }
.scene-title h3, .scene-collapsed-head h3 { min-width: 0; margin: 0; overflow-wrap: anywhere; white-space: normal; font-size: 14px; line-height: 20px; }
.scene-collapsed-head h3 { overflow: hidden; display: -webkit-box; -webkit-box-orient: vertical; -webkit-line-clamp: 3; }
.scene-actions { flex: 0 0 auto; }
.scene-list { width: 100%; min-width: 0; overflow: hidden; }
.scene-number { flex: 0 0 auto; padding: 2px 8px; color: #3730a3; background: #eef2ff; border-radius: 6px; font-family: "Red Hat Mono", Consolas, monospace; font-size: 12px; line-height: 16px; }
.scene-actions { display: flex; align-items: center; gap: 8px; }
.scene-duration { color: #475569; font-family: "Red Hat Mono", Consolas, monospace; font-size: 12px; line-height: 16px; font-variant-numeric: tabular-nums; }
.icon-delete { display: inline-grid; place-items: center; min-width: 28px; min-height: 28px; padding: 4px; background: transparent; color: #475569; }
.icon-delete:hover:not(:disabled) { background: #fee2e2; color: #b91c1c; }
.scene-fields { display: grid; width: 100%; min-width: 0; gap: 12px; }
.scene-fields label { display: grid; width: 100%; min-width: 0; gap: 4px; color: #475569; font-size: 12px; line-height: 14px; font-weight: 600; letter-spacing: .2px; }
.scene-fields input, .scene-fields textarea, .scene-fields select { width: 100%; max-width: 100%; min-width: 0; box-sizing: border-box; background: #f8fafc; border: 1px solid #e2e8f0; font-size: 13px; line-height: 20px; font-weight: 400; letter-spacing: 0; }
.scene-fields textarea { min-height: 44px; max-height: 360px; height: auto; resize: vertical; overflow-y: auto; overflow-wrap: anywhere; word-break: break-word; white-space: pre-wrap; }
.scene-fields select[multiple] { height: 70px; overflow-y: auto; }
.scene-field-row { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 12px; }
.scene-field-row label { min-width: 0; }
.scene-duration-field { width: 100%; max-width: 180px; }
.scene-collapsed-head { min-width: 0; }
.scene-collapsed-head > div:first-child { display: flex; align-items: center; gap: 8px; min-width: 0; }
.scene-collapsed-head .scene-number { color: #475569; background: #f1f5f9; }
.scene-collapsed-meta { display: flex; flex-wrap: wrap; align-items: center; justify-content: flex-end; gap: 8px; }
.scene-claim-status { padding: 2px 8px; color: #14532d; background: #dcfce7; border-radius: 999px; font-size: 12px; line-height: 14px; font-weight: 600; }
.scene-editor:not(.selected) .scene-collapsed-meta .scene-claim-status:first-of-type { color: #78350f; background: #fef3c7; }
.script-context { display: grid; gap: 16px; min-width: 0; }
.context-card { display: grid; gap: 12px; min-width: 0; padding: 16px; border: 1px solid #e2e8f0; border-radius: 12px; background: #fff; }
.context-card-head { display: flex; align-items: center; justify-content: space-between; gap: 8px; padding-bottom: 8px; border-bottom: 1px solid #e2e8f0; }
.context-card-head h2 { margin: 0; font-size: 14px; line-height: 20px; }
.context-card-head > span { color: #475569; font-family: "Red Hat Mono", Consolas, monospace; font-size: 12px; line-height: 16px; font-variant-numeric: tabular-nums; }
.traceability { display: grid; gap: 8px; }
.traceability-head { display: flex; align-items: center; justify-content: space-between; gap: 8px; color: #475569; font-size: 12px; font-weight: 600; }
.linked-claim { display: flex; flex-direction: column; width: 100%; min-width: 0; gap: 8px; padding: 12px; border: 1px solid #e2e8f0; border-radius: 8px; background: #f8fafc; }
.linked-claim-head { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 6px; color: #4f46e5; font-family: "Red Hat Mono", Consolas, monospace; font-size: 12px; }
.linked-claim p { width: 100%; min-width: 0; margin: 0; color: #0f172a; font-size: 12px; line-height: 18px; overflow-wrap: anywhere; }
.scene-evidence { display: flex; flex-flow: row nowrap; align-items: flex-start; width: 100%; min-width: 0; gap: 10px; margin-top: 4px; padding-top: 8px; border-top: 1px solid #e2e8f0; color: #475569; font-size: 12px; line-height: 18px; }
.scene-evidence-source { flex: 1 1 180px; min-width: 0; overflow-wrap: anywhere; }
.scene-evidence-actions { display: flex; flex: 0 1 220px; flex-direction: column; align-items: flex-start; min-width: 0; gap: 6px; }
.scene-evidence-actions a { width: 100%; color: #4f46e5; overflow-wrap: anywhere; }
.scene-evidence button { min-height: 0; padding: 0; color: #4f46e5; background: transparent; border: 0; font-size: 12px; }
.scene-evidence button:hover:not(:disabled) { background: transparent; text-decoration: underline; }
.approval-checklist ul { display: grid; gap: 8px; margin: 0; padding: 0; list-style: none; }
.approval-checklist li { display: flex; align-items: flex-start; gap: 8px; padding: 8px; color: #b45309; background: #fff8e1; border: 1px solid #fde68a; border-radius: 8px; }
.approval-checklist li.passed { color: #166534; background: #fff; border-color: transparent; }
.approval-checklist li .material-symbols-outlined { flex: 0 0 18px; width: 18px; height: 18px; margin-top: 1px; font-size: 18px; }
.approval-checklist li div { display: grid; gap: 2px; }
.approval-checklist li strong { font-size: 13px; line-height: 18px; }
.approval-checklist li small { color: #475569; font-size: 12px; line-height: 18px; }
.approval-checklist li:not(.passed) small { color: #78350f; }
.context-card-head > span.ready { color: #15803d; }
.approval-actions { display: grid; gap: 8px; padding-top: 12px; border-top: 1px solid #e2e8f0; }
.approval-actions > div { display: flex; flex-wrap: wrap; gap: 8px; }
.approval-actions button { flex: 1 1 120px; }
.approval-actions p { margin: 0; color: #475569; text-align: center; font-size: 12px; line-height: 18px; }
.approval-actions button.success { background: #15803d; }
.approval-actions button.assets-action { width: 100%; opacity: .45; }
.reader-notice { padding: 8px; color: #475569; background: #f1f5f9; border-radius: 8px; text-align: center; font-size: 12px; line-height: 18px; }

@media (max-width: 1250px) {
  .script-layout { grid-template-columns: 170px minmax(0, 1fr) 280px; }
  .scene-evidence { flex-wrap: wrap; }
  .scene-evidence-source { flex-basis: 100%; }
  .scene-evidence-actions { flex-basis: 100%; flex-direction: row; flex-wrap: wrap; align-items: center; }
}
@media (max-width: 1100px) {
  .script-layout { grid-template-columns: 170px minmax(0, 1fr); }
  .script-context { grid-column: 1 / -1; grid-template-columns: repeat(2, minmax(0, 1fr)); }
}
@media (max-width: 760px) {
  .idea-panel { padding: 16px 14px; }
  .idea-card { padding: 16px; }
  .idea-form-grid { grid-template-columns: minmax(0, 1fr); }
  .idea-full, .idea-actions { grid-column: auto; }
  .script-panel { padding: 16px 14px; }
  .script-layout { grid-template-columns: minmax(0, 1fr); }
  .version-history { position: static; grid-template-columns: repeat(auto-fit, minmax(140px, 1fr)); }
  .version-history-head { grid-column: 1 / -1; }
  .script-context { grid-column: auto; grid-template-columns: minmax(0, 1fr); }
  .scene-editor { padding: 12px; }
  .scene-editor-head { align-items: flex-start; }
  .scene-title { align-items: flex-start; }
  .scene-title h3 { white-space: normal; }
  .scene-field-row { grid-template-columns: minmax(0, 1fr); }
  .scene-collapsed-head { align-items: flex-start; }
  .scene-collapsed-meta { max-width: 180px; }
}
.toast-region { position: fixed; z-index: 1000; top: 72px; right: 20px; display: grid; gap: 10px; width: min(380px, calc(100vw - 40px)); pointer-events: none; }
.toast-item { display: grid; grid-template-columns: 24px 1fr 24px; align-items: start; gap: 8px; padding: 12px; border: 1px solid #e2e8f0; border-radius: 10px; background: #fff; box-shadow: 0 14px 32px rgb(15 23 42 / 18%); pointer-events: auto; }
.toast-item.success { border-left: 4px solid #15803d; }
.toast-item.error { border-left: 4px solid #dc2626; }
.toast-item.success > .material-symbols-outlined { color: #15803d; }
.toast-item.error > .material-symbols-outlined { color: #dc2626; }
.toast-item p { margin: 1px 0 0; color: #334155; font-size: 13px; line-height: 18px; }
.toast-item button { width: 24px; height: 24px; min-height: 24px; padding: 0; border: 0; background: transparent; color: #64748b; box-shadow: none; }
.pipeline-progress-card { position: fixed; z-index: 90; right: 20px; bottom: 20px; width: min(360px, calc(100vw - 40px)); padding: 12px 14px; border: 1px solid #c7d2fe; border-radius: 10px; background: #eef2ff; box-shadow: 0 14px 32px rgb(15 23 42 / 18%); }
.pipeline-progress-head { display: flex; align-items: center; justify-content: space-between; gap: 12px; color: #3730a3; font-size: 13px; font-variant-numeric: tabular-nums; }
.pipeline-progress-head > div { display: flex; align-items: center; gap: 8px; }
.pipeline-progress-card p { margin: 8px 0; color: #4f46e5; font-size: 12px; }
.pipeline-progress-card p.pipeline-project-name { color: #334155; overflow-wrap: anywhere; }
.pipeline-progress-track { height: 7px; overflow: hidden; border-radius: 99px; background: #c7d2fe; }
.pipeline-progress-track span { display: block; width: 40%; height: 100%; border-radius: inherit; background: #4f46e5; animation: indeterminate 1400ms ease-in-out infinite; }
.pipeline-spinner { flex: 0 0 auto; width: 16px; height: 16px; border: 2px solid #c7d2fe; border-top-color: #4f46e5; border-radius: 50%; animation: spin 800ms linear infinite; }
.auto-project-tag, .running-project-tag, .deleted-project-tag { display: inline-flex; align-items: center; gap: 3px; padding: 2px 6px; border-radius: 999px; font-size: 10px; line-height: 14px; white-space: nowrap; }
.auto-project-tag { color: #3730a3; background: #eef2ff; border: 1px solid #c7d2fe; }
.running-project-tag { color: #92400e; background: #fef3c7; border: 1px solid #fde68a; }
.running-project-tag .pipeline-spinner { width: 10px; height: 10px; }
.deleted-project-tag { color: #991b1b; background: #fee2e2; border: 1px solid #fca5a5; font-weight: 600; }
.auto-project-tag .material-symbols-outlined, .deleted-project-tag .material-symbols-outlined { font-size: 12px; }
@keyframes spin { to { transform: rotate(360deg); } }
@keyframes indeterminate { from { transform: translateX(-100%); } to { transform: translateX(250%); } }
@media (prefers-reduced-motion: reduce) {
  .pipeline-spinner { animation-duration: 1600ms; }
  .pipeline-progress-track span { width: 100%; animation: none; }
}

.sidebar-title-row, .sidebar-title-actions { flex-wrap: wrap; }
.sidebar-title-actions { display: flex; gap: 6px; }
.project-item { position: relative; flex: 0 0 auto; }
.project-item .project-card { height: 100%; }
.project-item .project-card strong { padding-right: 30px; }
.project-card-meta { flex-wrap: wrap; justify-content: flex-start; }
.project-card-meta small { margin-left: auto; }
.project-delete { position: absolute; top: 8px; right: 8px; width: 28px; min-height: 28px; height: 28px; padding: 0; color: #64748b; background: transparent; border: 0; border-radius: 6px; }
.project-delete:hover:not(:disabled) { color: #b91c1c; background: #fee2e2; }
.project-item.deleted .project-card, .project-item.deleted .project-card:hover:not(:disabled) { border: 1px dashed #f87171; background: #fef2f2; }
.project-item.deleted .project-card.active { border-style: solid; border-color: #dc2626; }
.project-item.deleted .project-card strong { color: #7f1d1d; }
.project-item.deleted .progress-track { background: #fee2e2; }
.project-item.deleted .progress-fill { background: #f87171; }
.back-to-list { min-height: 0; gap: 4px; margin-bottom: 10px; padding: 0; color: #4f46e5; background: transparent; border: 0; font-size: 12px; line-height: 18px; }
.back-to-list:hover:not(:disabled) { color: #3730a3; background: transparent; }
.delete-project-button { min-height: 0; gap: 4px; padding: 6px 10px; color: #b91c1c; font-size: 12px; }

.page.content-studio.list-mode { grid-template-columns: minmax(0, 1fr); }
.list-mode .project-sidebar { position: static; width: 100%; max-width: 1200px; height: auto; max-height: none; margin: 0 auto; border: 0; }
.list-mode .sidebar-head { grid-template-columns: minmax(0, 1fr) minmax(0, 220px); padding: 20px 24px; border: 0; background: transparent; }
.list-mode .sidebar-title-row { grid-column: 1 / -1; }
.list-mode .sidebar-title-row h2 { font-size: 22px; line-height: 28px; }
.list-mode .new-project { padding: 8px 12px; }
.list-mode .search-field input, .list-mode .sidebar-head select { background: #fff; }
.list-mode .sidebar-body { display: grid; grid-template-columns: repeat(auto-fill, minmax(min(280px, 100%), 1fr)); align-content: start; gap: 12px; padding: 0 24px 24px; overflow: visible; }
.list-mode .sidebar-body > .empty, .list-mode .sidebar-body > .permission-note, .list-mode .idea-form { grid-column: 1 / -1; }
.list-mode .idea-form { width: 100%; max-width: 640px; }

.workflow-modal.result-modal { width: min(640px, calc(100vw - 32px)); }
.result-head { display: flex; flex-wrap: wrap; align-items: flex-start; justify-content: space-between; gap: 8px; padding-bottom: 12px; border-bottom: 1px solid #e2e8f0; }
.result-head > div { min-width: 0; }
.result-head h2 { margin: 0 0 4px; }
.result-head p { margin: 0; color: #475569; font-size: 12px; line-height: 18px; }
.result-grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 14px; margin: 16px 0 0; }
.result-grid > div { min-width: 0; }
.result-full { grid-column: 1 / -1; }
.result-grid dt { margin-bottom: 4px; color: #475569; font-size: 12px; font-weight: 600; }
.result-grid dd { margin: 0; padding: 8px 10px; border: 1px solid #e2e8f0; border-radius: 8px; background: #f8fafc; color: #0f172a; font-size: 13px; line-height: 20px; white-space: pre-wrap; overflow-wrap: anywhere; }
.delete-name { overflow-wrap: anywhere; }
@media (max-width: 560px) {
  .result-grid { grid-template-columns: minmax(0, 1fr); }
  .list-mode .sidebar-head { grid-template-columns: minmax(0, 1fr); padding: 16px 14px; }
  .list-mode .sidebar-body { padding: 0 14px 120px; }
}
</style>
