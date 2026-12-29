<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import {
  createClaim, createProject, decideVersion, generateScript, getJob, listClaims, listProjects,
  listJobs, listSources, listVersions, moveToAssets, researchProject, reviewClaim, saveVersion, updateProject,
  type AiJob, type Claim, type Project, type ProjectStatus, type Scene, type ScriptVersion, type Source,
} from '../api/content'
import { errorMessage } from '../api/errors'
import { useChannelStore } from '../stores/channelStore'
import StatusBadge from '../components/content-workflow/StatusBadge.vue'
import WorkflowStepper from '../components/content-workflow/WorkflowStepper.vue'

const channelId = String(useRoute().params.channelId)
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
const projectStatusFilter = ref<ProjectStatus | 'all'>('all')
const sourceSearch = ref('')
const claimSearch = ref('')
const claimStatusFilter = ref<Claim['status'] | 'all'>('all')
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
let pollTimer: number | undefined
let pollAttempts = 0
let clockTimer: number | undefined

const selectedProject = computed(() => projects.value.find((item) => item.id === selectedId.value) ?? null)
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
const canEdit = computed(() => role.value === 'editor' || role.value === 'owner')
const canReview = computed(() => role.value === 'reviewer' || role.value === 'owner')
const filteredProjects = computed(() => {
  const query = projectSearch.value.trim().toLocaleLowerCase()
  return projects.value
    .filter((project) => projectStatusFilter.value === 'all' || project.status === projectStatusFilter.value)
    .filter((project) => !query || `${project.title} ${project.topic}`.toLocaleLowerCase().includes(query))
    .sort((a, b) => b.updatedAt.localeCompare(a.updatedAt))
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
const projectTabs = computed(() => [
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
      return source?.credibility === 'trusted' && evidence.quote.length > 0 && source.excerpt.includes(evidence.quote)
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

function stageProgress(status: ProjectStatus): number {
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
})
onUnmounted(() => {
  if (pollTimer !== undefined) window.clearTimeout(pollTimer)
  if (clockTimer !== undefined) window.clearInterval(clockTimer)
  window.removeEventListener('beforeunload', warnBeforeUnload)
})

watch(selectedId, async (projectId) => {
  if (!projectId) return
  jobs.value = []
  activeJob.value = null
  const project = projects.value.find((item) => item.id === projectId)
  if (project) projectForm.value = {
    title: project.title,
    topic: project.topic,
    idea: project.idea,
    targetDurationSec: project.targetDurationSec,
  }
  await loadWorkspace()
})
watch(selectedVersion, (version) => {
  if (!version) return
  draftTitle.value = version.title
  draftScenes.value = version.scenes.map((scene) => ({ ...scene, claimIds: [...scene.claimIds] }))
})

async function loadProjects(): Promise<void> {
  loading.value = true
  error.value = ''
  try {
    projects.value = await listProjects(channelId)
    if (!selectedId.value && projects.value.length) selectedId.value = projects.value[0].id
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
}

function updateSceneDuration(scene: Scene, event: Event): void {
  const target = event.target
  if (target instanceof HTMLInputElement) {
    scene.estDurationMs = Number(target.value) * 1000
  }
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
  }
}

async function loadWorkspace(): Promise<void> {
  error.value = ''
  try {
    const [nextSources, nextClaims, nextVersions] = await Promise.all([
      listSources(channelId, selectedId.value),
      listClaims(channelId, selectedId.value),
      listVersions(channelId, selectedId.value),
    ])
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
  } catch (reason) {
    error.value = errorMessage(reason)
  }
  await loadJobs()
}

async function createIdea(): Promise<void> {
  if (!canEdit.value) return
  busy.value = true
  error.value = ''
  try {
    const project = await createProject(channelId, newProject.value)
    projects.value.unshift(project)
    if (hasUnsavedChanges.value) {
      pendingProjectId.value = project.id
      showUnsavedDialog.value = true
    } else {
      selectedId.value = project.id
    }
    newProject.value = { title: '', topic: '', idea: '', targetDurationSec: 60 }
    notice.value = 'Đã tạo ý tưởng mới.'
  } catch (reason) {
    error.value = errorMessage(reason)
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
  } catch (reason) {
    error.value = errorMessage(reason)
  } finally {
    busy.value = false
  }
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
  <section class="page content-studio">
    <aside class="project-sidebar">
      <div class="sidebar-head">
        <div class="sidebar-title-row">
          <h2>Dự án ({{ projects.length }})</h2>
          <button
            v-if="canEdit"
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
          <button :disabled="busy || !canEdit">
            Tạo dự án
          </button>
        </form>
        <button
          v-for="project in filteredProjects"
          :key="project.id"
          class="project-card"
          :class="{ active: selectedId === project.id }"
          type="button"
          @click="selectProject(project.id)"
        >
          <strong>{{ project.title }}</strong>
          <span class="project-card-meta">
            <StatusBadge
              kind="project"
              :status="project.status"
            />
            <small>{{ relativeTime(project.updatedAt) }}</small>
          </span>
          <span
            class="progress-track"
            aria-hidden="true"
          >
            <span
              class="progress-fill"
              :style="{ width: `${stageProgress(project.status)}%` }"
            />
          </span>
        </button>
        <p
          v-if="!projects.length && !loading"
          class="empty"
        >
          Chưa có dự án. Tạo ý tưởng đầu tiên.
        </p>
        <p
          v-else-if="!filteredProjects.length"
          class="empty"
        >
          Không tìm thấy dự án phù hợp.
        </p>
        <p
          v-if="!canEdit"
          class="permission-note"
        >
          Bạn có quyền xem. Chỉ Editor hoặc Owner mới có thể tạo và sửa nội dung.
        </p>
      </div>
    </aside>

    <div class="workspace">
      <header
        v-if="selectedProject"
        class="workspace-header"
      >
        <div class="header-top">
          <div class="header-meta">
            <div class="header-chips">
              <span class="mono-code">{{ shortCode('PRJ', selectedProject.id) }}</span>
              <span
                v-if="channelName"
                class="pill pill-neutral"
              >{{ channelName }}</span>
              <StatusBadge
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
              class="secondary ai-script-button"
              type="button"
              :disabled="busy || !canEdit"
              @click="createScript"
            >
              <span
                class="material-symbols-outlined"
                aria-hidden="true"
              >auto_fix_high</span>
              Tạo Script bằng AI
            </button>
          </div>
        </div>
        <WorkflowStepper
          :status="selectedProject.status"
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
      <p
        v-if="error"
        class="error workspace-alert"
        role="alert"
      >
        {{ error }}
      </p>
      <p
        v-if="notice"
        class="success workspace-alert"
        role="status"
      >
        {{ notice }}
      </p>

      <div
        v-if="selectedProject"
        class="workspace-panels"
      >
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
                Nhập danh sách URL HTTPS (mỗi dòng một URL). Chỉ hỗ trợ nguồn WHO, UNICEF và Bộ Y tế Việt Nam.
              </p>
              <textarea
                v-model="seedUrls"
                class="mono-field"
                rows="4"
                aria-label="URL nguồn chính thức"
                placeholder="https://www.who.int/..."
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
              <div class="claim-list">
                <button
                  v-for="claim in filteredClaims"
                  :key="claim.id"
                  type="button"
                  class="claim-choice"
                  :class="{ active: selectedClaimId === claim.id }"
                  @click="selectedClaimId = claim.id"
                >
                  <span class="claim-choice-top">
                    <span
                      class="mono-code"
                      :class="{ 'mono-primary': selectedClaimId === claim.id }"
                    >{{ shortCode('CLM', claim.id) }}</span>
                    <span class="claim-choice-status">
                      <StatusBadge
                        kind="risk"
                        :status="claim.riskLevel"
                      />
                      <StatusBadge
                        kind="claim"
                        :status="claim.status"
                      />
                    </span>
                  </span>
                  <strong>{{ claim.text }}</strong>
                  <small>{{ claimSummaryLine(claim) }}</small>
                </button>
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
                          />
                        </label>
                        <div class="scene-field-row">
                          <label>Text Overlay
                            <input
                              v-model="scene.onScreenText"
                              type="text"
                              :disabled="!canEdit || selectedVersion.status === 'approved' || selectedVersion.status === 'in_review'"
                            >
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
                          <input
                            v-model="scene.visualBrief"
                            type="text"
                            :disabled="!canEdit || selectedVersion.status === 'approved' || selectedVersion.status === 'in_review'"
                          >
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
                Chưa có version. Tạo kịch bản từ ít nhất một claim đã xác nhận.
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
                        <div>
                          <span>Nguồn: {{ evidence.source?.publisher ?? evidence.title }}</span>
                          <span> · Trust: {{ evidence.source?.credibility === 'trusted' ? 'High' : 'Unverified' }}</span>
                        </div>
                        <button
                          type="button"
                          @click="selectedClaimId = entry.claim.id; activeTab = 'claims'"
                        >
                          Xem nguồn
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
                  v-else-if="canReview"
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
                  v-else
                  class="reader-notice"
                >
                  Chế độ chỉ xem (Reader): bạn không có quyền chỉnh sửa hoặc phê duyệt.
                </div>
              </section>
            </aside>
          </div>
        </section>
      </div>
      <section
        v-else-if="!loading"
        class="card empty"
      >
        Chọn một dự án hoặc tạo ý tưởng mới để bắt đầu.
      </section>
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
              <strong>{{ job.type === 'research' ? 'Nghiên cứu' : 'Tạo kịch bản' }}</strong>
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
          Chuyển sang dự án khác?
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
.claim-list { display: grid; gap: 8px; }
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
.btn-reject, .btn-verify { padding: 8px 12px; border-radius: 8px; font-size: 13px; line-height: 18px; }
.btn-reject { color: #7f1d1d; background: #fee2e2; }
.btn-reject:hover:not(:disabled) { color: #fff; background: #b91c1c; }
.btn-verify, .btn-verify:hover:not(:disabled) { color: #fff; background: #15803d; }
.btn-verify:hover:not(:disabled) { opacity: .95; }
.trace-path { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; padding: 12px; border: 1px solid #e2e8f0; border-radius: 8px; background: #f8fafc; }
.trace-chip { padding: 2px 8px; color: #0f172a; background: #fff; border: 1px solid #e2e8f0; border-radius: 6px; font-family: "Red Hat Mono", Consolas, monospace; font-size: 12px; line-height: 16px; font-weight: 500; }
.trace-chip.trace-claim { color: #3730a3; background: #eef2ff; border-color: transparent; }
.trace-chip.trace-label, .trace-chip.trace-trust { font-family: inherit; font-weight: 600; letter-spacing: .2px; line-height: 14px; }
.trace-chip.trace-trust { color: #14532d; background: #dcfce7; border-color: transparent; }
.trace-arrow { color: #64748b; }
.detail-field { display: grid; gap: 4px; }
.field-label { color: #475569; font-size: 12px; line-height: 14px; font-weight: 600; letter-spacing: .2px; }
.claim-text { margin: 0; overflow-wrap: anywhere; font-size: 16px; line-height: 22px; letter-spacing: -.15px; font-weight: 600; }
.exact-quote { max-height: none; margin: 0; padding: 12px; overflow: visible; color: #0f172a; background: #f8fafc; border: 1px solid #e2e8f0; border-radius: 8px; font-size: 13px; line-height: 20px; font-style: italic; }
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
.ai-script-button { color: #0f172a; }
.ai-script-button .material-symbols-outlined { color: #4f46e5; }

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
.scene-title { display: flex; align-items: center; gap: 8px; min-width: 0; }
.scene-title h3, .scene-collapsed-head h3 { overflow: hidden; margin: 0; text-overflow: ellipsis; white-space: nowrap; font-size: 14px; line-height: 20px; }
.scene-number { flex: 0 0 auto; padding: 2px 8px; color: #3730a3; background: #eef2ff; border-radius: 6px; font-family: "Red Hat Mono", Consolas, monospace; font-size: 12px; line-height: 16px; }
.scene-actions { display: flex; align-items: center; gap: 8px; }
.scene-duration { color: #475569; font-family: "Red Hat Mono", Consolas, monospace; font-size: 12px; line-height: 16px; font-variant-numeric: tabular-nums; }
.icon-delete { display: inline-grid; place-items: center; min-width: 28px; min-height: 28px; padding: 4px; background: transparent; color: #475569; }
.icon-delete:hover:not(:disabled) { background: #fee2e2; color: #b91c1c; }
.scene-fields { display: grid; gap: 12px; }
.scene-fields label { display: grid; gap: 4px; color: #475569; font-size: 12px; line-height: 14px; font-weight: 600; letter-spacing: .2px; }
.scene-fields input, .scene-fields textarea, .scene-fields select { background: #f8fafc; border: 1px solid #e2e8f0; font-size: 13px; line-height: 20px; font-weight: 400; letter-spacing: 0; }
.scene-field-row { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 12px; }
.scene-duration-field { max-width: 180px; }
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
.linked-claim { display: grid; gap: 8px; padding: 12px; border: 1px solid #e2e8f0; border-radius: 8px; background: #f8fafc; }
.linked-claim-head { display: flex; align-items: center; justify-content: space-between; gap: 8px; color: #4f46e5; font-family: "Red Hat Mono", Consolas, monospace; font-size: 12px; }
.linked-claim p { margin: 0; color: #0f172a; font-size: 12px; line-height: 18px; }
.scene-evidence { display: flex; align-items: center; justify-content: space-between; gap: 8px; margin-top: 4px; padding-top: 8px; border-top: 1px solid #e2e8f0; color: #475569; font-size: 12px; line-height: 18px; }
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
  .script-layout { grid-template-columns: 170px minmax(320px, 1fr) 280px; }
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
  .scene-field-row { grid-template-columns: minmax(0, 1fr); }
  .scene-collapsed-head { align-items: flex-start; }
  .scene-collapsed-meta { max-width: 180px; }
}
</style>
