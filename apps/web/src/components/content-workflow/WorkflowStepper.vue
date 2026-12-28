<script setup lang="ts">
import { computed } from 'vue'
import type { ProjectStatus } from '../../api/content'

const props = defineProps<{ status: ProjectStatus }>()
const emit = defineEmits<{ select: [tab: 'idea' | 'sources' | 'claims' | 'script'] }>()

const stages = [
  { title: 'Ý tưởng', tab: 'idea' },
  { title: 'Nghiên cứu', tab: 'sources' },
  { title: 'Kịch bản', tab: 'script' },
  { title: 'Chờ duyệt', tab: 'script' },
  { title: 'Đã duyệt', tab: 'script' },
  { title: 'Assets', tab: 'script' },
] as const

const currentStage = computed(() => {
  if (props.status === 'archived') return -1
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

function openStage(tab: typeof stages[number]['tab'], stageIndex: number): void {
  if (stageIndex <= currentStage.value) emit('select', tab)
}
</script>

<template>
  <nav
    class="workflow-stepper"
    aria-label="Tiến trình dự án"
  >
    <span
      v-if="status === 'archived'"
      class="archived-notice"
    >Dự án đã lưu trữ · quy trình chỉ xem</span>
    <button
      v-for="(stage, index) in stages"
      :key="stage.title"
      type="button"
      class="workflow-step"
      :class="{ current: index === currentStage, complete: index < currentStage, locked: index > currentStage }"
      :disabled="status === 'archived' || index > currentStage"
      :aria-current="index === currentStage ? 'step' : undefined"
      @click="openStage(stage.tab, index)"
    >
      <span class="step-marker">{{ index < currentStage ? '✓' : index + 1 }}</span>
      <span>{{ stage.title }}</span>
    </button>
  </nav>
</template>

<style scoped>
.workflow-stepper { display: flex; align-items: stretch; gap: 8px; overflow-x: auto; padding: 4px 1px 10px; }
.workflow-step { display: inline-flex; align-items: center; gap: 8px; flex: 1 0 max-content; min-height: 40px; padding: 7px 10px; color: #667085; background: transparent; border: 1px solid transparent; border-radius: 9px; font-size: .78rem; white-space: nowrap; }
.step-marker { display: grid; place-items: center; width: 23px; height: 23px; flex: 0 0 23px; border-radius: 50%; color: #667085; background: #edf0f5; font-size: .7rem; font-weight: 750; }
.workflow-step.complete .step-marker { color: #13734d; background: #e8f7ef; }
.workflow-step.current { color: #3347a8; border-color: #d8e0ff; background: #f3f5ff; }
.workflow-step.current .step-marker { color: white; background: #465bd0; }
.workflow-step.locked { opacity: .6; cursor: not-allowed; }
.archived-notice { align-self: center; padding: 8px 10px; color: #667085; font-size: .8rem; white-space: nowrap; }
@media (max-width: 760px) { .workflow-stepper { margin-right: -16px; padding-right: 16px; } }
</style>
