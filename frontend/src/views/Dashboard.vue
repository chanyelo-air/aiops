<template>
  <div>
    <el-row :gutter="16" style="margin-bottom: 20px">
      <el-col :span="6">
        <el-card shadow="hover">
          <el-statistic title="CPU 使用率" :value="data.metrics?.cpu ?? 0" suffix="%" />
        </el-card>
      </el-col>
      <el-col :span="6">
        <el-card shadow="hover">
          <el-statistic title="内存使用率" :value="data.metrics?.mem ?? 0" suffix="%" />
        </el-card>
      </el-col>
      <el-col :span="6">
        <el-card shadow="hover">
          <el-statistic title="系统健康度" :value="data.metrics?.health ?? 0" suffix="%" />
        </el-card>
      </el-col>
      <el-col :span="6">
        <el-card shadow="hover">
          <el-statistic title="在线率" :value="data.metrics?.online_rate ?? 0" suffix="%" />
        </el-card>
      </el-col>
    </el-row>

    <el-row :gutter="16" style="margin-bottom: 20px">
      <el-col :span="12">
        <el-card shadow="hover">
          <template #header>系统信息</template>
          <el-descriptions :column="2" border size="small">
            <el-descriptions-item label="主机名">{{ data.sys_info?.hostname }}</el-descriptions-item>
            <el-descriptions-item label="IP">{{ data.sys_info?.ip }}</el-descriptions-item>
            <el-descriptions-item label="操作系统">{{ data.sys_info?.os }}</el-descriptions-item>
            <el-descriptions-item label="CPU">{{ data.sys_info?.cpu_model }}</el-descriptions-item>
            <el-descriptions-item label="负载">{{ data.sys_info?.load }}</el-descriptions-item>
            <el-descriptions-item label="状态">{{ data.sys_info?.uptime }}</el-descriptions-item>
          </el-descriptions>
        </el-card>
      </el-col>
      <el-col :span="12">
        <el-card shadow="hover">
          <template #header>
            <div style="display: flex; justify-content: space-between; align-items: center">
              <span>服务器筛选</span>
              <el-select v-model="selectedServer" placeholder="集群平均" clearable size="small" style="width: 200px" @change="fetchData">
                <el-option v-for="s in data.servers" :key="s.id" :label="`${s.hostname} (${s.ip_address})`" :value="s.id" />
              </el-select>
            </div>
          </template>
          <div style="text-align: center; color: #909399; padding: 20px">
            <p>服务器总数: <strong>{{ data.server_count }}</strong></p>
            <p>运行中: <strong>{{ data.running_count }}</strong></p>
          </div>
        </el-card>
      </el-col>
    </el-row>

    <el-row :gutter="16">
      <el-col :span="12">
        <el-card shadow="hover">
          <template #header>CPU & 内存趋势</template>
          <div ref="cpuChartRef" style="height: 300px"></div>
        </el-card>
      </el-col>
      <el-col :span="12">
        <el-card shadow="hover">
          <template #header>网络流量</template>
          <div ref="netChartRef" style="height: 300px"></div>
        </el-card>
      </el-col>
    </el-row>
  </div>
</template>

<script setup>
import { ref, onMounted, nextTick } from 'vue'
import * as echarts from 'echarts'
import api from '../api'

const data = ref({})
const selectedServer = ref(null)
const cpuChartRef = ref(null)
const netChartRef = ref(null)
let cpuChart, netChart

async function fetchData() {
  const params = selectedServer.value ? { server_id: selectedServer.value } : {}
  const { data: res } = await api.get('/dashboard/', { params })
  data.value = res
  await nextTick()
  renderCharts(res.trend || [])
}

function renderCharts(trend) {
  const labels = trend.map(t => t.created_at)
  const cpu = trend.map(t => t.cpu_usage)
  const mem = trend.map(t => t.mem_usage)
  const netIn = trend.map(t => t.net_in)
  const netOut = trend.map(t => t.net_out)

  if (!cpuChart && cpuChartRef.value) cpuChart = echarts.init(cpuChartRef.value)
  if (!netChart && netChartRef.value) netChart = echarts.init(netChartRef.value)

  cpuChart?.setOption({
    tooltip: { trigger: 'axis' },
    legend: { data: ['CPU', '内存'] },
    xAxis: { type: 'category', data: labels },
    yAxis: { type: 'value', max: 100 },
    series: [
      { name: 'CPU', type: 'line', smooth: true, data: cpu, areaStyle: { opacity: 0.1 } },
      { name: '内存', type: 'line', smooth: true, data: mem, areaStyle: { opacity: 0.1 } },
    ],
  })

  netChart?.setOption({
    tooltip: { trigger: 'axis' },
    legend: { data: ['入站', '出站'] },
    xAxis: { type: 'category', data: labels },
    yAxis: { type: 'value' },
    series: [
      { name: '入站', type: 'line', smooth: true, data: netIn },
      { name: '出站', type: 'line', smooth: true, data: netOut },
    ],
  })
}

onMounted(fetchData)
</script>
