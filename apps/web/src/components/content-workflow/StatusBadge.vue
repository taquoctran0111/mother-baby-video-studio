<script setup lang="ts">
import { computed } from 'vue'

const props = defineProps<{
  kind: 'project' | 'claim' | 'version' | 'job' | 'risk' | 'source'
  status: string
}>()

const labels: Record<string, string> = {
  idea: 'Ý tưởng',
  research: 'Nghiên cứu',
  script_draft: 'Bản nháp',
  in_review: 'Chờ duyệt',
  approved: 'Đã duyệt',
  assets: 'Assets',
  archived: 'Đã lưu trữ',
  needs_review: 'Chờ xác nhận',
  supported: 'Đã xác nhận',
  unsupported: 'Không hỗ trợ',
  draft: 'Bản nháp',
  rejected: 'Bị từ chối',
  queued: 'Đang chờ',
  running: 'Đang xử lý',
  succeeded: 'Hoàn tất',
  failed: 'Thất bại',
  cancelled: 'Đã hủy',
  low: 'Rủi ro thấp',
  medium: 'Rủi ro trung bình',
  high: 'Rủi ro cao',
  trusted: 'Đáng tin cậy',
  untrusted: 'Chưa xác minh',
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
    {{ labels[status] ?? status }}
  </span>
</template>

<style scoped>
.status-badge { display: inline-flex; align-items: center; min-height: 24px; padding: 3px 9px; border-radius: 999px; font-size: .74rem; font-weight: 700; line-height: 1.25; white-space: nowrap; }
.tone-info { color: #3949ab; background: #eef2ff; }
.tone-success { color: #13734d; background: #e8f7ef; }
.tone-warning { color: #935d05; background: #fff5dc; }
.tone-danger { color: #a32626; background: #fff0ef; }
.tone-neutral { color: #5d687a; background: #eff2f6; }
</style>
