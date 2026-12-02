<template>
  <section class="review-panel" data-testid="location-review-panel">
    <header class="review-head">
      <div>
        <h3>补点整组复核</h3>
        <p class="review-desc">
          同一设备补传的多条定位一次复核。选中任意一点都会按整个补传组展开，冲突坐标未核实前不进入候选路线。
        </p>
      </div>
      <button class="btn" type="button" data-testid="refresh-groups" @click="reload">刷新补传组</button>
    </header>

    <p v-if="errorMessage" class="error-text" role="alert">{{ errorMessage }}</p>
    <p v-if="!loading && groups.length === 0" class="empty-state">暂无设备补传的定位组</p>

    <article v-for="group in groups" :key="group.设备编号 + group.补传组" class="group-card"
             :data-testid="`group-${group.补传组}`">
      <div class="group-top">
        <div>
          <strong>{{ group.设备编号 }}</strong>
          <span class="group-sub">补传组 {{ group.补传组 }} · {{ group.点数 }} 个定位点</span>
        </div>
        <span v-if="group.整组复核" class="status-badge status-待复核">
          {{ group.整组复核.processing }}
        </span>
        <span v-else class="status-badge status-已接收">尚未整组复核</span>
      </div>

      <table class="data-table point-table">
        <thead>
          <tr>
            <th v-if="!group.整组复核" class="sel-col">选择</th>
            <th>点位</th>
            <th>经纬度</th>
            <th>批次</th>
            <th>采集依据</th>
            <th>审核状态</th>
            <th>本次绘制</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="point in group.点位" :key="point.定位记录ID"
              :class="{ 'row-abnormal': point.异常 }"
              :data-testid="`point-${point.点位}-${point.定位记录ID}`">
            <td v-if="!group.整组复核" class="sel-col">
              <input type="checkbox" :value="point.定位记录ID" v-model="selection[group.补传组]"
                     :data-testid="`select-${point.定位记录ID}`" />
            </td>
            <td>{{ point.点位 }}</td>
            <td>{{ point.经纬度 }}</td>
            <td>{{ point.批次 }}</td>
            <td class="evidence">{{ point.采集依据 }}</td>
            <td>
              <span class="status-badge" :class="point.审核状态 === '已核实' ? 'status-已验证' : 'status-待复核'">
                {{ point.审核状态 }}
              </span>
            </td>
            <td>{{ point.本次绘制 }}</td>
          </tr>
        </tbody>
      </table>

      <div class="group-actions">
        <template v-if="group.整组复核">
          <div class="group-segments">
            <span v-for="segment in group.整组复核.路段" :key="segment.段" class="seg-chip"
                  :class="segment.可绘制 ? 'seg-ok' : 'seg-blocked'">
              {{ segment.段 }}：{{ segment.状态 }}
            </span>
            <span class="seg-chip">T5：{{ group.整组复核.T5.状态 }}</span>
          </div>
          <RouterLink class="btn primary" :to="`/migration_track/${group.整组复核.路线记录ID}`"
                      data-testid="open-review">
            打开整组复核与路线详情
          </RouterLink>
        </template>
        <template v-else>
          <span class="hint">已选 {{ (selection[group.补传组] || []).length }} 个定位点；复核仍会覆盖整组</span>
          <button class="btn primary" type="button" data-testid="start-review"
                  :disabled="starting || !(selection[group.补传组] || []).length"
                  @click="start(group)">
            {{ starting ? '建立中…' : '开始整组复核' }}
          </button>
        </template>
      </div>
    </article>
  </section>
</template>

<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { RouterLink } from 'vue-router'

import { loadRouteGroups, startReview, type RouteGroup } from '@/api/route-drawing'

const props = defineProps<{ actor?: string }>()

const groups = ref<RouteGroup[]>([])
const loading = ref(true)
const starting = ref(false)
const errorMessage = ref('')
const selection = ref<Record<string, number[]>>({})

function defaultSelection(group: RouteGroup): number[] {
  // 先选前四个点，和后端“选中四点仍按整组复核”的入口保持一致。
  return group.点位.slice(0, 4).map((point) => point.定位记录ID)
}

async function reload() {
  loading.value = true
  errorMessage.value = ''
  try {
    groups.value = await loadRouteGroups()
    for (const group of groups.value) {
      if (!selection.value[group.补传组]) {
        selection.value[group.补传组] = defaultSelection(group)
      }
    }
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '补传组读取失败'
  } finally {
    loading.value = false
  }
}

async function start(group: RouteGroup) {
  starting.value = true
  errorMessage.value = ''
  try {
    await startReview({
      routeId: group.路线记录ID ? Number(group.路线记录ID) : undefined,
      pointIds: selection.value[group.补传组] || [],
      actor: props.actor || '张凤龙',
    })
    await reload()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '整组复核建立失败'
  } finally {
    starting.value = false
  }
}

onMounted(reload)
</script>

<style scoped>
.review-panel { margin: 18px 0; }
.review-head { display: flex; justify-content: space-between; gap: 12px; align-items: flex-start; }
.review-head h3 { margin: 0 0 4px; }
.review-desc { color: var(--muted); font-size: 13px; margin: 0 0 12px; max-width: 72ch; }
.group-card {
  background: #fff;
  border: 1px solid var(--border);
  border-radius: 10px;
  padding: 14px;
  margin-bottom: 14px;
}
.group-top { display: flex; justify-content: space-between; align-items: center; gap: 10px; margin-bottom: 10px; }
.group-sub { color: var(--muted); font-size: 12px; margin-left: 10px; }
.point-table th, .point-table td { font-size: 12px; }
.evidence { max-width: 260px; line-height: 1.5; }
.sel-col { width: 52px; }
.group-actions { display: flex; justify-content: space-between; align-items: center; gap: 12px; margin-top: 12px; flex-wrap: wrap; }
.group-segments { display: flex; flex-wrap: wrap; gap: 8px; }
.seg-chip { font-size: 12px; padding: 3px 9px; border-radius: 999px; background: #f1f5f9; color: #334155; }
.seg-ok { background: #dcfce7; color: #166534; }
.seg-blocked { background: #fee2e2; color: #991b1b; }
.hint { color: var(--muted); font-size: 12px; }
.empty-state { color: var(--muted); }
</style>
