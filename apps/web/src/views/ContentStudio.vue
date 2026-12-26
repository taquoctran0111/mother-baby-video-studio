<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import {
  createClaim, createProject, decideVersion, generateScript, getJob, listClaims, listProjects,
  listSources, listVersions, moveToAssets, researchProject, reviewClaim, saveVersion, updateProject,
  type AiJob, type Claim, type Project, type Scene, type ScriptVersion, type Source,
} from '../api/content'
import { errorMessage } from '../api/errors'

const channelId = String(useRoute().params.channelId)
const projects = ref<Project[]>([])
const selectedId = ref('')
const sources = ref<Source[]>([])
const claims = ref<Claim[]>([])
const versions = ref<ScriptVersion[]>([])
const selectedVersionId = ref('')
const loading = ref(true)
const busy = ref(false)
const error = ref('')
const notice = ref('')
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

const selectedProject = computed(() => projects.value.find((item) => item.id === selectedId.value) ?? null)
const selectedVersion = computed(() => versions.value.find((item) => item.id === selectedVersionId.value) ?? null)
const totalDuration = computed(() => draftScenes.value.reduce((sum, scene) => sum + scene.estDurationMs, 0))
const approvedClaims = computed(() => claims.value.filter((claim) => claim.status === 'supported'))

onMounted(async () => {
  await loadProjects()
})
onUnmounted(() => {
  if (pollTimer !== undefined) window.clearTimeout(pollTimer)
})

watch(selectedId, async (projectId) => {
  if (!projectId) return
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
    if (!selectedVersionId.value || !nextVersions.some((item) => item.id === selectedVersionId.value)) {
      selectedVersionId.value = nextVersions[0]?.id ?? ''
    }
  } catch (reason) {
    error.value = errorMessage(reason)
  }
}

async function createIdea(): Promise<void> {
  busy.value = true
  error.value = ''
  try {
    const project = await createProject(channelId, newProject.value)
    projects.value.unshift(project)
    selectedId.value = project.id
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

function trackJob(jobId: string): void {
  if (pollTimer !== undefined) window.clearTimeout(pollTimer)
  pollAttempts = 0
  const poll = async (): Promise<void> => {
    if (!selectedId.value) return
    try {
      const job: AiJob = await getJob(channelId, selectedId.value, jobId)
      if (job.status === 'succeeded') {
        notice.value = job.type === 'research' ? 'Nghiên cứu đã hoàn tất.' : 'Bản nháp kịch bản đã được tạo.'
        await loadProjects()
        await loadWorkspace()
        return
      }
      if (job.status === 'failed' || job.status === 'cancelled') {
        error.value = job.errorMessage || 'Tác vụ AI không hoàn tất.'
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
    const { jobId } = await researchProject(channelId, selectedProject.value.id, urls)
    notice.value = 'Đã đưa nghiên cứu vào hàng đợi.'
    trackJob(jobId)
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
    const { jobId } = await generateScript(channelId, selectedProject.value.id)
    notice.value = 'Đã đưa tạo kịch bản vào hàng đợi. Chỉ claim được chuyên gia xác nhận mới được sử dụng.'
    trackJob(jobId)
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

async function reviewVersion(action: 'submit' | 'approve' | 'reject'): Promise<void> {
  if (!selectedProject.value || !selectedVersion.value) return
  busy.value = true
  error.value = ''
  try {
    const updated = await decideVersion(
      channelId, selectedProject.value.id, selectedVersion.value.id, action,
    )
    versions.value = versions.value.map((version) => version.id === updated.id ? updated : version)
    projects.value = await listProjects(channelId)
    notice.value = action === 'approve'
      ? 'Kịch bản đã được duyệt.'
      : action === 'reject' ? 'Kịch bản bị từ chối; có thể chỉnh sửa và lưu version mới.' : 'Đã gửi kịch bản để duyệt.'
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
</script>

<template>
  <section class="page content-studio">
    <div class="page-heading">
      <div>
        <p class="eyebrow">
          Content &amp; Research Studio
        </p>
        <h1>Quy trình nội dung</h1>
        <p>Quản lý ý tưởng, nguồn, claim có dẫn chứng và phiên bản kịch bản cần duyệt.</p>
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
    <p v-if="loading">
      Đang tải dự án…
    </p>

    <div class="studio-grid">
      <aside class="studio-sidebar">
        <section class="card">
          <h2>Tạo ý tưởng</h2>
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
            <button :disabled="busy">
              Tạo dự án
            </button>
          </form>
        </section>
        <section class="card project-board">
          <h2>Idea board <span>{{ projects.length }}</span></h2>
          <button
            v-for="project in projects"
            :key="project.id"
            class="project-choice"
            :class="{ active: selectedId === project.id }"
            @click="selectedId = project.id"
          >
            <strong>{{ project.title }}</strong>
            <small>{{ project.topic }}</small>
            <span class="badge">{{ project.status }}</span>
          </button>
          <p
            v-if="!projects.length && !loading"
            class="empty"
          >
            Chưa có dự án. Tạo ý tưởng đầu tiên.
          </p>
        </section>
      </aside>

      <div
        v-if="selectedProject"
        class="studio-main"
      >
        <section class="card">
          <div class="section-heading">
            <div>
              <p class="eyebrow">
                Project
              </p><h2>{{ selectedProject.title }}</h2>
            </div><span class="badge">{{ selectedProject.status }}</span>
          </div>
          <form
            class="form-grid"
            @submit.prevent="saveProjectDetails"
          >
            <label>Tiêu đề <input
              v-model="projectForm.title"
              required
            ></label>
            <label>Chủ đề <input
              v-model="projectForm.topic"
              required
            ></label>
            <label class="full-width">Ý tưởng <textarea
              v-model="projectForm.idea"
              rows="2"
            /></label>
            <label>Thời lượng (60–90 giây)
              <input
                v-model.number="projectForm.targetDurationSec"
                type="number"
                min="60"
                max="90"
                required
              >
            </label>
            <button :disabled="busy">
              Lưu ý tưởng
            </button>
          </form>
        </section>

        <section class="card">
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
            />
          </label>
          <button
            class="top-gap"
            :disabled="busy || !seedUrls.trim()"
            @click="startResearch"
          >
            Bắt đầu nghiên cứu
          </button>
          <div
            v-if="sources.length"
            class="source-list"
          >
            <details
              v-for="source in sources"
              :key="source.id"
              class="source-item"
            >
              <summary>{{ source.title }} <span class="badge">{{ source.sourceType }} · {{ source.credibility }}</span></summary>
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
                @click="selectedSourceId = source.id; claimQuote = source.excerpt.slice(0, 500); claimText = ''"
              >
                Dùng nguồn tạo claim
              </button>
            </details>
          </div>
          <p
            v-else
            class="empty"
          >
            Chưa có nguồn nghiên cứu.
          </p>
        </section>

        <section class="card">
          <div class="section-heading">
            <div>
              <p class="eyebrow">
                Fact extraction &amp; review
              </p><h2>Claims có dẫn chứng</h2>
            </div><span>{{ approvedClaims.length }} đã xác nhận</span>
          </div>
          <p class="muted">
            Claim mới luôn cần reviewer xác nhận. Trích dẫn phải khớp nguyên văn với nội dung nguồn đã crawl.
          </p>
          <form
            v-if="sources.length"
            class="form"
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
            v-for="claim in claims"
            :key="claim.id"
            class="claim-item"
          >
            <div>
              <span class="badge">{{ claim.status }} · {{ claim.riskLevel }}</span><p>{{ claim.text }}</p>
              <small
                v-for="source in claim.sources"
                :key="source.id"
              >{{ source.title }} — “{{ source.quote }}”</small>
            </div>
            <div
              v-if="claim.status === 'needs_review'"
              class="actions"
            >
              <button
                class="small"
                :disabled="busy"
                @click="setClaimReview(claim.id, 'supported')"
              >
                Xác nhận
              </button>
              <button
                class="small danger"
                :disabled="busy"
                @click="setClaimReview(claim.id, 'unsupported')"
              >
                Không hỗ trợ
              </button>
            </div>
          </article>
          <p
            v-if="!claims.length"
            class="empty"
          >
            Chưa có claim. Mỗi claim cần gắn với trích dẫn nguồn cụ thể.
          </p>
          <button
            class="top-gap"
            :disabled="busy || !approvedClaims.length"
            @click="createScript"
          >
            Tạo kịch bản từ claims đã xác nhận
          </button>
        </section>

        <section class="card">
          <div class="section-heading">
            <div>
              <p class="eyebrow">
                Script Agent · AI-assisted, cần duyệt
              </p><h2>Script editor &amp; scenes</h2>
            </div><span
              v-if="selectedVersion"
              class="badge"
            >v{{ selectedVersion.versionNo }} · {{ selectedVersion.status }}</span>
          </div>
          <div
            v-if="versions.length"
            class="version-picker"
          >
            <label>Lịch sử phiên bản
              <select v-model="selectedVersionId">
                <option
                  v-for="version in versions"
                  :key="version.id"
                  :value="version.id"
                >v{{ version.versionNo }} — {{ version.origin }} — {{ version.status }}</option>
              </select>
            </label>
            <p
              v-if="selectedVersion"
              class="muted"
            >
              {{ selectedVersion.notes }}
            </p>
          </div>
          <template v-if="selectedVersion">
            <label>Tiêu đề kịch bản <input v-model="draftTitle"></label>
            <div class="scene-list">
              <article
                v-for="(scene, index) in draftScenes"
                :key="scene.id"
                class="scene-editor"
              >
                <div class="scene-title">
                  <h3>Scene {{ index + 1 }}</h3><button
                    class="danger small"
                    :disabled="draftScenes.length <= 6"
                    @click="removeScene(index)"
                  >
                    Xóa
                  </button>
                </div>
                <label>Narration <textarea
                  v-model="scene.narrationText"
                  rows="3"
                  required
                /></label>
                <label>Caption / chữ trên màn hình <textarea
                  v-model="scene.onScreenText"
                  rows="2"
                /></label>
                <label>Đề xuất hình ảnh <textarea
                  v-model="scene.visualBrief"
                  rows="2"
                /></label>
                <label>Thời lượng (ms) <input
                  v-model.number="scene.estDurationMs"
                  type="number"
                  min="1"
                  max="90000"
                ></label>
                <label>Claims liên kết
                  <select
                    v-model="scene.claimIds"
                    multiple
                    size="3"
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
                :disabled="draftScenes.length >= 10 || !approvedClaims.length"
                @click="addScene"
              >
                Thêm scene
              </button>
              <button
                :disabled="busy || selectedVersion.status === 'approved' || selectedVersion.status === 'in_review'"
                @click="saveScript"
              >
                Lưu version mới
              </button>
            </div>
            <div class="review-actions">
              <button
                v-if="selectedVersion.status === 'draft' || selectedVersion.status === 'rejected'"
                class="secondary"
                :disabled="busy"
                @click="reviewVersion('submit')"
              >
                Gửi duyệt
              </button>
              <template v-if="selectedVersion.status === 'in_review'">
                <button
                  :disabled="busy"
                  @click="reviewVersion('approve')"
                >
                  Duyệt kịch bản
                </button>
                <button
                  class="danger"
                  :disabled="busy"
                  @click="reviewVersion('reject')"
                >
                  Từ chối
                </button>
              </template>
              <button
                v-if="selectedProject.status === 'approved'"
                class="secondary"
                :disabled="busy"
                @click="proceedToAssets"
              >
                Chuyển sang assets
              </button>
            </div>
          </template>
          <p
            v-else
            class="empty"
          >
            Chưa có version. Cần tối thiểu 6 claim đã xác nhận để tạo kịch bản grounded.
          </p>
        </section>
      </div>
      <section
        v-else-if="!loading"
        class="card empty"
      >
        Chọn một dự án hoặc tạo ý tưởng mới để bắt đầu.
      </section>
    </div>
  </section>
</template>

<style scoped>
.studio-grid { display: grid; grid-template-columns: minmax(250px, 310px) minmax(0, 1fr); gap: 18px; align-items: start; }
.studio-sidebar, .studio-main { display: grid; gap: 18px; min-width: 0; }
.project-board { display: grid; gap: 9px; }
.project-board h2 { display: flex; justify-content: space-between; }
.project-choice { display: grid; justify-items: start; gap: 5px; width: 100%; padding: 13px; background: #f8faff; color: #26344e; border: 1px solid #e0e7f1; text-align: left; }
.project-choice small, .muted { color: #657187; }
.project-choice.active { border-color: #385ed3; background: #eef2ff; }
.section-heading, .scene-title, .editor-footer, .review-actions { display: flex; align-items: center; justify-content: space-between; gap: 10px; }
.section-heading { margin-bottom: 14px; }
.section-heading h2 { margin: 4px 0; }
.source-list, .scene-list { display: grid; gap: 10px; margin-top: 14px; }
.source-item, .claim-item, .scene-editor { border: 1px solid #e0e7f1; border-radius: 8px; padding: 14px; }
.source-item summary { cursor: pointer; font-weight: 650; }
.source-item a { color: #29499f; word-break: break-word; }
blockquote { margin: 10px 0; padding-left: 12px; border-left: 3px solid #9db5ff; color: #52617b; max-height: 150px; overflow: auto; }
.claim-item { display: flex; justify-content: space-between; align-items: start; gap: 12px; margin-top: 10px; }
.claim-item p { margin: 8px 0; }
.claim-item small { display: block; color: #657187; }
.scene-editor { display: grid; gap: 12px; }
.scene-title h3 { margin: 0; }
.version-picker { margin-bottom: 16px; }
.full-width { grid-column: 1 / -1; }
.top-gap { margin-top: 14px; }
.editor-footer, .review-actions { flex-wrap: wrap; margin-top: 14px; }
.editor-footer span { color: #657187; margin-right: auto; }
.review-actions { justify-content: flex-start; }
@media (max-width: 900px) { .studio-grid { grid-template-columns: 1fr; } }
</style>
