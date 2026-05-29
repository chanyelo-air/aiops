<template>
  <div>
    <el-card shadow="never">
      <template #header>
        <div style="display: flex; justify-content: space-between; align-items: center">
          <span>脚本库</span>
          <el-button type="primary" @click="$router.push('/scripts/new')"><el-icon><Plus /></el-icon> 新建脚本</el-button>
        </div>
      </template>
      <el-table :data="scripts" stripe>
        <el-table-column prop="name" label="脚本名称" />
        <el-table-column prop="script_type" label="类型" width="100">
          <template #default="{ row }">
            <el-tag size="small">{{ row.script_type === 'sh' ? 'Shell' : row.script_type === 'py' ? 'Python' : row.script_type }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="description" label="描述" />
        <el-table-column prop="created_by" label="创建人" width="100" />
        <el-table-column prop="updated_at" label="更新时间" width="180">
          <template #default="{ row }">{{ formatDate(row.updated_at) }}</template>
        </el-table-column>
        <el-table-column label="操作" width="180">
          <template #default="{ row }">
            <el-button size="small" @click="$router.push(`/scripts/${row.id}/edit`)">编辑</el-button>
            <el-popconfirm title="确认删除？" @confirm="deleteScript(row.id)">
              <template #reference><el-button size="small" type="danger">删除</el-button></template>
            </el-popconfirm>
          </template>
        </el-table-column>
      </el-table>
    </el-card>
  </div>
</template>

<script setup>
import { ref, onMounted } from 'vue'
import { ElMessage } from 'element-plus'
import api from '../api'

const scripts = ref([])

async function fetchScripts() {
  const { data } = await api.get('/scripts/')
  scripts.value = data.scripts
}

function formatDate(iso) {
  if (!iso) return ''
  return new Date(iso).toLocaleString('zh-CN')
}

async function deleteScript(id) {
  await api.delete(`/scripts/${id}`)
  ElMessage.success('已删除')
  fetchScripts()
}

onMounted(fetchScripts)
</script>
