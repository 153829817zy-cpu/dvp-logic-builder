<template>
  <div class="panel-loading" role="status" aria-live="polite">
    <span class="panel-loading-indicator" aria-hidden="true" />
    {{ message }}
  </div>
</template>

<script setup>
defineProps({
  message: { type: String, default: '正在加载页面…' },
})
</script>

<style scoped>
.panel-loading {
  display: flex;
  min-height: 220px;
  align-items: center;
  justify-content: center;
  gap: 10px;
  color: var(--muted-fg);
  font-size: 13px;
}
.panel-loading-indicator {
  width: 16px;
  height: 16px;
  border: 2px solid var(--primary-soft);
  border-top-color: var(--primary);
  border-radius: 50%;
  animation: panel-loading-spin .7s linear infinite;
}
@keyframes panel-loading-spin { to { transform: rotate(360deg); } }
</style>
