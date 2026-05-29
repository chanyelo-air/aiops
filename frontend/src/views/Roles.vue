<template>
  <div>
    <el-card shadow="never">
      <template #header>
        <div style="display: flex; justify-content: space-between; align-items: center">
          <span>角色管理</span>
          <el-button type="primary" @click="openDialog(null)"><el-icon><Plus /></el-icon> 新建角色</el-button>
        </div>
      </template>
      <el-table :data="roles" stripe>
        <el-table-column prop="id" label="ID" width="60" />
        <el-table-column prop="name" label="角色名称" />
        <el-table-column prop="user_count" label="用户数" width="100" />
        <el-table-column label="操作" width="180">
          <template #default="{ row }">
            <el-button size="small" @click="openDialog(row)">编辑</el-button>
            <el-popconfirm title="确认删除？" @confirm="deleteRole(row.id)">
              <template #reference><el-button size="small" type="danger">删除</el-button></template>
            </el-popconfirm>
          </template>
        </el-table-column>
      </el-table>
    </el-card>

    <el-dialog v-model="dialogVisible" :title="editingRole ? '编辑角色' : '新建角色'" width="500px">
      <el-form :model="form" label-width="100px">
        <el-form-item label="角色名称"><el-input v-model="form.name" /></el-form-item>
        <el-form-item label="数据权限">
          <el-checkbox-group v-model="form.server_groups">
            <el-checkbox v-for="g in groups" :key="g.id" :value="g.id">{{ g.name }}</el-checkbox>
          </el-checkbox-group>
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="dialogVisible = false">取消</el-button>
        <el-button type="primary" @click="saveRole">保存</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup>
import { ref, onMounted } from 'vue'
import { ElMessage } from 'element-plus'
import api from '../api'

const roles = ref([])
const groups = ref([])
const dialogVisible = ref(false)
const editingRole = ref(null)
const form = ref({ name: '', server_groups: [] })

async function fetchRoles() {
  const { data } = await api.get('/roles/')
  roles.value = data.roles
}

async function fetchGroups() {
  const { data } = await api.get('/servers/groups')
  groups.value = data.groups
}

function openDialog(role) {
  editingRole.value = role
  form.value = role ? { name: role.name, server_groups: [...role.server_groups] } : { name: '', server_groups: [] }
  dialogVisible.value = true
}

async function saveRole() {
  try {
    if (editingRole.value) {
      await api.put(`/roles/${editingRole.value.id}`, form.value)
    } else {
      await api.post('/roles/', form.value)
    }
    ElMessage.success('保存成功')
    dialogVisible.value = false
    fetchRoles()
  } catch { /* interceptor */ }
}

async function deleteRole(id) {
  await api.delete(`/roles/${id}`)
  ElMessage.success('已删除')
  fetchRoles()
}

onMounted(() => { fetchRoles(); fetchGroups() })
</script>
