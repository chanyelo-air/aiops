<template>
  <div>
    <el-card shadow="never">
      <template #header>系统参数 - LDAP 配置</template>
      <el-form :model="form" label-width="160px" style="max-width: 600px">
        <el-form-item label="启用 LDAP">
          <el-switch v-model="ldapEnabled" active-value="true" inactive-value="false" />
        </el-form-item>
        <el-form-item label="LDAP Server URL"><el-input v-model="form.ldap_server_url" placeholder="ldap://192.168.1.1:389" /></el-form-item>
        <el-form-item label="Bind DN"><el-input v-model="form.ldap_bind_dn" /></el-form-item>
        <el-form-item label="Bind Password"><el-input v-model="form.ldap_bind_password" type="password" /></el-form-item>
        <el-form-item label="User Search Base"><el-input v-model="form.ldap_user_search_base" /></el-form-item>
        <el-form-item label="User Filter"><el-input v-model="form.ldap_user_filter" placeholder="(uid=%(user)s)" /></el-form-item>
        <el-form-item>
          <el-button type="primary" @click="saveLdap">保存 LDAP 配置</el-button>
        </el-form-item>
      </el-form>
    </el-card>
  </div>
</template>

<script setup>
import { ref, computed, onMounted } from 'vue'
import { ElMessage } from 'element-plus'
import api from '../api'

const form = ref({
  ldap_enabled: 'false', ldap_server_url: '', ldap_bind_dn: '',
  ldap_bind_password: '', ldap_user_search_base: '', ldap_user_filter: '',
})

const ldapEnabled = computed({
  get: () => form.value.ldap_enabled,
  set: (v) => { form.value.ldap_enabled = v },
})

async function fetchSettings() {
  const { data } = await api.get('/settings/')
  Object.assign(form.value, data.configs)
}

async function saveLdap() {
  form.value.ldap_enabled = ldapEnabled.value
  await api.post('/settings/ldap', form.value)
  ElMessage.success('LDAP 配置已更新')
}

onMounted(fetchSettings)
</script>
