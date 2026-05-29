<template>
  <div>
    <el-card shadow="never">
      <template #header>用户管理</template>
      <el-table :data="users" stripe>
        <el-table-column prop="id" label="ID" width="60" />
        <el-table-column prop="username" label="用户名" />
        <el-table-column prop="email" label="邮箱" />
        <el-table-column prop="phone" label="手机号" />
        <el-table-column prop="department" label="部门" />
        <el-table-column label="角色" width="200">
          <template #default="{ row }">
            <el-tag v-for="r in row.roles" :key="r.id" size="small" style="margin: 2px">{{ r.name }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column label="管理员" width="80">
          <template #default="{ row }"><el-tag v-if="row.is_superuser" type="danger" size="small">Admin</el-tag></template>
        </el-table-column>
        <el-table-column label="状态" width="80">
          <template #default="{ row }">
            <el-tag :type="row.is_active ? 'success' : 'info'" size="small">{{ row.is_active ? '正常' : '禁用' }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column label="操作" width="260">
          <template #default="{ row }">
            <el-button size="small" @click="openEdit(row)">编辑</el-button>
            <el-button size="small" @click="openRoles(row)">角色</el-button>
            <el-button size="small" :type="row.is_active ? 'warning' : 'success'" @click="toggleStatus(row)">{{ row.is_active ? '禁用' : '启用' }}</el-button>
            <el-popconfirm title="确认删除？" @confirm="deleteUser(row.id)">
              <template #reference><el-button size="small" type="danger">删除</el-button></template>
            </el-popconfirm>
          </template>
        </el-table-column>
      </el-table>
    </el-card>

    <el-dialog v-model="editDialogVisible" title="编辑用户" width="500px">
      <el-form :model="editForm" label-width="80px">
        <el-form-item label="用户名"><el-input v-model="editForm.username" /></el-form-item>
        <el-form-item label="邮箱"><el-input v-model="editForm.email" /></el-form-item>
        <el-form-item label="手机号"><el-input v-model="editForm.phone" /></el-form-item>
        <el-form-item label="部门"><el-input v-model="editForm.department" /></el-form-item>
        <el-form-item label="管理员"><el-switch v-model="editForm.is_superuser" /></el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="editDialogVisible = false">取消</el-button>
        <el-button type="primary" @click="saveEdit">保存</el-button>
      </template>
    </el-dialog>

    <el-dialog v-model="roleDialogVisible" title="分配角色" width="400px">
      <el-checkbox-group v-model="selectedRoles">
        <el-checkbox v-for="r in allRoles" :key="r.id" :value="r.id">{{ r.name }}</el-checkbox>
      </el-checkbox-group>
      <template #footer>
        <el-button @click="roleDialogVisible = false">取消</el-button>
        <el-button type="primary" @click="saveRoles">保存</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup>
import { ref, onMounted } from 'vue'
import { ElMessage } from 'element-plus'
import api from '../api'

const users = ref([])
const allRoles = ref([])
const editDialogVisible = ref(false)
const roleDialogVisible = ref(false)
const editForm = ref({})
const editingUserId = ref(null)
const selectedRoles = ref([])

async function fetchUsers() {
  const { data } = await api.get('/users/')
  users.value = data.users
}

async function fetchRoles() {
  const { data } = await api.get('/roles/')
  allRoles.value = data.roles
}

function openEdit(user) {
  editingUserId.value = user.id
  editForm.value = { username: user.username, email: user.email, phone: user.phone, department: user.department, is_superuser: user.is_superuser }
  editDialogVisible.value = true
}

async function saveEdit() {
  try {
    await api.put(`/users/${editingUserId.value}`, editForm.value)
    ElMessage.success('更新成功')
    editDialogVisible.value = false
    fetchUsers()
  } catch { /* interceptor */ }
}

function openRoles(user) {
  editingUserId.value = user.id
  selectedRoles.value = user.roles.map(r => r.id)
  roleDialogVisible.value = true
}

async function saveRoles() {
  await api.put(`/users/${editingUserId.value}/roles`, { role_ids: selectedRoles.value })
  ElMessage.success('角色已更新')
  roleDialogVisible.value = false
  fetchUsers()
}

async function toggleStatus(user) {
  await api.post(`/users/${user.id}/toggle`)
  ElMessage.success('状态已更新')
  fetchUsers()
}

async function deleteUser(id) {
  await api.delete(`/users/${id}`)
  ElMessage.success('已删除')
  fetchUsers()
}

onMounted(() => { fetchUsers(); fetchRoles() })
</script>
