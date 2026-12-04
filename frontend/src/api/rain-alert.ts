/** 雨量警戒办理流程接口：降雨记录 → 警戒证据 → 预警发布。 */
import { request } from './client'

export type AreaVerdict = {
  地区: string
  阈值: number
  触发值: number
  是否触发: boolean
}

export type RainSegment = {
  记录ID: number
  记录编号: string
  小时时段: string
  原始雨量: number
  采用雨量: number
  窗内: boolean
  跨午夜: boolean
  已被正式更正: boolean
}

export type CorrectionRecord = {
  记录ID: number
  记录编号: string
  关联时段ID: number
  更正性质: string
  更正前雨量: number
  更正后雨量: number
  更正时间: string
  是否参与累计: boolean
  备注说明: string
}

export type DailyExcluded = {
  记录ID: number
  记录编号: string
  记录日期: string
  日累计雨量: number
  是否计入窗内累计: boolean
}

export type RainEvidence = {
  监测站点编号: string
  监测站点: string
  观察窗开始: string
  观察窗结束: string
  跨午夜窗口: boolean
  窗内累计雨量: number
  计量单位: string
  试算雨段: RainSegment[]
  '日累计记录（不计入累计）': DailyExcluded[]
  更正记录: CorrectionRecord[]
  地区判定: AreaVerdict[]
  触发地区: string[]
  未触发地区: string[]
  快照时间?: string
}

export type StationCard = {
  监测站点编号: string
  监测站点: string
  观察窗: string
  跨午夜窗口: boolean
  窗内累计雨量: number
  触发地区: string[]
  未触发地区: string[]
  地区判定: AreaVerdict[]
}

export type StationsResponse = {
  发送时段: string
  站点: StationCard[]
}

export type WarningBundle = {
  预警编号: string
  受理号: string
  状态: string
  发送时段: string
  当前触发地区: string[]
  当前发布地区: string[]
  实际公告: boolean
  实际发布地区: string[]
  迟报核订: string
  雨量证据: RainEvidence
  证据变更记录: { 时间: string; 办理人?: string; 说明: string; [key: string]: unknown }[]
}

export type ShiftSummary = {
  发送时段: string
  实际公告数量: number
  本班实际公告: {
    预警编号: string
    受理号: string
    监测站点: string
    发送时段: string
    实际发布地区: string[]
    发布时间: string
    迟报核订: string
  }[]
  留班续办材料: (WarningBundle & { 观察窗: string; 已剔除地区: string[]; 可下班续办: boolean })[]
}

export type CorrectionForm = {
  监测站点编号: string
  关联时段ID: number
  更正性质: string
  更正后雨量: string
  更正时间?: string
  办理人?: string
  备注说明?: string
}

async function getJson<T>(path: string): Promise<T> {
  const response = await request(path)
  if (!response.ok) throw new Error('雨量警戒数据读取失败')
  return (await response.json()) as T
}

async function postJson<T>(path: string, body: Record<string, unknown>): Promise<T> {
  const response = await request(path, { method: 'POST', body: JSON.stringify(body) })
  const payload = await response.json()
  if (!response.ok) {
    throw new Error(payload?.detail ?? '办理失败，请核对雨量警戒证据')
  }
  return payload as T
}

export function listAlertStations(): Promise<StationsResponse> {
  return getJson('/api/rain-alert/stations')
}

export function getStationDetail(stationCode: string): Promise<RainEvidence & { 阈值配置: Record<string, number> }> {
  return getJson(`/api/rain-alert/stations/${encodeURIComponent(stationCode)}`)
}

export function registerCorrection(form: CorrectionForm) {
  return postJson<{ ok: boolean; message: string; 更正记录: Record<string, unknown>; 刷新的预警: unknown[]; 证据: RainEvidence }>(
    '/api/rain-alert/corrections',
    form as unknown as Record<string, unknown>,
  )
}

export function runAlertCheck(stationCode: string, operator?: string) {
  return postJson<{ ok: boolean; message: string; 证据: RainEvidence; 预警: WarningBundle & Record<string, unknown> }>(
    '/api/rain-alert/check',
    { 监测站点编号: stationCode, 办理人: operator ?? '' },
  )
}

export function getShiftSummary(slot?: string): Promise<ShiftSummary> {
  return getJson(`/api/rain-alert/warnings${slot ? `?slot=${encodeURIComponent(slot)}` : ''}`)
}

export function getWarningDetail(code: string): Promise<WarningBundle> {
  return getJson(`/api/rain-alert/warnings/${encodeURIComponent(code)}`)
}

export function confirmPublish(code: string, operator?: string) {
  return postJson<{ ok: boolean; message: string; entry: Record<string, unknown> }>(
    `/api/rain-alert/warnings/${encodeURIComponent(code)}/publish`,
    { 办理人: operator ?? '' },
  )
}

export function shrinkScope(code: string, removeAreas: string[], operator?: string) {
  return postJson<{ ok: boolean; message: string; entry: Record<string, unknown> }>(
    `/api/rain-alert/warnings/${encodeURIComponent(code)}/shrink`,
    { 剔除地区: removeAreas, 办理人: operator ?? '' },
  )
}

export function verifyLate(code: string, note?: string, operator?: string) {
  return postJson<{ ok: boolean; message: string; entry: Record<string, unknown> }>(
    `/api/rain-alert/warnings/${encodeURIComponent(code)}/late-verify`,
    { 迟报说明: note ?? '', 办理人: operator ?? '' },
  )
}
