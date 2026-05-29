<template>
  <div>
    <el-card shadow="never">
      <template #header>
        <div style="display: flex; justify-content: space-between; align-items: center">
          <span>主机列表</span>
          <div>
            <el-button type="primary" @click="openDialog(null)"><el-icon><Plus /></el-icon> 手动录入</el-button>
            <el-button @click="openGroupDialog"><el-icon><FolderAdd /></el-icon> 新建分组</el-button>
          </div>
        </div>
      </template>

      <el-table :data="servers" stripe style="width: 100%">
        <el-table-column prop="hostname" label="主机名" />
        <el-table-column prop="ip_address" label="IP 地址" />
        <el-table-column prop="port" label="端口" width="80" />
        <el-table-column prop="group_name" label="分组" />
        <el-table-column prop="os_name" label="操作系统" />
        <el-table-column label="配置" width="120">
          <template #default="{ row }">{{ row.cpu_cores }}C / {{ row.memory_gb }}G</template>
        </el-table-column>
        <el-table-column prop="status" label="状态" width="100">
          <template #default="{ row }">
            <el-tag :type="row.status === 'Running' ? 'success' : 'danger'" size="small">{{ row.status }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column label="操作" width="160">
          <template #default="{ row }">
            <el-button size="small" @click="openDialog(row)">编辑</el-button>
            <el-popconfirm title="确认删除？" @confirm="deleteServer(row.id)">
              <template #reference><el-button size="small" type="danger">删除</el-button></template>
            </el-popconfirm>
          </template>
        </el-table-column>
      </el-table>
    </el-card>

    <el-dialog v-model="dialogVisible" :title="editingServer ? '编辑服务器' : '添加服务器'" width="600px">
      <el-form :model="form" label-width="100px">
        <el-form-item label="主机名"><el-input v-model="form.hostname" /></el-form-item>
        <el-form-item label="IP 地址"><el-input v-model="form.ip_address" /></el-form-item>
        <el-form-item label="SSH 端口"><el-input-number v-model="form.port" :min="1" :max="65535" /></el-form-item>
        <el-form-item label="SSH 用户名"><el-input v-model="form.username" /></el-form-item>
        <el-form-item label="SSH 密码"><el-input v-model="form.password" type="password" placeholder="不修改请留空" /></el-form-item>
        <el-form-item label="分组">
          <el-select v-model="form.group_id" placeholder="选择分组" clearable>
            <el-option v-for="g in groups" :key="g.id" :label="g.name" :value="g.id" />
          </el-select>
        </el-form-item>
        <el-row :gutter="16">
          <el-col :span="12"><el-form-item label="CPU 核数"><el-input-number v-model="form.cpu_cores" :min="1" /></el-form-item></el-col>
          <el-col :span="12"><el-form-item label="内存 (GB)"><el-input-number v-model="form.memory_gb" :min="1" /></el-form-item></el-col>
        </el-row>
        <el-form-item label="操作系统"><el-input v-model="form.os_name" /></el-form-item>
        <el-form-item label="状态">
          <el-select v-model="form.status">
            <el-option label="运行中" value="Running" />
            <el-option label="已停止" value="Stopped" />
          </el-select>
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="dialogVisible = false">取消</el-button>
        <el-button type="primary" @click="saveServer">保存</el-button>
      </template>
    </el-dialog>

    <el-dialog v-model="groupDialogVisible" title="新建分组" width="400px">
      <el-form :model="groupForm" label-width="80px">
        <el-form-item label="分组名"><el-input v-model="groupForm.name" /></el-form-item>
        <el-form-item label="上级分组">
          <el-select v-model="groupForm.parent_id" placeholder="无 (顶级)" clearable>
            <el-option v-for="g in groups" :key="g.id" :label="g.name" :value="g.id" />
          </el-select>
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="groupDialogVisible = false">取消</el-button>
        <el-button type="primary" @click="saveGroup">保存</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup>
import { ref, onMounted } from 'vue'
import { ElMessage } from 'element-plus'
import api from '../api'

const servers = ref([])
const groups = ref([])
const dialogVisible = ref(false)
const groupDialogVisible = ref(false)
const editingServer = ref(null)
const form = ref({})
const groupForm = ref({ name: '', parent_id: null })

const defaultForm = () => ({
  hostname: '', ip_address: '', port: 22, username: 'root', password: '',
  cpu_cores: 1, memory_gb: 1, os_name: 'CentOS 7.9', provider: 'private',
  status: 'Running', group_id: null,
})

async function fetchData() {
  const { data } = await api.get('/servers/')
  servers.value = data.servers
  groups.value = data.groups
}

function openDialog(server) {
  editingServer.value = server
  form.value = server ? { ...server, password: '' } : defaultForm()
  dialogVisible.value = true
}

function openGroupDialog() {
  groupForm.value = { name: '', parent_id: null }
  groupDialogVisible.value = true
}

async function saveServer() {
  try {
    if (editingServer.value) {
      await api.put(`/servers/${editingServer.value.id}`, form.value)
      ElMessage.success('更新成功')
    } else {
      await api.post('/servers/', form.value)
      ElMessage.success('添加成功')
    }
    dialogVisible.value = false
    fetchData()
  } catch { /* interceptor */ }
}

async function deleteServer(id) {
  await api.delete(`/servers/${id}`)
  ElMessage.success('已删除')
  fetchData()
}

async function saveGroup() {
  try {
    await api.post('/servers/groups', groupForm.value)
    ElMessage.success('分组创建成功')
    groupDialogVisible.value = false
    fetchData()
  } catch { /* interceptor */ }
}

onMounted(fetchData)
</script>
