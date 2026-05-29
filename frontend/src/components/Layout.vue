<template>
  <el-container style="height: 100vh">
    <el-aside :width="isCollapse ? '64px' : '220px'" style="transition: width .3s; background: #304156">
      <div style="height: 60px; display: flex; align-items: center; justify-content: center; color: #fff; font-size: 18px; font-weight: bold; white-space: nowrap; overflow: hidden">
        <el-icon style="margin-right: 6px"><Monitor /></el-icon>
        <span v-show="!isCollapse">AiOps</span>
      </div>
      <el-menu
        :default-active="$route.path"
        background-color="#304156"
        text-color="#bfcbd9"
        active-text-color="#409EFF"
        :collapse="isCollapse"
        router
      >
        <el-menu-item index="/">
          <el-icon><Odometer /></el-icon>
          <span>仪表盘</span>
        </el-menu-item>

        <el-sub-menu index="cmdb">
          <template #title>
            <el-icon><Monitor /></el-icon>
            <span>服务器管理</span>
          </template>
          <el-menu-item index="/servers">主机列表</el-menu-item>
          <el-menu-item index="/ssl">SSL 证书监控</el-menu-item>
        </el-sub-menu>

        <el-sub-menu index="script-center">
          <template #title>
            <el-icon><DocumentCopy /></el-icon>
            <span>脚本中心</span>
          </template>
          <el-menu-item index="/scripts">脚本库</el-menu-item>
        </el-sub-menu>

        <el-sub-menu v-if="auth.isAdmin" index="system">
          <template #title>
            <el-icon><Setting /></el-icon>
            <span>系统设置</span>
          </template>
          <el-menu-item index="/users">用户管理</el-menu-item>
          <el-menu-item index="/roles">角色管理</el-menu-item>
          <el-menu-item index="/settings">系统参数</el-menu-item>
        </el-sub-menu>
      </el-menu>
    </el-aside>

    <el-container>
      <el-header style="display: flex; align-items: center; justify-content: space-between; border-bottom: 1px solid #e6e6e6; background: #fff">
        <el-icon style="cursor: pointer; font-size: 20px" @click="isCollapse = !isCollapse"><Fold /></el-icon>
        <el-dropdown @command="handleCommand">
          <span style="cursor: pointer; display: flex; align-items: center; gap: 6px">
            <el-icon><UserFilled /></el-icon>
            {{ auth.user?.username }}
            <el-tag v-if="auth.isAdmin" type="danger" size="small">ADMIN</el-tag>
          </span>
          <template #dropdown>
            <el-dropdown-menu>
              <el-dropdown-item command="password">修改密码</el-dropdown-item>
              <el-dropdown-item command="logout" divided>退出登录</el-dropdown-item>
            </el-dropdown-menu>
          </template>
        </el-dropdown>
      </el-header>

      <el-main style="background: #f0f2f5; overflow-y: auto">
        <router-view />
      </el-main>
    </el-container>
  </el-container>

  <el-dialog v-model="showPwdDialog" title="修改密码" width="400px">
    <el-form :model="pwdForm" label-width="80px">
      <el-form-item label="旧密码"><el-input v-model="pwdForm.old_password" type="password" /></el-form-item>
      <el-form-item label="新密码"><el-input v-model="pwdForm.new_password" type="password" /></el-form-item>
    </el-form>
    <template #footer>
      <el-button @click="showPwdDialog = false">取消</el-button>
      <el-button type="primary" @click="changePassword">确定</el-button>
    </template>
  </el-dialog>
</template>

<script setup>
import { ref } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import { useAuthStore } from '../stores/auth'
import api from '../api'

const auth = useAuthStore()
const router = useRouter()
const isCollapse = ref(false)
const showPwdDialog = ref(false)
const pwdForm = ref({ old_password: '', new_password: '' })

async function handleCommand(cmd) {
  if (cmd === 'logout') {
    await auth.logout()
    router.push('/login')
  } else if (cmd === 'password') {
    pwdForm.value = { old_password: '', new_password: '' }
    showPwdDialog.value = true
  }
}

async function changePassword() {
  try {
    await api.post('/auth/change-password', pwdForm.value)
    ElMessage.success('密码修改成功')
    showPwdDialog.value = false
  } catch { /* handled by interceptor */ }
}
</script>
