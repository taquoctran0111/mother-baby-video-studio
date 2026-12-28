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
const linkedSceneCount = computed(() => selectedClaim.value
  ? draftScenes.value.filter((scene) => scene.claimIds.includes(selectedClaim.value!.id)).length
  : 0)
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
    inspectedSourceId.value = nextSources[0]?.id ?? ''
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
    <div class="page-heading workspace-heading">
      <div>
        <p class="eyebrow">
          CONTENT WORKFLOW
        </p>
        <h1>Quy trình nội dung</h1>
        <p>Quản lý toàn bộ quy trình sản xuất nội dung cho kênh hiện tại.</p>
      </div>
      <div class="workspace-actions">
        <span class="role-label">Vai trò: {{ role ?? 'Đang tải' }}</span>
        <button
          class="secondary"
          @click="taskCenterOpen = true"
        >
          Tác vụ AI <span
            v-if="activeJob"
            class="live-dot"
            aria-label="Có tác vụ đang chạy"
          />
        </button>
        <button
          v-if="canEdit"
          @click="ideaFormOpen = !ideaFormOpen"
        >
          {{ ideaFormOpen ? 'Đóng form' : 'Tạo dự án' }}
        </button>
      </div>
    </div>
    <p
      v-if="error"
      class="error"
      role="alert"
    >
      {{ error }}
    </p>
    <p
      v-if="notice"
      class="success"
      role="status"
    >
      {{ notice }}
    </p>
    <div
      v-if="selectedProject"
      class="workflow-overview card"
    >
      <div class="workflow-project-heading">
        <div>
          <p class="eyebrow">
            DỰ ÁN ĐANG MỞ
          </p>
          <h2>{{ selectedProject.title }}</h2>
          <p class="muted">
            {{ selectedProject.topic }}
          </p>
        </div>
        <StatusBadge
          kind="project"
          :status="selectedProject.status"
        />
      </div>
      <WorkflowStepper
        :status="selectedProject.status"
        @select="activeTab = $event"
      />
    </div>

    <div class="studio-grid">
      <aside class="studio-sidebar">
        <section
          v-if="ideaFormOpen"
          class="card"
        >
          <div class="section-heading">
            <h2>Tạo ý tưởng</h2>
            <button
              class="icon-button"
              type="button"
              aria-label="Đóng form"
              @click="ideaFormOpen = false"
            >
              ×
            </button>
          </div>
          <form
            class="form"
            @submit.prevent="createIdea"
          >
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
        </section>
        <section class="card project-board">
          <div class="project-board-heading">
            <div>
              <p class="eyebrow">
                WORKSPACE
              </p><h2>Dự án <span>{{ projects.length }}</span></h2>
            </div>
            <button
              v-if="canEdit && !ideaFormOpen"
              class="icon-button"
              type="button"
              aria-label="Tạo dự án"
              title="Tạo dự án"
              @click="ideaFormOpen = true"
            >
              +
            </button>
          </div>
          <label
            class="visually-hidden"
            for="project-search"
          >Tìm dự án</label>
          <input
            id="project-search"
            v-model="projectSearch"
            type="search"
            placeholder="Tìm theo tên hoặc chủ đề"
          >
          <label
            class="visually-hidden"
            for="project-status-filter"
          >Lọc theo trạng thái</label>
          <select
            id="project-status-filter"
            v-model="projectStatusFilter"
          >
            <option value="all">
              Tất cả trạng thái
            </option>
            <option value="idea">
              Ý tưởng
            </option>
            <option value="research">
              Nghiên cứu
            </option>
            <option value="script_draft">
              Bản nháp
            </option>
            <option value="in_review">
              Chờ duyệt
            </option>
            <option value="approved">
              Đã duyệt
            </option>
            <option value="assets">
              Assets
            </option>
            <option value="archived">
              Đã lưu trữ
            </option>
          </select>
          <button
            v-for="project in filteredProjects"
            :key="project.id"
            class="project-choice"
            :class="{ active: selectedId === project.id }"
            @click="selectProject(project.id)"
          >
            <span class="project-choice-top">
              <strong>{{ project.title }}</strong>
              <StatusBadge
                kind="project"
                :status="project.status"
              />
            </span>
            <small>{{ project.topic }}</small>
            <small class="project-updated">Cập nhật {{ new Date(project.updatedAt).toLocaleDateString() }}</small>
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
        </section>
      </aside>

      <div
        v-if="selectedProject"
        class="studio-main"
      >
        <nav
          class="workflow-tabs"
          aria-label="Các phần của quy trình nội dung"
        >
          <button
            :class="{ active: activeTab === 'idea' }"
            @click="activeTab = 'idea'"
          >
            Ý tưởng
          </button>
          <button
            :class="{ active: activeTab === 'sources' }"
            @click="activeTab = 'sources'"
          >
            Nguồn <span>{{ sources.length }}</span>
          </button>
          <button
            :class="{ active: activeTab === 'claims' }"
            @click="activeTab = 'claims'"
          >
            Claims <span>{{ claims.length }}</span>
          </button>
          <button
            :class="{ active: activeTab === 'script' }"
            @click="activeTab = 'script'"
          >
            Kịch bản &amp; duyệt <span>{{ versions.length }}</span>
          </button>
        </nav>
        <section
          v-if="activeTab === 'idea'"
          class="card"
        >
          <div class="section-heading">
            <div>
              <p class="eyebrow">
                PROJECT DETAILS
              </p><h2>Thông tin ý tưởng</h2>
            </div>
            <span class="muted">
              Tạo {{ new Date(selectedProject.createdAt).toLocaleDateString() }}
              · Cập nhật {{ new Date(selectedProject.updatedAt).toLocaleString() }}
            </span>
          </div>
          <form
            class="form-grid"
            @submit.prevent="saveProjectDetails"
          >
            <label>Tiêu đề <input
              v-model="projectForm.title"
              required
              :disabled="!canEdit"
            ></label>
            <label>Chủ đề <input
              v-model="projectForm.topic"
              required
              :disabled="!canEdit"
            ></label>
            <label class="full-width">Ý tưởng <textarea
              v-model="projectForm.idea"
              rows="2"
              :disabled="!canEdit"
            /></label>
            <label>Thời lượng (60–90 giây)
              <input
                v-model.number="projectForm.targetDurationSec"
                type="number"
                min="60"
                max="90"
                required
                :disabled="!canEdit"
              >
            </label>
            <button :disabled="busy || !canEdit">
              Lưu ý tưởng
            </button>
          </form>
        </section>

        <section
          v-if="activeTab === 'sources'"
          class="card"
        >
          <div class="section-heading">
            <div>
              <p class="eyebrow">
                Research Agent
              </p><h2>Nghiên cứu và nguồn</h2>
            </div><span>{{ sources.length }} nguồn</span>
          </div>
          <p class="muted">
            Chỉ crawl URL HTTPS thuộc WHO, UNICEF hoặc Bộ Y tế Việt Nam; không dùng nội dung từ domain khác.
          </p>
          <label>URL nguồn chính thức (mỗi URL một dòng)
            <textarea
              v-model="seedUrls"
              rows="3"
              placeholder="https://www.who.int/..."
              :disabled="!canEdit"
            />
          </label>
          <button
            class="top-gap"
            :disabled="busy || !canEdit || !seedUrls.trim()"
            @click="startResearch"
          >
            Bắt đầu nghiên cứu
          </button>
          <section
            class="task-monitor"
            aria-labelledby="task-monitor-title"
          >
            <div class="section-heading">
              <div>
                <p class="eyebrow">
                  AI TASK MONITOR
                </p><h3 id="task-monitor-title">
                  Tác vụ của dự án
                </h3>
              </div>
              <button
                class="secondary small"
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
              v-if="activeJob"
              class="active-job-line"
            >
              <span class="live-dot" /> Đang xử lý {{ activeJob.type === 'research' ? 'nghiên cứu' : 'tạo kịch bản' }} · {{ activeJobDuration }}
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
                  <strong>{{ job.type === 'research' ? 'Nghiên cứu' : 'Tạo kịch bản' }}</strong>
                  <small>{{ new Date(job.createdAt).toLocaleString() }} · {{ job.id.slice(0, 8) }}</small>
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
            <small class="muted">Chỉ hiển thị trạng thái do máy chủ cung cấp; không có phần trăm tiến độ hoặc thao tác thử lại.</small>
          </section>
          <label class="library-search">
            Tìm trong thư viện nguồn
            <input
              v-model="sourceSearch"
              type="search"
              placeholder="Tiêu đề, nhà xuất bản hoặc URL"
            >
          </label>
          <div
            v-if="filteredSources.length"
            class="source-list"
          >
            <div
              class="source-table-head"
              aria-hidden="true"
            >
              <span>Tiêu đề</span>
              <span>Nhà xuất bản</span>
              <span>Loại nguồn</span>
              <span>Độ tin cậy</span>
            </div>
            <details
              v-for="source in filteredSources"
              :key="source.id"
              class="source-item"
            >
              <summary>
                <strong>{{ source.title }}</strong>
                <span>{{ source.publisher }}</span>
                <span>{{ source.sourceType }}</span>
                <StatusBadge
                  kind="source"
                  :status="source.credibility"
                />
              </summary>
              <p>
                {{ source.publisher }} · <a
                  :href="source.url"
                  target="_blank"
                  rel="noopener noreferrer"
                >{{ source.url }}</a>
              </p>
              <blockquote>{{ source.excerpt }}</blockquote>
              <button
                class="secondary small"
                @click="inspectedSourceId = source.id"
              >
                Xem chi tiết nguồn
              </button>
              <button
                v-if="canEdit"
                class="secondary small"
                @click="useSourceForClaim(source)"
              >
                Dùng nguồn tạo claim
              </button>
            </details>
          </div>
          <p
            v-else
            class="empty"
          >
            {{ sources.length ? 'Không tìm thấy nguồn phù hợp.' : 'Chưa có nguồn nghiên cứu.' }}
          </p>
          <aside
            v-if="inspectedSource"
            class="source-detail-drawer"
            aria-label="Chi tiết nguồn"
          >
            <div class="section-heading">
              <div>
                <p class="eyebrow">
                  SOURCE DETAIL
                </p><h3>{{ inspectedSource.title }}</h3>
              </div>
              <button
                class="icon-button"
                type="button"
                aria-label="Đóng chi tiết nguồn"
                @click="inspectedSourceId = ''"
              >
                ×
              </button>
            </div>
            <p>{{ inspectedSource.publisher }} · {{ inspectedSource.sourceType }} · Truy cập {{ new Date(inspectedSource.accessedAt).toLocaleDateString() }}</p>
            <StatusBadge
              kind="source"
              :status="inspectedSource.credibility"
            />
            <p>
              <a
                :href="inspectedSource.url"
                target="_blank"
                rel="noopener noreferrer"
              >{{ inspectedSource.url }}</a>
            </p>
            <blockquote>{{ inspectedSource.excerpt }}</blockquote>
            <h4>Claims sử dụng nguồn này</h4>
            <ul
              v-if="claimsForInspectedSource.length"
              class="evidence-list"
            >
              <li
                v-for="claim in claimsForInspectedSource"
                :key="claim.id"
              >
                {{ claim.text }} <StatusBadge
                  kind="claim"
                  :status="claim.status"
                />
              </li>
            </ul>
            <p
              v-else
              class="muted"
            >
              Chưa có claim nào gắn với nguồn này.
            </p>
          </aside>
        </section>

        <section
          v-if="activeTab === 'claims'"
          class="card"
        >
          <div class="section-heading">
            <div>
              <p class="eyebrow">
                Fact extraction &amp; review
              </p><h2>Claims có dẫn chứng</h2>
            </div>
          </div>
          <div class="claim-stats">
            <div><strong>{{ claimsByStatus.total }}</strong><span>Tổng claim</span></div>
            <div><strong>{{ claimsByStatus.verified }}</strong><span>Đã xác nhận</span></div>
            <div><strong>{{ claimsByStatus.pending }}</strong><span>Chờ xác nhận</span></div>
            <div><strong>{{ claimsByStatus.unsupported }}</strong><span>Không hỗ trợ</span></div>
          </div>
          <p class="muted">
            Claim mới luôn cần reviewer xác nhận. Trích dẫn phải khớp nguyên văn với nội dung nguồn đã crawl.
          </p>
          <div class="claim-layout">
            <div class="claim-list-column">
              <div class="claim-filters">
                <label>
                  Tìm claim
                  <input
                    v-model="claimSearch"
                    type="search"
                    placeholder="Tìm theo nội dung claim"
                  >
                </label>
                <label>
                  Trạng thái
                  <select v-model="claimStatusFilter">
                    <option value="all">Tất cả</option>
                    <option value="needs_review">Chờ xác nhận</option>
                    <option value="supported">Đã xác nhận</option>
                    <option value="unsupported">Không hỗ trợ</option>
                  </select>
                </label>
              </div>
              <form
                v-if="sources.length && canEdit"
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
              <article
                v-for="claim in filteredClaims"
                :key="claim.id"
                class="claim-choice"
                :class="{ active: selectedClaimId === claim.id }"
              >
                <button
                  class="claim-select"
                  @click="selectedClaimId = claim.id"
                >
                  <span class="claim-choice-status">
                    <StatusBadge
                      kind="claim"
                      :status="claim.status"
                    />
                    <StatusBadge
                      kind="risk"
                      :status="claim.riskLevel"
                    />
                  </span>
                  <strong>{{ claim.text }}</strong>
                  <small>{{ claim.sources.length }} nguồn dẫn chứng</small>
                </button>
                <span
                  v-if="canReview && claim.status === 'needs_review'"
                  class="claim-actions"
                >
                  <button
                    class="small"
                    :disabled="busy"
                    @click="setClaimReview(claim.id, 'supported')"
                  >Xác nhận</button>
                  <button
                    class="small danger"
                    :disabled="busy"
                    @click="setClaimReview(claim.id, 'unsupported')"
                  >Không hỗ trợ</button>
                </span>
              </article>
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
            </div>
            <aside
              v-if="selectedClaim"
              class="claim-detail"
            >
              <p class="eyebrow">
                CLAIM DETAIL
              </p>
              <h3>{{ selectedClaim.text }}</h3>
              <p class="claim-id">
                ID: {{ selectedClaim.id }}
              </p>
              <div class="claim-choice-status">
                <StatusBadge
                  kind="claim"
                  :status="selectedClaim.status"
                />
                <StatusBadge
                  kind="risk"
                  :status="selectedClaim.riskLevel"
                />
              </div>
              <h4>Chứng cứ nguồn</h4>
              <article
                v-for="evidence in selectedClaim.sources"
                :key="evidence.id"
                class="evidence-card"
              >
                <strong>{{ evidence.title }}</strong>
                <blockquote>“{{ evidence.quote }}”</blockquote>
                <p
                  v-if="sources.find((source) => source.id === evidence.id)"
                  class="muted"
                >
                  {{ sources.find((source) => source.id === evidence.id)?.publisher }} ·
                  {{ sources.find((source) => source.id === evidence.id)?.credibility }}
                </p>
                <a
                  :href="evidence.url"
                  target="_blank"
                  rel="noopener noreferrer"
                >{{ evidence.url }}</a>
                <button
                  class="secondary small"
                  @click="activeTab = 'sources'; inspectedSourceId = evidence.id"
                >
                  Mở nguồn
                </button>
              </article>
              <h4>Scene đang sử dụng claim này</h4>
              <p
                v-if="linkedSceneCount"
                class="muted"
              >
                {{ linkedSceneCount }} scene trong version đang chọn.
              </p>
              <p
                v-else
                class="muted"
              >
                Chưa được liên kết với scene của version đang chọn.
              </p>
            </aside>
            <p
              v-else-if="claims.length"
              class="empty"
            >
              Chọn claim để xem nội dung và chứng cứ.
            </p>
          </div>
          <button
            class="top-gap"
            :disabled="busy || !canEdit || !approvedClaims.length"
            @click="createScript"
          >
            Tạo kịch bản từ claims đã xác nhận
          </button>
        </section>

        <section
          v-if="activeTab === 'script'"
          class="card"
        >
          <div class="section-heading">
            <div>
              <p class="eyebrow">
                Script Agent · AI-assisted, cần duyệt
              </p><h2>Script editor &amp; scenes</h2>
            </div><StatusBadge
              v-if="selectedVersion"
              kind="version"
              :status="selectedVersion.status"
            />
          </div>
          <div class="script-layout">
            <aside class="version-history">
              <div class="section-heading">
                <h3>Phiên bản</h3><span>{{ versions.length }}</span>
              </div>
              <button
                v-for="version in versions"
                :key="version.id"
                class="version-choice"
                :class="{ active: selectedVersionId === version.id }"
                @click="selectedVersionId = version.id"
              >
                <span class="version-choice-heading">v{{ version.versionNo }} <StatusBadge
                  kind="version"
                  :status="version.status"
                /></span>
                <small>{{ version.origin === 'ai' ? 'AI tạo' : 'Chỉnh sửa thủ công' }}</small>
                <small>{{ new Date(version.createdAt).toLocaleString() }}</small>
              </button>
              <p
                v-if="selectedVersion?.notes"
                class="muted"
              >
                {{ selectedVersion.notes }}
              </p>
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
                <div class="script-title-row">
                  <label>Tiêu đề kịch bản
                    <input
                      v-model="draftTitle"
                      :disabled="!canEdit || selectedVersion.status === 'approved' || selectedVersion.status === 'in_review'"
                    >
                  </label>
                  <div class="script-summary">
                    <strong>{{ draftScenes.length }}</strong><span>scene</span>
                    <strong>{{ (totalDuration / 1000).toFixed(1) }}</strong><span>giây</span>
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
                    <div class="scene-title">
                      <h3>Scene {{ index + 1 }}</h3><button
                        class="danger small"
                        :disabled="!canEdit || selectedVersion.status === 'approved' || selectedVersion.status === 'in_review' || draftScenes.length <= 6"
                        @click="removeScene(index)"
                      >
                        Xóa
                      </button>
                    </div>
                    <label>Narration <textarea
                      v-model="scene.narrationText"
                      rows="3"
                      required
                      :disabled="!canEdit || selectedVersion.status === 'approved' || selectedVersion.status === 'in_review'"
                    /></label>
                    <label>Caption / chữ trên màn hình <textarea
                      v-model="scene.onScreenText"
                      rows="2"
                      :disabled="!canEdit || selectedVersion.status === 'approved' || selectedVersion.status === 'in_review'"
                    /></label>
                    <label>Đề xuất hình ảnh <textarea
                      v-model="scene.visualBrief"
                      rows="2"
                      :disabled="!canEdit || selectedVersion.status === 'approved' || selectedVersion.status === 'in_review'"
                    /></label>
                    <label>Thời lượng (ms) <input
                      v-model.number="scene.estDurationMs"
                      type="number"
                      min="1"
                      max="90000"
                      :disabled="!canEdit || selectedVersion.status === 'approved' || selectedVersion.status === 'in_review'"
                    ></label>
                    <label>Claims liên kết
                      <select
                        v-model="scene.claimIds"
                        multiple
                        size="3"
                        :disabled="!canEdit || selectedVersion.status === 'approved' || selectedVersion.status === 'in_review'"
                      >
                        <option
                          v-for="claim in approvedClaims"
                          :key="claim.id"
                          :value="claim.id"
                        >{{ claim.text.slice(0, 100) }}</option>
                      </select>
                    </label>
                  </article>
                </div>
                <div class="editor-footer">
                  <span>{{ draftScenes.length }} scenes · {{ (totalDuration / 1000).toFixed(1) }} giây</span>
                  <button
                    class="secondary"
                    :disabled="!canEdit || selectedVersion.status === 'approved' || selectedVersion.status === 'in_review' || draftScenes.length >= 10 || !approvedClaims.length"
                    @click="addNewScene"
                  >
                    Thêm scene
                  </button>
                  <button
                    :disabled="busy || !canEdit || selectedVersion.status === 'approved' || selectedVersion.status === 'in_review'"
                    @click="saveScript"
                  >
                    Lưu version mới
                  </button>
                </div>
                <div class="review-actions">
                  <button
                    v-if="selectedVersion.status === 'draft' || selectedVersion.status === 'rejected'"
                    class="secondary"
                    :disabled="busy || !canEdit || scriptDirty"
                    @click="reviewVersion('submit')"
                  >
                    Gửi duyệt
                  </button>
                  <template v-if="selectedVersion.status === 'in_review'">
                    <button
                      :disabled="busy || !canReview || !approvalReady"
                      @click="reviewVersion('approve')"
                    >
                      Duyệt kịch bản
                    </button>
                    <button
                      class="danger"
                      :disabled="busy || !canReview"
                      @click="showRejectDialog = true"
                    >
                      Từ chối
                    </button>
                  </template>
                  <button
                    v-if="selectedProject.status === 'approved'"
                    class="secondary"
                    :disabled="busy || !canReview"
                    @click="showAssetsDialog = true"
                  >
                    Chuyển sang assets
                  </button>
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
              <section class="context-card">
                <p class="eyebrow">
                  SCENE PROPERTIES
                </p>
                <template v-if="selectedScene">
                  <h3>Scene {{ selectedScene.orderNo }}</h3>
                  <p><strong>Thời lượng</strong><br>{{ (selectedScene.estDurationMs / 1000).toFixed(1) }} giây</p>
                  <p><strong>Đề xuất hình ảnh</strong><br>{{ selectedScene.visualBrief || 'Chưa có đề xuất hình ảnh.' }}</p>
                  <h4>Claim liên kết</h4>
                  <article
                    v-for="entry in selectedSceneClaims"
                    :key="entry.claim.id"
                    class="linked-claim"
                  >
                    <p>{{ entry.claim.text }}</p>
                    <StatusBadge
                      kind="claim"
                      :status="entry.claim.status"
                    />
                    <StatusBadge
                      kind="risk"
                      :status="entry.claim.riskLevel"
                    />
                    <div
                      v-for="evidence in entry.evidence"
                      :key="evidence.id"
                      class="scene-evidence"
                    >
                      <blockquote>“{{ evidence.quote }}”</blockquote>
                      <a
                        v-if="evidence.source"
                        :href="evidence.source.url"
                        target="_blank"
                        rel="noopener noreferrer"
                      >{{ evidence.source.title }}</a>
                      <span v-else>{{ evidence.title }}</span>
                      <StatusBadge
                        v-if="evidence.source"
                        kind="source"
                        :status="evidence.source.credibility"
                      />
                    </div>
                    <button
                      class="secondary small"
                      @click="selectedClaimId = entry.claim.id; activeTab = 'claims'"
                    >
                      Mở claim
                    </button>
                  </article>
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
                <p class="eyebrow">
                  APPROVAL CHECKLIST
                </p>
                <h3>Sẵn sàng duyệt</h3>
                <ul>
                  <li
                    v-for="check in approvalChecks"
                    :key="check.label"
                    :class="{ passed: check.passed }"
                  >
                    <span>{{ check.passed ? '✓' : '!' }}</span>
                    <div><strong>{{ check.label }}</strong><small>{{ check.detail }}</small></div>
                  </li>
                </ul>
                <p
                  v-if="!canReview"
                  class="permission-note"
                >
                  Chỉ Reviewer hoặc Owner mới có thể duyệt.
                </p>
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
.page.content-studio { width: 100%; max-width: none; min-height: 100%; padding: 28px clamp(16px, 2.4vw, 36px); background: #f8fafc; }
.workspace-heading { align-items: flex-start; margin-bottom: 18px; }
.workspace-heading p:last-child { color: #667085; }
.workspace-actions { display: flex; align-items: center; justify-content: flex-end; gap: 10px; flex-wrap: wrap; }
.role-label { color: #667085; font-size: .82rem; }
.workflow-overview { display: grid; gap: 12px; margin-bottom: 16px; padding: 18px 20px; }
.workflow-project-heading { display: flex; justify-content: space-between; align-items: flex-start; gap: 12px; }
.workflow-project-heading h2 { margin: 5px 0; font-size: 1.12rem; }
.workflow-project-heading p { margin: 4px 0; }
.studio-grid { display: grid; grid-template-columns: minmax(230px, 270px) minmax(0, 1fr); gap: 18px; align-items: start; }
.studio-sidebar, .studio-main { display: grid; gap: 14px; min-width: 0; }
.studio-sidebar { position: sticky; top: 12px; max-height: calc(100vh - 24px); overflow: auto; }
.studio-sidebar .card, .studio-main > .card { padding: 20px; }
.project-board { display: grid; align-content: start; gap: 10px; }
.project-board-heading, .project-choice-top, .version-choice-heading { display: flex; align-items: center; justify-content: space-between; gap: 8px; }
.project-board-heading h2 { margin: 4px 0 0; }
.project-board-heading h2 span { color: #8290a5; font-size: .8rem; }
.project-choice { display: grid; justify-items: stretch; gap: 7px; width: 100%; padding: 12px; color: #26344e; background: #fff; border: 1px solid #e5e9f0; border-radius: 9px; text-align: left; }
.project-choice:hover { border-color: #aab8ef; }
.project-choice.active { border-color: #596bd8; background: #f2f4ff; box-shadow: 0 0 0 2px rgb(89 107 216 / 8%); }
.project-choice strong { overflow-wrap: anywhere; font-size: .9rem; }
.project-choice small, .muted, .project-updated { color: #667085; }
.project-choice small { display: -webkit-box; overflow: hidden; -webkit-box-orient: vertical; -webkit-line-clamp: 2; }
.project-choice .project-updated { font-size: .72rem; }
.project-choice :deep(.status-badge) { font-size: .66rem; }
.workflow-tabs { display: flex; gap: 4px; overflow-x: auto; padding: 5px; border: 1px solid #e4e8f0; border-radius: 10px; background: #fff; }
.workflow-tabs button { flex: 0 0 auto; gap: 7px; padding: 9px 12px; color: #667085; background: transparent; border-radius: 7px; font-size: .83rem; }
.workflow-tabs button.active { color: #3549ad; background: #eef1ff; }
.workflow-tabs button span { display: inline-grid; place-items: center; min-width: 20px; min-height: 20px; border-radius: 99px; color: #5d687a; background: #edf0f5; font-size: .7rem; }
.section-heading, .scene-title, .editor-footer, .review-actions { display: flex; align-items: center; justify-content: space-between; gap: 10px; }
.section-heading { margin-bottom: 14px; }
.section-heading h2 { margin: 4px 0; }
.section-heading h3 { margin: 0; }
.full-width { grid-column: 1 / -1; }
.top-gap { margin-top: 14px; }
.source-list, .scene-list { display: grid; gap: 10px; margin-top: 14px; }
.source-list { gap: 0; overflow: hidden; border: 1px solid #e5e9f0; border-radius: 10px; background: #fff; }
.source-table-head, .source-item summary { display: grid; grid-template-columns: minmax(0, 1.7fr) minmax(0, 1fr) minmax(80px, .6fr) minmax(100px, auto); align-items: center; gap: 12px; padding: 11px 13px; }
.source-table-head { color: #788397; background: #f6f8fc; font-size: .7rem; font-weight: 750; text-transform: uppercase; letter-spacing: .04em; }
.source-item, .scene-editor, .evidence-card, .context-card { min-width: 0; border: 1px solid #e5e9f0; border-radius: 10px; padding: 14px; background: white; }
.source-item { border-width: 1px 0 0; border-radius: 0; padding: 0; }
.source-item summary { cursor: pointer; font-weight: 500; list-style: none; }
.source-item summary::-webkit-details-marker { display: none; }
.source-item summary strong, .source-item summary span { min-width: 0; overflow-wrap: anywhere; }
.source-item summary strong { font-weight: 650; }
.source-item > p, .source-item > blockquote, .source-item > button { margin-left: 13px; margin-right: 13px; }
.source-item a, .source-detail-drawer a, .evidence-card a { color: #3451bc; overflow-wrap: anywhere; }
.source-item :deep(.status-badge) { margin: 5px 0; }
blockquote { margin: 10px 0; padding-left: 12px; border-left: 3px solid #aab8ef; color: #52617b; max-height: 180px; overflow: auto; overflow-wrap: anywhere; }
.task-monitor, .source-detail-drawer { margin-top: 18px; padding: 16px; border: 1px solid #e5e9f0; border-radius: 10px; background: #fafbfe; }
.task-monitor .section-heading { margin-bottom: 8px; }
.task-monitor .section-heading h3 { margin-top: 5px; }
.library-search { margin-top: 18px; }
.active-job-line { display: flex; align-items: center; gap: 8px; color: #3448ab; font-weight: 650; }
.live-dot { display: inline-block; width: 8px; height: 8px; border-radius: 50%; background: #4c63d2; box-shadow: 0 0 0 4px #e6eaff; }
.job-list, .approval-checklist ul, .evidence-list { display: grid; gap: 8px; margin: 10px 0; padding: 0; list-style: none; }
.job-list li { display: flex; justify-content: space-between; align-items: flex-start; gap: 10px; padding: 10px 0; border-bottom: 1px solid #e9edf4; }
.job-list li:last-child { border-bottom: 0; }
.job-list li div { display: grid; gap: 4px; min-width: 0; }
.job-list small, .job-error { color: #667085; overflow-wrap: anywhere; }
.job-list .job-error { color: #a32626; }
.source-detail-drawer { border-color: #dce3f4; background: #fff; }
.source-detail-drawer h3 { overflow-wrap: anywhere; }
.source-detail-drawer .evidence-list li { padding: 9px; border-radius: 7px; background: #f6f8fc; }
.claim-stats { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 10px; margin: 14px 0; }
.claim-stats div { display: grid; gap: 4px; padding: 12px; border: 1px solid #e8ebf2; border-radius: 9px; background: #fafbfe; }
.claim-stats strong { color: #2c3e93; font-size: 1.35rem; }
.claim-stats span { color: #667085; font-size: .76rem; }
.claim-layout { display: grid; grid-template-columns: minmax(0, 1fr) minmax(270px, .85fr); gap: 16px; margin-top: 16px; align-items: start; }
.claim-list-column { display: grid; gap: 9px; min-width: 0; }
.claim-filters { display: grid; grid-template-columns: minmax(0, 1fr) minmax(140px, .5fr); gap: 9px; }
.claim-create-form { margin-bottom: 5px; padding: 14px; border: 1px solid #e6eaf2; border-radius: 9px; background: #fafbfe; }
.claim-choice { display: grid; gap: 9px; padding: 12px; border: 1px solid #e5e9f0; border-radius: 9px; background: #fff; }
.claim-choice.active { border-color: #6273d4; box-shadow: 0 0 0 2px rgb(89 107 216 / 8%); }
.claim-select { display: grid; justify-items: start; gap: 8px; padding: 0; color: #25304a; background: transparent; text-align: left; }
.claim-select strong { line-height: 1.45; overflow-wrap: anywhere; }
.claim-select small { color: #667085; }
.claim-choice-status, .claim-actions { display: flex; align-items: center; gap: 7px; flex-wrap: wrap; }
.claim-detail { position: sticky; top: 12px; min-width: 0; padding: 16px; border: 1px solid #e5e9f0; border-radius: 10px; background: #fafbfe; }
.claim-detail h3, .claim-id { overflow-wrap: anywhere; }
.claim-detail h3 { margin: 7px 0; font-size: 1rem; line-height: 1.5; }
.claim-detail h4 { margin: 20px 0 8px; }
.claim-id { color: #7a8597; font-size: .7rem; }
.evidence-card { display: grid; gap: 6px; margin-top: 8px; padding: 12px; overflow-wrap: anywhere; }
.evidence-card blockquote { margin: 4px 0; }
.scene-editor { display: grid; gap: 12px; }
.scene-editor.selected { border-color: #6879d8; box-shadow: 0 0 0 2px rgb(89 107 216 / 8%); }
.scene-evidence { display: grid; gap: 4px; padding: 8px; border-radius: 7px; background: #f6f8fc; font-size: .76rem; overflow-wrap: anywhere; }
.scene-evidence blockquote { margin: 0; }
.scene-title h3 { margin: 0; }
.script-layout { display: grid; grid-template-columns: minmax(150px, 190px) minmax(300px, 1fr) minmax(240px, 290px); gap: 14px; align-items: start; margin-top: 12px; }
.version-history, .script-context { display: grid; gap: 9px; min-width: 0; }
.version-history { position: sticky; top: 12px; }
.version-history .section-heading { margin: 0; }
.version-choice { display: grid; gap: 6px; width: 100%; padding: 10px; color: #25304a; background: #fff; border: 1px solid #e5e9f0; border-radius: 9px; text-align: left; }
.version-choice.active { border-color: #6475d6; background: #f3f5ff; }
.version-choice small { color: #667085; }
.script-editor-column { min-width: 0; }
.script-title-row { display: grid; grid-template-columns: minmax(0, 1fr) auto; gap: 12px; align-items: end; }
.script-summary { display: grid; grid-template-columns: auto auto; gap: 2px 7px; align-items: center; padding: 10px; border-radius: 8px; background: #f5f6fa; }
.script-summary strong { color: #3448ab; text-align: right; }
.script-summary span { color: #667085; font-size: .75rem; }
.context-card h3 { margin: 6px 0 12px; }
.context-card h4 { margin: 14px 0 8px; }
.linked-claim { display: grid; gap: 7px; padding: 10px 0; border-top: 1px solid #edf0f5; }
.linked-claim p { margin: 0; font-size: .82rem; overflow-wrap: anywhere; }
.approval-checklist ul { margin: 12px 0 0; }
.approval-checklist li { display: flex; gap: 9px; align-items: flex-start; padding: 8px; border-radius: 8px; background: #fff5e4; color: #87570a; }
.approval-checklist li.passed { color: #13734d; background: #eaf7ef; }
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
.studio-main button:focus-visible, .studio-sidebar button:focus-visible { outline: 3px solid #9db5ff; outline-offset: 2px; }
@media (max-width: 1250px) {
  .script-layout { grid-template-columns: minmax(145px, 180px) minmax(0, 1fr); }
  .script-context { grid-column: 1 / -1; grid-template-columns: repeat(2, minmax(0, 1fr)); }
}
@media (max-width: 950px) {
  .studio-grid { grid-template-columns: 220px minmax(0, 1fr); }
  .claim-layout { grid-template-columns: 1fr; }
  .claim-detail, .version-history { position: static; }
}
@media (max-width: 760px) {
  .page.content-studio { padding: 20px 14px; overflow-x: clip; }
  .workspace-heading { flex-direction: column; }
  .workspace-actions { width: 100%; justify-content: flex-start; }
  .workflow-project-heading { flex-direction: column; }
  .studio-grid { grid-template-columns: minmax(0, 1fr); }
  .studio-sidebar { position: static; max-height: none; overflow: visible; }
  .project-board { max-height: 340px; overflow: auto; }
  .project-choice-top { align-items: flex-start; }
  .script-layout { grid-template-columns: minmax(0, 1fr); }
  .version-history { grid-template-columns: repeat(auto-fit, minmax(135px, 1fr)); }
  .version-history .section-heading { grid-column: 1 / -1; }
  .script-context { grid-column: auto; grid-template-columns: minmax(0, 1fr); }
  .script-title-row { grid-template-columns: 1fr; }
  .claim-stats { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  .claim-filters { grid-template-columns: 1fr; }
  .editor-footer, .review-actions { align-items: stretch; }
  .review-actions button { flex: 1 1 auto; }
  .job-list li { align-items: flex-start; }
  .source-table-head { display: none; }
  .source-item summary { grid-template-columns: minmax(0, 1fr) auto; gap: 6px 10px; }
  .source-item summary strong { grid-column: 1 / -1; }
  .source-item summary span:nth-child(2)::before { content: "Nhà xuất bản: "; color: #667085; font-weight: 500; }
  .source-item summary span:nth-child(3)::before { content: "Loại: "; color: #667085; font-weight: 500; }
}
@media (max-width: 420px) {
  .studio-sidebar .card, .studio-main > .card { padding: 15px; }
  .workspace-actions button { flex: 1 1 auto; }
  .claim-choice-status { align-items: flex-start; }
  .modal-actions button { flex: 1 1 100%; }
}
</style>
