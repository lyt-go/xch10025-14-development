<template>
  <section class="page route-detail" data-testid="route-detail">
    <header class="page-head">
      <div>
        <h2>迁徙路线详情</h2>
        <p class="page-desc">
          按实际通过的点继续绘制路线，并给下一班安排对应路段复测。冲突坐标未核实前不进入候选路线。
        </p>
      </div>
      <div class="page-actions">
        <RouterLink class="btn ghost" to="/migration_track" data-testid="back-to-list">返回迁徙路线列表</RouterLink>
        <button class="btn" type="button" data-testid="reload-detail" @click="reload">刷新</button>
      </div>
    </header>

    <p v-if="errorMessage" class="error-text" role="alert" data-testid="detail-error">{{ errorMessage }}</p>
    <p v-if="notice" class="notice-text" role="status" data-testid="detail-notice">{{ notice }}</p>
    <p v-if="loading" class="loading" role="status">正在读取路线详情…</p>

    <template v-if="detail">
      <article class="route-card">
        <div class="route-title">
          <h3>{{ routeField('追踪个体') }} · {{ routeField('起点区域') }} → {{ routeField('终点区域') }}</h3>
          <span class="status-badge" :class="`status-${routeField('status')}`">{{ routeField('status') }}</span>
        </div>
        <dl class="route-meta">
          <div><dt>途经区域</dt><dd>{{ routeField('途经区域') }}</dd></div>
          <div><dt>记录时段</dt><dd>{{ routeField('记录时段') }}</dd></div>
          <div><dt>迁徙距离</dt><dd>{{ routeField('迁徙距离') }}</dd></div>
          <div><dt>记录人</dt><dd>{{ routeField('记录人') }}</dd></div>
        </dl>
      </article>

      <!-- 无整组复核时，提供从补传组建立入口 -->
      <article v-if="!detail.整组复核" class="block-card">
        <h3>尚未建立整组复核</h3>
        <p class="review-desc">这条路线还没有把设备补传的定位点整组复核，先到位置记录页选择补传点。</p>
        <RouterLink class="btn primary" to="/location_record" data-testid="goto-location">前往位置记录选择补传点</RouterLink>
      </article>

      <template v-else>
        <!-- 本次确认了什么 / 还有什么不能用 -->
        <div class="summary-grid">
          <article class="summary-card ok" data-testid="confirmed-box">
            <h4>本次确认了什么</h4>
            <ul><li v-for="item in review.本次确认" :key="item">{{ item }}</li></ul>
            <p class="summary-foot" data-testid="review-progress">{{ review.状态说明 }}</p>
          </article>
          <article class="summary-card blocked" data-testid="unusable-box">
            <h4>还有什么不能用</h4>
            <ul v-if="review.不能用.length"><li v-for="item in review.不能用" :key="item">{{ item }}</li></ul>
            <p v-else class="summary-foot ok-foot">没有阻塞项</p>
          </article>
        </div>

        <!-- 路段：能继续绘制哪些 -->
        <article class="block-card" data-testid="segment-board">
          <h3>此时可以继续绘制的路段</h3>
          <div class="segment-grid">
            <div v-for="segment in review.路段" :key="segment.key" class="segment-card"
                 :class="segment.可绘制 ? 'seg-open' : 'seg-closed'"
                 :data-testid="`segment-${segment.key}`">
              <div class="segment-title">
                <strong>{{ segment.段 }}</strong>
                <span class="status-badge" :class="segment.可绘制 ? 'status-可绘制' : 'status-阻塞'">
                  {{ segment.状态 }}
                </span>
              </div>
              <p class="segment-points">点位：{{ segment.点位.join('、') }}</p>
              <p v-if="segment.原因" class="segment-reason">{{ segment.原因 }}</p>
              <p v-if="segment.凭据" class="segment-credential">
                凭据 {{ segment.凭据.凭据编号 }} · {{ segment.凭据.点组 }}
              </p>
              <p class="segment-assign">派工：{{ segment.派工状态 }}</p>
              <div class="segment-actions">
                <button class="btn primary" type="button"
                        :data-testid="`submit-${segment.key}`"
                        :disabled="!segment.可绘制 || busy"
                        @click="submit(segment)">
                  提交{{ segment.段 }}草图
                </button>
                <button class="btn" type="button"
                        :data-testid="`dispatch-${segment.key}`"
                        :disabled="!segment.凭据 || busy || segment.派工状态 === '待领取' || segment.派工状态 === '已领取'"
                        @click="dispatch(segment)">
                  安排下一班复测
                </button>
              </div>
            </div>
          </div>
        </article>

        <!-- 两种负责人选择：先出北坡草图，或本轮暂缓 -->
        <article class="block-card" data-testid="round-choices">
          <h3>本轮怎么处理</h3>
          <p class="review-desc">
            {{ review.processing === '待复核'
              ? '先出北坡草图：下一班可领取北坡复测，河口仍不能绘制或派工。'
              : '本轮已作出选择，如需继续请处理 T5 后按路段提交。' }}
          </p>
          <div class="choice-actions">
            <button class="btn primary" type="button" data-testid="choice-north-sketch"
                    :disabled="busy || !review.北坡.可绘制 || review.processing !== '待复核'"
                    @click="submit(review.北坡)">
              先出北坡草图
            </button>
            <button class="btn" type="button" data-testid="choice-hold"
                    :disabled="busy || review.processing !== '待复核'"
                    @click="hold">
              本轮暂缓派工
            </button>
          </div>
        </article>

        <!-- T5 回看：前后两份坐标与审核状态 -->
        <article class="block-card t5-card" data-testid="t5-board">
          <div class="t5-head">
            <h3>T5 现场前后两份坐标</h3>
            <span class="status-badge" :class="review.T5.状态 === '已核准' ? 'status-已验证' : 'status-待复核'">
              {{ review.T5.状态 }}
            </span>
          </div>
          <p class="review-desc">
            同一时刻 {{ review.T5.冲突时刻 }} 的两份坐标。原 T5 已从本次绘制撤下，只能在历史已验证路线回看。
          </p>
          <div class="t5-grid">
            <div v-for="coord in review.T5.坐标" :key="String(coord.定位记录ID)"
                 class="t5-coord" :class="coord.可用于本次绘制 ? 'coord-ok' : 'coord-blocked'"
                 :data-testid="`t5-coord-${coord.定位记录ID}`">
              <div class="t5-coord-title">
                <strong>{{ coord.来源 }}</strong>
                <span class="status-badge" :class="coord.审核状态 === '已核实' ? 'status-已验证' : 'status-待复核'">
                  {{ coord.审核状态 }}
                </span>
              </div>
              <p>位置 #{{ coord.定位记录ID }} · 批次 {{ coord.批次 }}</p>
              <p>经纬度 {{ coord.经纬度 }} · 海拔 {{ coord.海拔高度 }}</p>
              <p class="evidence">{{ coord.采集依据 }}</p>
              <p class="t5-usage">{{ coord.本次绘制 }}</p>
            </div>
          </div>
          <div v-if="review.T5.状态 === '未核准'" class="t5-actions">
            <button class="btn primary" type="button" data-testid="resolve-t5-corrected"
                    :disabled="busy || !correctedId" @click="resolve(correctedId, '核准更正坐标')">
              核准更正坐标 #{{ correctedId }}
            </button>
            <button class="btn warn" type="button" data-testid="resolve-t5-reject"
                    :disabled="busy || !correctedId" @click="resolve(correctedId, '驳回更正坐标')">
              驳回更正坐标 #{{ correctedId }}
            </button>
            <span class="hint">原坐标 #{{ originalId }} 不能作为本次绘制的候选点，只能回看。</span>
          </div>
          <p v-else class="t5-decision" data-testid="t5-decision">
            {{ review.T5.决策 }} · {{ review.T5.决策人 }} · {{ review.T5.决策时间 }}
            <span v-if="review.T5.决策说明">（{{ review.T5.决策说明 }}）</span>
          </p>
        </article>

        <!-- 本轮凭据与已参与点位 -->
        <article class="block-card" data-testid="credential-board">
          <h3>本次绘制生成的补点使用凭据</h3>
          <p class="review-desc">任何一个已确认过的原始定位，在同一次绘制里只能用一次。</p>
          <table v-if="detail.凭据.length" class="data-table">
            <thead>
              <tr><th>凭据编号</th><th>段</th><th>点组</th><th>定位记录ID</th><th>签发时间</th></tr>
            </thead>
            <tbody>
              <tr v-for="cred in detail.凭据" :key="cred.凭据编号" :data-testid="`credential-${cred.凭据编号}`">
                <td>{{ cred.凭据编号 }}</td>
                <td>{{ cred.段 }}</td>
                <td>{{ cred.点组 }}（{{ cred.点位 }}）</td>
                <td>{{ cred.定位记录ID }}</td>
                <td>{{ cred.签发时间 }}</td>
              </tr>
            </tbody>
          </table>
          <p v-else class="empty-state" data-testid="no-credential">本次尚未生成凭据</p>

          <h4 class="sub-title">已参与本次绘制的点位</h4>
          <table v-if="detail.已参与点位.length" class="data-table">
            <thead>
              <tr><th>点位</th><th>定位记录ID</th><th>凭据编号</th><th>使用时间</th></tr>
            </thead>
            <tbody>
              <tr v-for="use in detail.已参与点位" :key="`${use.凭据编号}-${use.定位记录ID}`"
                  :data-testid="`use-${use.定位记录ID}`">
                <td>{{ use.点位 }}</td>
                <td>#{{ use.定位记录ID }}</td>
                <td>{{ use.凭据编号 }}</td>
                <td>{{ use.使用时间 }}</td>
              </tr>
            </tbody>
          </table>
          <p v-else class="empty-state" data-testid="no-use">还没有点位参与本次绘制</p>
        </article>

        <!-- 派工 -->
        <article class="block-card" data-testid="assignment-board">
          <h3>下一班复测派工</h3>
          <table v-if="assignments.length" class="data-table">
            <thead>
              <tr><th>班次</th><th>段</th><th>点位</th><th>凭据编号</th><th>状态</th><th>领取人</th><th>操作</th></tr>
            </thead>
            <tbody>
              <tr v-for="assignment in assignments" :key="assignment.id" :data-testid="`assignment-${assignment.id}`">
                <td>{{ assignment.班次 }}</td>
                <td>{{ assignment.段 }}</td>
                <td>{{ assignment.点位 }}</td>
                <td>{{ assignment.凭据编号 }}</td>
                <td>{{ assignment.status }}</td>
                <td>{{ assignment.领取 || '—' }}</td>
                <td>
                  <button v-if="assignment.status === '待领取'" class="link" type="button"
                          :data-testid="`claim-${assignment.id}`" :disabled="busy"
                          @click="claim(assignment.id)">
                    下一班领取
                  </button>
                  <span v-else class="no-ref">—</span>
                </td>
              </tr>
            </tbody>
          </table>
          <p v-else class="empty-state" data-testid="no-assignment">还没有下发复测</p>

          <template v-if="review.未下发段落.length">
            <h4 class="sub-title">留在原单、尚未下发的段落</h4>
            <ul class="unassigned-list">
              <li v-for="segment in review.未下发段落" :key="segment.段" :data-testid="`unassigned-${segment.段}`">
                <strong>{{ segment.段 }}</strong>（{{ segment.点位 }}）：{{ segment.原因 }}
              </li>
            </ul>
          </template>
        </article>
      </template>

      <!-- 早前已验证结果：按原凭据显示 -->
      <article class="block-card history-card" data-testid="history-board">
        <h3>早前已验证路线（只读回看）</h3>
        <p class="review-desc">早前已验证的结果保持可查，按原凭据显示；T5 原始坐标也只能在这里回看。</p>
        <div v-for="history in detail.历史已验证路线" :key="String(history.路线.id)" class="history-item"
             :data-testid="`history-${history.路线.id}`">
          <div class="history-title">
            <strong>路线 #{{ history.路线.id }} · {{ history.路线.追踪个体 }}</strong>
            <span class="status-badge status-已验证">{{ history.路线.status }}</span>
          </div>
          <p class="evidence">{{ history.路线.途经区域 }}｜{{ history.路线.记录时段 }}｜{{ history.路线.备注说明 }}</p>
          <table class="data-table">
            <thead><tr><th>凭据编号</th><th>段</th><th>点组</th><th>签发时间</th></tr></thead>
            <tbody>
              <tr v-for="cred in history.凭据" :key="cred.凭据编号">
                <td>{{ cred.凭据编号 }}</td><td>{{ cred.段 }}</td><td>{{ cred.点组 }}</td><td>{{ cred.签发时间 }}</td>
              </tr>
            </tbody>
          </table>
          <p class="history-t5">
            T5 回看：位置 #{{ history.历史T5.定位记录ID }} —— {{ history.历史T5.说明 }}
          </p>
        </div>
        <p v-if="!detail.历史已验证路线.length" class="empty-state">暂无早前已验证路线</p>
      </article>
    </template>
  </section>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { RouterLink } from 'vue-router'

import {
  claimAssignment,
  dispatchSegment,
  holdRound,
  loadRouteDetail,
  resolveT5,
  submitSegment,
  type RouteDetail,
  type SegmentState,
  type SessionState,
} from '@/api/route-drawing'

const props = defineProps<{ routeId: string | number; currentRole?: string }>()

const detail = ref<RouteDetail | null>(null)
const loading = ref(true)
const busy = ref(false)
const errorMessage = ref('')
const notice = ref('')

const review = computed<SessionState>(() => detail.value?.整组复核 as SessionState)
const assignments = computed(() => detail.value?.派工 || [])

// T5 的两份坐标：第一份是早前已核坐标（已撤下），第二份是设备补传的更正坐标。
const originalId = computed(() => review.value?.T5.坐标[0]?.定位记录ID ?? null)
const correctedId = computed(() => review.value?.T5.坐标[1]?.定位记录ID ?? null)

function routeField(field: string): string {
  const route = detail.value?.路线 || {}
  const value = route[field]
  return value === undefined || value === null || value === '' ? '—' : String(value)
}

function actor(): string {
  return props.currentRole || '张凤龙'
}

async function reload() {
  loading.value = true
  errorMessage.value = ''
  try {
    detail.value = await loadRouteDetail(Number(props.routeId))
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '路线详情读取失败'
  } finally {
    loading.value = false
  }
}

async function perform(work: () => Promise<unknown>, success: string) {
  busy.value = true
  errorMessage.value = ''
  notice.value = ''
  try {
    await work()
    notice.value = success
    await reload()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '操作失败'
  } finally {
    busy.value = false
  }
}

async function submit(segment: SegmentState) {
  const sessionId = review.value.session_id
  await perform(
    () => submitSegment(sessionId, segment.key, actor()),
    `${segment.段}草图已提交并生成补点使用凭据`,
  )
}

async function dispatch(segment: SegmentState) {
  const sessionId = review.value.session_id
  await perform(
    () => dispatchSegment(sessionId, segment.key, actor()),
    `${segment.段}复测已安排给下一班`,
  )
}

async function hold() {
  const sessionId = review.value.session_id
  await perform(() => holdRound(sessionId, actor()), '本轮已暂缓：北坡与河口段落保留在原单')
}

async function resolve(locationId: number | null, decision: string) {
  if (locationId === null) {
    errorMessage.value = '未找到T5更正坐标，无法处理'
    return
  }
  const sessionId = review.value.session_id
  const note = decision === '核准更正坐标'
    ? '核准设备补传的更正坐标，原坐标留给历史已验证路线'
    : '更正坐标不可信，需现场复测后重新补传'
  await perform(
    () => resolveT5(sessionId, { actor: actor(), decision, locationId, note }),
    `T5 已处理：${decision}`,
  )
}

async function claim(assignmentId: number) {
  await perform(
    () => claimAssignment(assignmentId, '下一班'),
    '下一班已领取该路段复测',
  )
}

onMounted(reload)
</script>

<style scoped>
.route-card, .block-card {
  background: #fff;
  border: 1px solid var(--border);
  border-radius: 10px;
  padding: 16px;
  margin-bottom: 14px;
}
.route-title { display: flex; justify-content: space-between; align-items: center; gap: 10px; }
.route-title h3 { margin: 0; }
.route-meta { display: flex; flex-wrap: wrap; gap: 18px; margin: 12px 0 0; }
.route-meta dt { font-size: 12px; color: var(--muted); }
.route-meta dd { margin: 2px 0 0; font-size: 13px; }
.summary-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(280px, 1fr)); gap: 14px; margin-bottom: 14px; }
.summary-card { background: #fff; border: 1px solid var(--border); border-radius: 10px; padding: 14px; }
.summary-card.ok { border-top: 3px solid #22c55e; }
.summary-card.blocked { border-top: 3px solid #ef4444; }
.summary-card h4 { margin: 0 0 8px; }
.summary-card ul { margin: 0; padding-left: 18px; font-size: 13px; line-height: 1.7; }
.summary-foot { margin: 10px 0 0; font-size: 12px; color: var(--muted); }
.ok-foot { color: #166534; }
.segment-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(300px, 1fr)); gap: 12px; }
.segment-card { border: 1px solid var(--border); border-radius: 8px; padding: 12px; }
.seg-open { background: #f2fbf4; }
.seg-closed { background: #fff7f7; }
.segment-title { display: flex; justify-content: space-between; align-items: center; gap: 8px; }
.segment-points, .segment-assign { font-size: 12px; color: var(--muted); margin: 6px 0; }
.segment-reason { font-size: 12px; color: #991b1b; line-height: 1.6; }
.segment-credential { font-size: 12px; color: #166534; }
.segment-actions, .choice-actions, .t5-actions { display: flex; gap: 8px; flex-wrap: wrap; margin-top: 10px; }
.btn.warn { border-color: #fecaca; color: #991b1b; }
.t5-head { display: flex; justify-content: space-between; align-items: center; gap: 10px; }
.t5-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(280px, 1fr)); gap: 12px; }
.t5-coord { border: 1px solid var(--border); border-radius: 8px; padding: 12px; }
.coord-ok { background: #f2fbf4; }
.coord-blocked { background: #fff7f7; }
.t5-coord-title { display: flex; justify-content: space-between; gap: 8px; align-items: center; }
.t5-coord p { font-size: 12px; margin: 5px 0; }
.t5-usage { font-weight: 600; }
.t5-decision { font-size: 12px; color: #166534; margin-top: 10px; }
.sub-title { margin: 16px 0 8px; font-size: 13px; color: var(--muted); }
.unassigned-list { font-size: 12px; line-height: 1.7; color: #991b1b; }
.history-item { border-top: 1px dashed var(--border); padding-top: 12px; margin-top: 12px; }
.history-title { display: flex; justify-content: space-between; gap: 10px; }
.history-t5 { font-size: 12px; color: var(--muted); }
.evidence { font-size: 12px; color: var(--muted); line-height: 1.6; }
.notice-text { color: #166534; font-size: 13px; }
.loading { color: var(--muted); }
.status-badge.status-可绘制 { background: #dcfce7; color: #166534; }
.status-badge.status-阻塞 { background: #fee2e2; color: #991b1b; }
</style>
