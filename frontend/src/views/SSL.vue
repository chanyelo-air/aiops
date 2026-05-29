<template>
  <div>
    <el-card shadow="never">
      <template #header>
        <div style="display: flex; justify-content: space-between; align-items: center">
          <span>SSL 证书监控</span>
          <el-button type="primary" @click="dialogVisible = true"><el-icon><Plus /></el-icon> 添加域名</el-button>
        </div>
      </template>
      <el-table :data="certs" stripe>
        <el-table-column prop="domain" label="域名" />
        <el-table-column prop="port" label="端口" width="80" />
        <el-table-column prop="issuer" label="颁发机构" />
        <el-table-column prop="remaining_days" label="剩余天数" width="100">
          <template #default="{ row }">
            <el-tag :type="row.remaining_days < 30 ? 'danger' : 'success'" size="small">{{ row.remaining_days }} 天</el-tag>
          </template>
        </el-table-column>
        <el-table-column label="状态" width="80">
          <template #default="{ row }">
            <el-tag :type="row.is_valid ? 'success' : 'danger'" size="small">{{ row.is_valid ? '有效' : '异常' }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column label="操作" width="100">
          <template #default="{ row }">
            <el-popconfirm title="确认删除？" @confirm="deleteCert(row.id)">
              <template #reference><el-button size="small" type="danger">删除</el-button></template>
            </el-popconfirm>
          </template>
        </el-table-column>
      </el-table>
    </el-card>

    <el-dialog v-model="dialogVisible" title="添加域名" width="400px">
      <el-form :model="form" label-width="60px">
        <el-form-item label="域名"><el-input v-model="form.domain" placeholder="example.com" /></el-form-item>
        <el-form-item label="端口"><el-input-number v-model="form.port" :min="1" :max="65535" /></el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="dialogVisible = false">取消</el-button>
        <el-button type="primary" @click="addCert">添加</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup>
import { ref, onMounted } from 'vue'
import { ElMessage } from 'element-plus'
import api from '../api'

const certs = ref([])
const dialogVisible = ref(false)
const form = ref({ domain: '', port: 443 })

async function fetchCerts() {
  const { data } = await api.get('/servers/ssl')
  certs.value = data.certificates
}

async function addCert() {
  try {
    await api.post('/servers/ssl', form.value)
    ElMessage.success('添加成功')
    dialogVisible.value = false
    form.value = { domain: '', port: 443 }
    fetchCerts()
  } catch { /* interceptor */ }
}

async function deleteCert(id) {
  await api.delete(`/servers/ssl/${id}`)
  ElMessage.success('已删除')
  fetchCerts()
}

onMounted(fetchCerts)
</script>
