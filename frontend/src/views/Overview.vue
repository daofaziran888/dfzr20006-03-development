<template>
  <section class="page">
    <header class="page-head">
      <div>
        <h2>运营概览</h2>
        <p class="page-desc">汇总各业务模块的关键指标，先看总量再看异常。</p>
      </div>
    </header>
    <div class="stat-row">
      <article v-for="card in cards" :key="card.label" class="stat-card">
        <span class="stat-label">{{ card.label }}</span>
        <strong class="stat-value">{{ card.value }}</strong>
      </article>
    </div>
    <table class="data-table">
      <thead>
        <tr><th>业务模块</th><th>今日新增</th><th>待处理</th><th>异常量</th></tr>
      </thead>
      <tbody>
        <tr v-for="row in moduleRows" :key="row.name">
          <td>{{ row.name }}</td>
          <td>{{ row.created }}</td>
          <td>{{ row.pending }}</td>
          <td>{{ row.abnormal }}</td>
        </tr>
      </tbody>
    </table>
  </section>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'

import { fetchJson } from '@/api/client'

type Overview = {
  cards: { label: string; value: number }[]
  modules: { name: string; created: number; pending: number; abnormal: number }[]
}

const cards = ref<Overview['cards']>([])
const moduleRows = ref<Overview['modules']>([])

onMounted(async () => {
  try {
    const payload = await fetchJson<Overview>('/api/overview')
    cards.value = payload.cards
    moduleRows.value = payload.modules
  } catch {
    cards.value = [{"label": "业务模块", "value": 0}, {"label": "今日新增", "value": 0}]
    moduleRows.value = [{"name": "矿山登记", "created": 0, "pending": 0, "abnormal": 0}, {"name": "证照管理", "created": 0, "pending": 0, "abnormal": 0}, {"name": "井巷设计", "created": 0, "pending": 0, "abnormal": 0}, {"name": "通风系统", "created": 0, "pending": 0, "abnormal": 0}, {"name": "通风接续", "created": 0, "pending": 0, "abnormal": 0}, {"name": "瓦斯监测", "created": 0, "pending": 0, "abnormal": 0}, {"name": "巡检计划", "created": 0, "pending": 0, "abnormal": 0}, {"name": "巡检记录", "created": 0, "pending": 0, "abnormal": 0}, {"name": "隐患整改", "created": 0, "pending": 0, "abnormal": 0}, {"name": "整改验收", "created": 0, "pending": 0, "abnormal": 0}, {"name": "应急预案", "created": 0, "pending": 0, "abnormal": 0}, {"name": "演练记录", "created": 0, "pending": 0, "abnormal": 0}, {"name": "设备检测", "created": 0, "pending": 0, "abnormal": 0}, {"name": "班前会管理", "created": 0, "pending": 0, "abnormal": 0}, {"name": "事故上报", "created": 0, "pending": 0, "abnormal": 0}, {"name": "安全培训", "created": 0, "pending": 0, "abnormal": 0}, {"name": "环境影响", "created": 0, "pending": 0, "abnormal": 0}, {"name": "闭坑审查", "created": 0, "pending": 0, "abnormal": 0}, {"name": "物资供应", "created": 0, "pending": 0, "abnormal": 0}]
  }
})
</script>
