<script setup lang="ts">
import { computed } from 'vue'

const props = defineProps<{
  kind: 'project' | 'claim' | 'version' | 'job' | 'risk' | 'source'
  status: string
  prefix?: string
  suffix?: string
}>()

const labels: Record<string, string> = {
  idea: 'Idea',
  research: 'Research',
  script_draft: 'Script Draft',
  in_review: 'Pending Approval',
  approved: 'Approved',
  assets: 'Assets',
  archived: 'Archived',
  needs_review: 'Pending',
  supported: 'Verified',
  unsupported: 'Unsupported',
  draft: 'Draft',
  rejected: 'Rejected',
  queued: 'Queued',
  running: 'Running',
  succeeded: 'Completed',
  failed: 'Failed',
  cancelled: 'Cancelled',
  low: 'Risk: Low',
  medium: 'Risk: Medium',
  high: 'Risk: High',
  trusted: 'High',
  untrusted: 'Unverified',
}

const tone = computed(() => {
  if (props.kind === 'risk') {
    return props.status === 'high' ? 'danger' : props.status === 'medium' ? 'warning' : 'success'
  }
  if (props.kind === 'claim') {
    return props.status === 'supported' ? 'success' : props.status === 'unsupported' ? 'danger' : 'warning'
  }
  if (props.kind === 'job') {
    return props.status === 'failed' || props.status === 'cancelled'
      ? 'danger' : props.status === 'succeeded' ? 'success' : 'info'
  }
  if (props.kind === 'version') {
    return props.status === 'approved' ? 'success' : props.status === 'rejected' ? 'danger' : 'info'
  }
  if (props.kind === 'project') {
    return props.status === 'approved' || props.status === 'assets'
      ? 'success' : props.status === 'in_review' ? 'warning' : 'info'
  }
  return props.status === 'trusted' ? 'success' : 'neutral'
})
</script>

<template>
  <span
    class="status-badge"
    :class="`tone-${tone}`"
  >
    {{ prefix }}{{ labels[status] ?? status }}{{ suffix }}
  </span>
</template>

<style scoped>
.status-badge { display: inline-flex; align-items: center; padding: 2px 8px; border-radius: 999px; font-size: 12px; font-weight: 600; letter-spacing: .2px; line-height: 14px; white-space: nowrap; }
.tone-info { color: #3730a3; background: #eef2ff; }
.tone-success { color: #14532d; background: #dcfce7; }
.tone-warning { color: #78350f; background: #fef3c7; }
.tone-danger { color: #991b1b; background: #fee2e2; }
.tone-neutral { color: #475569; background: #f1f5f9; }
</style>
