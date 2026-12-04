<template>
  <section class="page rain-alert" data-testid="rain-alert-page">
    <header class="page-head">
      <div>
        <h2>雨量警戒办理</h2>
        <p class="page-desc">
          按站点核对警戒阈值：累计只取同站落在观察窗内的小时雨量，跨日当天的日累计不再加一遍；
          同站同时段的更正不产生第二笔雨量，正式更正覆盖采用值，警戒证据移送预警发布。
        </p>
      </div>
      <div class="page-actions">
        <button class="btn" type="button" data-testid="reload" @click="reload">刷新办理台</button>
      </div>
    </header>

    <div class="stat-row">
      <article class="stat-card">
        <span class="stat-label">警戒站点</span>
        <strong class="stat-value">{{ stations.length }}</strong>
      </article>
      <article class="stat-card">
        <span class="stat-label">当前触发地区</span>
        <strong class="stat-value">{{ triggeredAreaCount }}</strong>
      </article>
      <article class="stat-card">
        <span class="stat-label">本班实际公告</span>
        <strong class="stat-value">{{ summary?.实际公告数量 ?? 0 }}</strong>
      </article>
      <article class="stat-card">
        <span class="stat-label">留班续办材料</span>
        <strong class="stat-value">{{ summary?.留班续办材料.length ?? 0 }}</strong>
      </article>
      <article class="stat-card">
        <span class="stat-label">当前发送时段</span>
        <strong class="stat-value slot-value">{{ slot }}</strong>
      </article>
    </div>

    <p v-if="message" :class="['flash', message.type]" data-testid="flash" role="status">
      {{ message.text }}
    </p>

    <h3 class="section-title">一、按站点核对警戒阈值</h3>
    <div class="station-grid">
      <article v-for="card in stations" :key="card.监测站点编号" class="station-card" :data-testid="`station-${card.监测站点编号}`">
        <div class="station-head">
          <div>
            <strong>{{ card.监测站点 }}（{{ card.监测站点编号 }}）</strong>
            <span v-if="card.跨午夜窗口" class="badge badge-warn">跨午夜窗口</span>
          </div>
          <span class="window-text">{{ card.观察窗 }}</span>
        </div>
        <div class="cumulative">
          窗内累计雨量：<strong>{{ card.窗内累计雨量 }}mm</strong>
          <span class="muted">（日累计不重复计入）</span>
        </div>
        <ul class="area-list">
          <li v-for="verdict in card.地区判定" :key="verdict.地区" :class="verdict.是否触发 ? 'area-on' : 'area-off'">
            <span>{{ verdict.地区 }}</span>
            <span class="area-line">阈值 {{ verdict.阈值 }}mm / 试算 {{ verdict.触发值 }}mm</span>
            <span :class="['badge', verdict.是否触发 ? 'badge-on' : 'badge-off']">
              {{ verdict.是否触发 ? '达到阈值' : '低于阈值' }}
            </span>
          </li>
        </ul>
        <div class="row-actions">
          <button class="link" type="button" :data-testid="`detail-${card.监测站点编号}`" @click="openDetail(card.监测站点编号)">
            时段详情/更正
          </button>
          <button class="link" type="button" :data-testid="`check-${card.监测站点编号}`" @click="doCheck(card.监测站点编号)">
            核对阈值并送警
          </button>
        </div>
      </article>
    </div>

    <h3 class="section-title">二、预警发布：公告申请、缩区与回查</h3>
    <div class="table-scroll">
      <table class="data-table" data-testid="warning-table">
        <thead>
          <tr>
            <th>预警编号</th>
            <th>受理号</th>
            <th>站点</th>
            <th>状态</th>
            <th>当前触发地区</th>
            <th>拟发布地区</th>
            <th>实际发送</th>
            <th>迟报核订</th>
            <th>办理动作</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="item in warningRows" :key="item.预警编号" :data-testid="`warning-${item.预警编号}`">
            <td>{{ item.预警编号 }}</td>
            <td>{{ item.受理号 }}</td>
            <td>{{ item.监测站点 }}</td>
            <td>{{ item.状态 }}</td>
            <td>{{ item.当前触发地区.join('、') || '—' }}</td>
            <td>{{ item.当前发布地区.join('、') || '—' }}</td>
            <td>
              <template v-if="item.实际公告">{{ item.实际发布地区.join('、') }}</template>
              <span v-else class="muted">未发送</span>
            </td>
            <td>{{ item.迟报核订 }}</td>
            <td class="row-actions">
              <button v-if="!item.实际公告" class="link" type="button" @click="doPublish(item.预警编号)">
                确认发布
              </button>
              <button v-if="!item.实际公告" class="link" type="button" @click="openShrink(item)">
                缩减地区
              </button>
              <button class="link" type="button" @click="doLate(item.预警编号)">迟报核订</button>
              <button class="link" type="button" @click="openWarning(item.预警编号)">回查警次</button>
            </td>
          </tr>
        </tbody>
      </table>
    </div>

    <p class="rule-note">
      同一发送时段只允许一份实际公告；低于阈值的地区不能继续发送，已受理未发布警次可凭原受理号缩减为只发保留地区，原编号与材料留班可办。
    </p>

    <!-- 站点时段详情 + 更正办理 -->
    <div v-if="detail" class="modal-backdrop" data-testid="station-modal" @click.self="detail = null">
      <div class="modal wide-modal">
        <div class="modal-head">
          <h3>{{ detail.监测站点 }}（{{ detail.监测站点编号 }}）时段详情</h3>
          <button class="btn ghost" type="button" @click="detail = null">关闭</button>
        </div>
        <p class="window-text">
          观察窗 {{ detail.观察窗开始 }} ~ {{ detail.观察窗结束 }}
          <span v-if="detail.跨午夜窗口" class="badge badge-warn">跨午夜</span>
          ｜窗内累计 <strong>{{ detail.窗内累计雨量 }}mm</strong>
        </p>

        <h4>试算雨段（仅窗内小时雨量计入累计）</h4>
        <div class="table-scroll">
          <table class="data-table">
            <thead>
              <tr>
                <th>记录编号</th><th>小时时段</th><th>原始雨量</th><th>采用雨量</th>
                <th>窗内</th><th>跨午夜</th><th>正式更正</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="seg in detail.试算雨段" :key="seg.记录ID" :data-testid="`seg-${seg.记录编号}`">
                <td>{{ seg.记录编号 }}</td>
                <td>{{ seg.小时时段 }}</td>
                <td>{{ seg.原始雨量 }}mm</td>
                <td :class="{ 'value-changed': seg.采用雨量 !== seg.原始雨量 }">{{ seg.采用雨量 }}mm</td>
                <td>{{ seg.窗内 ? '是' : '否' }}</td>
                <td>
                  <span v-if="seg.跨午夜" class="badge badge-warn">跨午夜</span>
                  <span v-else>—</span>
                </td>
                <td>{{ seg.已被正式更正 ? '已覆盖' : '—' }}</td>
              </tr>
            </tbody>
          </table>
        </div>

        <h4>跨日计量核对</h4>
        <ul class="plain-list">
          <li v-for="daily in detail['日累计记录（不计入累计）']" :key="daily.记录ID">
            {{ daily.记录日期 }} 日累计 {{ daily.日累计雨量 }}mm ——
            <span class="badge badge-off">不计入窗内累计，避免跨日再加一遍</span>
          </li>
          <li v-if="!detail['日累计记录（不计入累计）'].length" class="muted">无日累计记录</li>
        </ul>

        <h4>更正记录（同站同时段，非正式更正不参与试算）</h4>
        <div class="table-scroll">
          <table class="data-table">
            <thead>
              <tr><th>记录编号</th><th>性质</th><th>更正前</th><th>更正后</th><th>时间</th><th>是否参与累计</th></tr>
            </thead>
            <tbody>
              <tr v-for="corr in detail.更正记录" :key="corr.记录ID">
                <td>{{ corr.记录编号 }}</td>
                <td>
                  <span :class="['badge', corr.更正性质 === '正式更正' ? 'badge-on' : 'badge-off']">{{ corr.更正性质 }}</span>
                </td>
                <td>{{ corr.更正前雨量 }}mm</td>
                <td>{{ corr.更正后雨量 }}mm</td>
                <td>{{ corr.更正时间 }}</td>
                <td>{{ corr.是否参与累计 ? '覆盖采用值' : '仅留痕' }}</td>
              </tr>
              <tr v-if="!detail.更正记录.length"><td colspan="6" class="empty-state">暂无更正</td></tr>
            </tbody>
          </table>
        </div>

        <h4>办理雨量更正</h4>
        <form class="correction-form" @submit.prevent="submitCorrection">
          <label>
            <span>更正时段</span>
            <select v-model="correctionForm.关联时段ID" required data-testid="correction-slot">
              <option v-for="seg in hourlySlots" :key="seg.记录ID" :value="seg.记录ID">
                {{ seg.记录编号 }}｜{{ seg.小时时段 }}｜当前采用 {{ seg.采用雨量 }}mm
              </option>
            </select>
          </label>
          <label>
            <span>更正性质</span>
            <select v-model="correctionForm.更正性质" required>
              <option value="正式更正">正式更正（覆盖采用值）</option>
              <option value="非正式更正">非正式更正（仅留痕）</option>
            </select>
          </label>
          <label>
            <span>更正后雨量(mm)</span>
            <input v-model="correctionForm.更正后雨量" required pattern="\\d+(\\.\\d+)?" data-testid="correction-value" />
          </label>
          <label>
            <span>更正时间</span>
            <input v-model="correctionForm.更正时间" placeholder="2026-12-04 07:30" />
          </label>
          <label class="full-line">
            <span>办理人 / 备注</span>
            <div class="inline-fields">
              <input v-model="correctionForm.办理人" placeholder="办理人" />
              <input v-model="correctionForm.备注说明" placeholder="备注说明" />
            </div>
          </label>
          <div class="page-actions">
            <button class="btn primary" type="submit" data-testid="submit-correction" :disabled="busy">
              {{ busy ? '提交中…' : '提交更正' }}
            </button>
          </div>
        </form>
      </div>
    </div>

    <!-- 缩减地区 -->
    <div v-if="shrinkTarget" class="modal-backdrop" data-testid="shrink-modal" @click.self="shrinkTarget = null">
      <form class="modal" @submit.prevent="submitShrink">
        <h3>缩减 {{ shrinkTarget.预警编号 }} 发布地区</h3>
        <p class="muted">受理号 {{ shrinkTarget.受理号 }}，勾选要剔除的地区（低于阈值的地区不得继续发送）。</p>
        <label v-for="area in shrinkTarget.当前发布地区" :key="area" class="check-line">
          <input type="checkbox" :value="area" v-model="shrinkSelection" />
          <span>{{ area }}</span>
        </label>
        <div class="page-actions">
          <button class="btn" type="button" @click="shrinkTarget = null">取消</button>
          <button class="btn primary" type="submit" data-testid="submit-shrink" :disabled="busy">确认缩减</button>
        </div>
      </form>
    </div>

    <!-- 警次回查 -->
    <div v-if="warningDetail" class="modal-backdrop" data-testid="warning-modal" @click.self="warningDetail = null">
      <div class="modal wide-modal">
        <div class="modal-head">
          <h3>警次回查 {{ warningDetail.预警编号 }}</h3>
          <button class="btn ghost" type="button" @click="warningDetail = null">关闭</button>
        </div>
        <dl class="detail-grid">
          <dt>受理号</dt><dd>{{ warningDetail.受理号 }}</dd>
          <dt>状态</dt><dd>{{ warningDetail.状态 }}</dd>
          <dt>发送时段</dt><dd>{{ warningDetail.发送时段 }}</dd>
          <dt>实际公告</dt><dd>{{ warningDetail.实际公告 ? `已发：${warningDetail.实际发布地区.join('、')}` : '尚未发送' }}</dd>
          <dt>迟报核订</dt><dd>{{ warningDetail.迟报核订 }}</dd>
          <dt>窗内累计</dt><dd>{{ warningDetail.雨量证据.窗内累计雨量 }}mm</dd>
        </dl>

        <h4>关联试算雨段与采用记录</h4>
        <div class="table-scroll">
          <table class="data-table">
            <thead>
              <tr><th>记录编号</th><th>时段</th><th>原始</th><th>采用</th><th>跨午夜</th><th>正式更正</th></tr>
            </thead>
            <tbody>
              <tr v-for="seg in warningDetail.雨量证据.试算雨段" :key="seg.记录ID">
                <td>{{ seg.记录编号 }}</td>
                <td>{{ seg.小时时段 }}</td>
                <td>{{ seg.原始雨量 }}mm</td>
                <td :class="{ 'value-changed': seg.采用雨量 !== seg.原始雨量 }">{{ seg.采用雨量 }}mm</td>
                <td>{{ seg.跨午夜 ? '是' : '—' }}</td>
                <td>{{ seg.已被正式更正 ? '已覆盖' : '—' }}</td>
              </tr>
            </tbody>
          </table>
        </div>

        <h4>地区触发值核对</h4>
        <ul class="area-list compact">
          <li v-for="verdict in warningDetail.雨量证据.地区判定" :key="verdict.地区" :class="verdict.是否触发 ? 'area-on' : 'area-off'">
            <span>{{ verdict.地区 }}</span>
            <span class="area-line">阈值 {{ verdict.阈值 }}mm / 触发值 {{ verdict.触发值 }}mm</span>
            <span :class="['badge', verdict.是否触发 ? 'badge-on' : 'badge-off']">
              {{ verdict.是否触发 ? '触发' : '未触发' }}
            </span>
          </li>
        </ul>

        <h4>证据变更留痕</h4>
        <ol class="plain-list">
          <li v-for="(log, index) in warningDetail.证据变更记录" :key="index">
            {{ log.时间 }}｜{{ log.说明 }}
          </li>
        </ol>
      </div>
    </div>

    <footer class="page-foot">
      <span>发送时段 {{ slot }}｜雨量警戒证据经预警发布确认后落库，可按原编号回查</span>
      <span v-if="message" :class="['error-text', { 'ok-text': message.type === 'success' }]">{{ message.text }}</span>
    </footer>
  </section>
</template>

<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue'

import {
  confirmPublish,
  getShiftSummary,
  getStationDetail,
  getWarningDetail,
  listAlertStations,
  registerCorrection,
  runAlertCheck,
  shrinkScope,
  verifyLate,
} from '@/api/rain-alert'
import type {
  RainEvidence,
  ShiftSummary,
  StationCard,
  WarningBundle,
} from '@/api/rain-alert'

type StationDetail = Awaited<ReturnType<typeof getStationDetail>>
type Flash = { type: 'success' | 'error'; text: string }

const stations = ref<StationCard[]>([])
const summary = ref<ShiftSummary | null>(null)
const slot = ref('')
const detail = ref<StationDetail | null>(null)
const warningDetail = ref<WarningBundle | null>(null)
const shrinkTarget = ref<WarningBundle | null>(null)
const shrinkSelection = ref<string[]>([])
const message = ref<Flash | null>(null)
const busy = ref(false)

const correctionForm = reactive({
  监测站点编号: '',
  关联时段ID: 0,
  更正性质: '正式更正',
  更正后雨量: '',
  更正时间: '',
  办理人: '',
  备注说明: '',
})

const triggeredAreaCount = computed(() =>
  stations.value.reduce((total, card) => total + card.触发地区.length, 0),
)

const hourlySlots = computed(() => (detail.value ? detail.value.试算雨段 : []))

const warningRows = computed(() => {
  if (!summary.value) return []
  const published = summary.value.本班实际公告.map((item) => ({
    预警编号: item.预警编号,
    受理号: item.受理号,
    监测站点: item.监测站点,
    状态: '已发布',
    当前触发地区: item.实际发布地区,
    当前发布地区: item.实际发布地区,
    实际公告: true,
    实际发布地区: item.实际发布地区,
    迟报核订: item.迟报核订,
  }))
  const carried = summary.value.留班续办材料.map((item) => ({
    预警编号: item.预警编号,
    受理号: item.受理号,
    监测站点: item.雨量证据.监测站点,
    状态: item.状态,
    当前触发地区: item.当前触发地区,
    当前发布地区: item.当前发布地区,
    实际公告: false,
    实际发布地区: [] as string[],
    迟报核订: item.迟报核订,
  }))
  return [...published, ...carried]
})

function flash(type: Flash['type'], text: string) {
  message.value = { type, text }
}

async function reload() {
  try {
    const [stationData, shiftData] = await Promise.all([listAlertStations(), getShiftSummary()])
    stations.value = stationData.站点
    slot.value = stationData.发送时段
    summary.value = shiftData
  } catch (error) {
    flash('error', error instanceof Error ? error.message : '办理台数据读取失败')
  }
}

async function openDetail(stationCode: string) {
  try {
    detail.value = await getStationDetail(stationCode)
    correctionForm.监测站点编号 = stationCode
    const firstSlot = detail.value.试算雨段[0]
    correctionForm.关联时段ID = firstSlot ? firstSlot.记录ID : 0
    correctionForm.更正后雨量 = ''
    correctionForm.更正时间 = ''
    correctionForm.备注说明 = ''
  } catch (error) {
    flash('error', error instanceof Error ? error.message : '时段详情读取失败')
  }
}

async function submitCorrection() {
  busy.value = true
  try {
    const result = await registerCorrection({ ...correctionForm })
    flash('success', result.message)
    await reload()
    detail.value = await getStationDetail(correctionForm.监测站点编号)
  } catch (error) {
    flash('error', error instanceof Error ? error.message : '更正办理失败')
  } finally {
    busy.value = false
  }
}

async function doCheck(stationCode: string) {
  try {
    const result = await runAlertCheck(stationCode)
    flash('success', result.message)
    await reload()
  } catch (error) {
    flash('error', error instanceof Error ? error.message : '阈值核对失败')
  }
}

async function doPublish(code: string) {
  try {
    const result = await confirmPublish(code)
    flash('success', result.message)
    await reload()
  } catch (error) {
    flash('error', error instanceof Error ? error.message : '确认发布失败')
  }
}

function openShrink(item: { 预警编号: string }) {
  const target = summary.value?.留班续办材料.find((row) => row.预警编号 === item.预警编号)
  if (!target) {
    flash('error', '只有已受理未发送的警次可以缩减地区')
    return
  }
  shrinkTarget.value = target
  shrinkSelection.value = []
}

async function submitShrink() {
  if (!shrinkTarget.value) return
  if (!shrinkSelection.value.length) {
    flash('error', '请勾选至少一个要剔除的地区')
    return
  }
  busy.value = true
  try {
    const result = await shrinkScope(shrinkTarget.value.预警编号, shrinkSelection.value)
    flash('success', result.message)
    shrinkTarget.value = null
    await reload()
  } catch (error) {
    flash('error', error instanceof Error ? error.message : '缩减地区失败')
  } finally {
    busy.value = false
  }
}

async function doLate(code: string) {
  try {
    const result = await verifyLate(code)
    flash('success', result.message)
    await reload()
    if (warningDetail.value?.预警编号 === code) {
      warningDetail.value = await getWarningDetail(code)
    }
  } catch (error) {
    flash('error', error instanceof Error ? error.message : '迟报核订失败')
  }
}

async function openWarning(code: string) {
  try {
    warningDetail.value = await getWarningDetail(code)
  } catch (error) {
    flash('error', error instanceof Error ? error.message : '警次回查失败')
  }
}

onMounted(reload)
</script>
