import { defineStore } from 'pinia'
import axios from 'axios'
import api from '../api'

const rawApi = axios.create({
  baseURL: '/api',
  withCredentials: true,
  headers: { 'Content-Type': 'application/json' },
})

export const useAuthStore = defineStore('auth', {
  state: () => ({
    user: null,
    checked: false,
  }),
  getters: {
    isLoggedIn: (state) => !!state.user,
    isAdmin: (state) => state.user?.is_superuser ?? false,
  },
  actions: {
    async login(username, password) {
      const { data } = await api.post('/auth/login', { username, password })
      this.user = data.user
      this.checked = true
      return data
    },
    async logout() {
      await api.post('/auth/logout')
      this.user = null
    },
    async fetchUser() {
      if (this.checked) return
      try {
        const { data } = await rawApi.get('/auth/me')
        this.user = data.user
      } catch {
        this.user = null
      }
      this.checked = true
    },
  },
})
