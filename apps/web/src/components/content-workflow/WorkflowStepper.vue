<script setup lang="ts">
import { computed } from 'vue'
import type { ProjectStatus } from '../../api/content'

const props = defineProps<{ status: ProjectStatus; creationMode?: 'manual' | 'auto' }>()
const emit = defineEmits<{ select: [tab: 'idea' | 'sources' | 'claims' | 'script'] }>()

const stages = [
  { title: 'Idea', tab: 'idea' },
  { title: 'Research', tab: 'sources' },
  { title: 'Script Draft', tab: 'script' },
  { title: 'Pending Approval', tab: 'script' },
  { title: 'Approved', tab: 'script' },
  { title: 'Assets', tab: 'script' },
] as const

const visibleStages = computed(() => props.creationMode === 'auto'
  ? [
    { title: 'Tự động tạo', tab: 'script' as const },
    { title: 'Script Draft', tab: 'script' as const },
    { title: 'Pending Approval', tab: 'script' as const },
    { title: 'Approved', tab: 'script' as const },
  ]
  : stages)

const currentStage = computed(() => {
  if (props.status === 'archived') return -1
  if (props.creationMode === 'auto') {
    if (props.status === 'idea' || props.status === 'research') return 0
    if (props.status === 'script_draft') return 1
    if (props.status === 'in_review') return 2
    if (props.status === 'approved') return 3
    if (props.status === 'assets') return 3
  }
  const index: Record<ProjectStatus, number> = {
    idea: 0,
    research: 1,
    script_draft: 2,
    in_review: 3,
    approved: 4,
    assets: 5,
    archived: -1,
  }
  return index[props.status]
})

function openStage(tab: 'idea' | 'sources' | 'claims' | 'script', stageIndex: number): void {
  if (stageIndex <= currentStage.value) emit('select', tab)
}
</script>

<template>
  <nav
    class="workflow-stepper"
    :class="{ 'auto-stepper': creationMode === 'auto' }"
    aria-label="Tiến trình dự án"
  >
    <span
      v-if="status === 'archived'"
      class="archived-notice"
    >Dự án đã lưu trữ · quy trình chỉ xem</span>
    <button
      v-for="(stage, index) in visibleStages"
      :key="stage.title"
      type="button"
      class="workflow-step"
      :class="{ current: index === currentStage, complete: index < currentStage, locked: index > currentStage }"
      :disabled="status === 'archived' || index > currentStage"
      :aria-current="index === currentStage ? 'step' : undefined"
      @click="openStage(stage.tab, index)"
    >
      <span class="step-marker"><span
        v-if="index < currentStage"
        class="material-symbols-outlined"
        aria-hidden="true"
      >check</span><template v-else>{{ index + 1 }}</template></span>
      <span class="step-title">{{ index + 1 }}. {{ stage.title }}</span>
    </button>
  </nav>
</template>

<style scoped>
.workflow-stepper { display: grid; grid-template-columns: repeat(6, minmax(0, 1fr)); gap: 4px; margin-bottom: 12px; }
.workflow-stepper.auto-stepper { grid-template-columns: repeat(4, minmax(0, 1fr)); }
.workflow-step { justify-content: flex-start; gap: 4px; min-height: 0; min-width: 0; padding: 8px; color: #475569; background: #f8fafc; border: 1px solid #e2e8f0; border-radius: 8px; font-size: 12px; font-weight: 600; letter-spacing: .2px; line-height: 14px; }
.workflow-step:hover:not(:disabled) { color: #475569; background: #f8fafc; }
.step-title { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.step-marker { display: grid; place-items: center; width: 20px; height: 20px; flex: 0 0 20px; border-radius: 50%; color: #475569; background: #e2e8f0; font-family: "Red Hat Mono", Consolas, monospace; font-size: 12px; font-weight: 500; }
.step-marker .material-symbols-outlined { font-size: 14px; }
.workflow-step.complete { color: #14532d; background: rgb(220 252 231 / 60%); border-color: rgb(21 128 61 / 20%); }
.workflow-step.complete:hover:not(:disabled) { color: #14532d; background: rgb(220 252 231 / 60%); }
.workflow-step.complete .step-marker { color: #fff; background: #15803d; }
.workflow-step.current { color: #3730a3; border-color: rgb(79 70 229 / 40%); background: #eef2ff; }
.workflow-step.current:hover:not(:disabled) { color: #3730a3; background: #eef2ff; }
.workflow-step.current .step-marker { color: white; background: #4f46e5; }
.workflow-step:disabled { cursor: default; opacity: 1; }
.archived-notice { grid-column: 1 / -1; padding: 4px 0; color: #475569; font-size: 12px; }
@media (max-width: 900px) { .workflow-stepper { grid-template-columns: repeat(3, minmax(0, 1fr)); } }
</style>
