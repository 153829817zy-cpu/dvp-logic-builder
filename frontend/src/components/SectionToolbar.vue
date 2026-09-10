<template>
  <header class="section-toolbar">
    <div class="section-toolbar-copy">
      <h3 class="section-title">{{ title }}</h3>
      <p v-if="subtitle" class="section-toolbar-subtitle">{{ subtitle }}</p>
    </div>
    <div v-if="$slots.actions" class="section-toolbar-actions"><slot name="actions" /></div>
  </header>
</template>

<script setup>
defineProps({
  title: { type: String, required: true },
  subtitle: { type: String, default: '' },
})
</script>

<style scoped>
.section-toolbar { display: flex; align-items: flex-start; justify-content: space-between; gap: 16px; margin-bottom: 16px; }
.section-toolbar .section-title { margin: 0; }
.section-toolbar-subtitle { margin: 6px 0 0; color: var(--muted-fg); font-size: 13px; line-height: 1.5; }
.section-toolbar-actions { display: flex; flex: none; align-items: center; gap: 8px; }
@media (max-width: 640px) { .section-toolbar { align-items: stretch; flex-direction: column; }.section-toolbar-actions { justify-content: flex-end; } }
</style>
