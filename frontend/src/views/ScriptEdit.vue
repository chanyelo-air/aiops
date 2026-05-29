<template>
  <div>
    <el-card shadow="never">
      <template #header>
        <div style="display: flex; justify-content: space-between; align-items: center">
          <span>{{ scriptId ? '编辑脚本' : '新建脚本' }}</span>
          <div>
            <el-button @click="$router.push('/scripts')">返回</el-button>
            <el-button type="primary" @click="saveScript">保存</el-button>
          </div>
        </div>
      </template>

      <el-form :model="form" label-width="80px">
        <el-row :gutter="16">
          <el-col :span="12">
            <el-form-item label="脚本名称"><el-input v-model="form.name" /></el-form-item>
          </el-col>
          <el-col :span="6">
            <el-form-item label="类型">
              <el-select v-model="form.script_type">
                <el-option label="Shell" value="sh" />
                <el-option label="Python" value="py" />
              </el-select>
            </el-form-item>
          </el-col>
          <el-col :span="6">
            <el-form-item label="描述"><el-input v-model="form.description" /></el-form-item>
          </el-col>
        </el-row>
        <el-form-item label="脚本内容">
          <el-input v-model="form.content" type="textarea" :autosize="{ minRows: 15, maxRows: 30 }" style="font-family: monospace" />
        </el-form-item>
      </el-form>
    </el-card>
  </div>
</template>

<script setup>
import { ref, onMounted } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import api from '../api'

const route = useRoute()
const router = useRouter()
const scriptId = route.params.id
const form = ref({ name: '', script_type: 'sh', content: '', description: '' })

async function fetchScript() {
  if (!scriptId) return
  const { data } = await api.get(`/scripts/${scriptId}`)
  form.value = data.script
}

async function saveScript() {
  try {
    if (scriptId) {
      await api.put(`/scripts/${scriptId}`, form.value)
    } else {
      const { data } = await api.post('/scripts/', form.value)
      router.replace(`/scripts/${data.script.id}/edit`)
    }
    ElMessage.success('保存成功')
  } catch { /* interceptor */ }
}

onMounted(fetchScript)
</script>
