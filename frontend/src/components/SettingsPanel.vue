<template>
  <div>
    <el-tabs v-model="activeTab" type="border-card" @tab-change="onTabChange">
      <el-tab-pane label="RDMP 账号" name="account">
        <AccountSettingsPanel ref="accountPanelRef" />
      </el-tab-pane>
      <el-tab-pane label="大模型配置" name="llm">
        <LlmConfigPanel ref="llmPanelRef" />
      </el-tab-pane>
    </el-tabs>
  </div>
</template>

<script setup>
import { ref } from 'vue'
import AccountSettingsPanel from './AccountSettingsPanel.vue'
import LlmConfigPanel from './LlmConfigPanel.vue'

const activeTab = ref('account')
const accountPanelRef = ref(null)
const llmPanelRef = ref(null)

function onTabChange(name) {
  if (name === 'account') {
    accountPanelRef.value?.refresh?.()
  }
}
</script>
