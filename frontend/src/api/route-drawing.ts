/** 补点整组复核与路线绘制接口；与工作台的通用资源接口分开维护。 */
import { request } from './client'

export type PointView = {
  '定位记录ID': number
  点位: string
  设备编号: string
  补传组: string
  批次: string
  经纬度: string
  海拔高度: string
  采集依据: string
  审核状态: string
  本次绘制: string
  状态: string
  异常: boolean
}

export type SegmentState = {
  段: string
  key: 'north' | 'estuary'
  点位: string[]
  候选定位记录ID: number[]
  候选点位: PointView[]
  状态: string
  可绘制: boolean
  原因: string
  凭据: Credential | null
  派工: Assignment | null
  派工状态: string
}

export type Credential = {
  凭据编号: string
  段: string
  点组: string
  点位: string
  定位记录ID: string
  签发时间: string
  用途: string
  说明: string
}

export type Assignment = {
  id: number
  班次: string
  测绘对象: string
  段: string
  点位: string
  凭据编号: string
  路线记录ID: string
  绘制单ID: number
  下发时间: string
  领取: string
  status: string
  说明: string
}

export type PointUse = {
  定位记录ID: string
  点位: string
  凭据编号: string
  使用时间: string
  说明: string
}

export type Unassigned = {
  段: string
  点位: string
  原因: string
  下发: string
  status: string
}

export type T5Coordinate = {
  定位记录ID: number | null
  点位: string
  来源: string
  批次: string
  经纬度: string
  海拔高度: string
  采集依据: string
  审核状态: string
  本次绘制: string
  可用于本次绘制: boolean
}

export type T5State = {
  点位: string
  冲突时刻: string
  状态: string
  决策: string
  决策人: string
  决策时间: string
  决策说明: string
  本次采用定位记录ID: number | null
  坐标: T5Coordinate[]
}

export type SessionState = {
  session_id: number
  路线记录ID: string
  绘制人: string
  processing: string
  状态说明: string
  点位: PointView[]
  本次确认: string[]
  不能用: string[]
  可用点位: string[]
  不可用点位: string[]
  T5: T5State
  路段: SegmentState[]
  北坡: SegmentState
  河口支段: SegmentState
  凭据: Credential[]
  已参与点位: PointUse[]
  派工: Assignment[]
  未下发段落: Unassigned[]
  本次派工?: Assignment
}

export type RouteGroup = {
  设备编号: string
  补传组: string
  点数: number
  点位: PointView[]
  整组复核: SessionState | null
  整组复核ID: number | null
  绘制人: string
  路线记录ID: string
}

export type HistoricalRoute = {
  路线: Record<string, unknown>
  凭据: Credential[]
  已参与点位: PointUse[]
  历史T5: { 定位记录ID: number; 点位: string; 说明: string }
}

export type RouteDetail = {
  路线: Record<string, unknown>
  整组复核: SessionState | null
  整组复核ID: number | null
  凭据: Credential[]
  已参与点位: PointUse[]
  派工: Assignment[]
  未下发段落: Unassigned[]
  历史已验证路线: HistoricalRoute[]
}

async function readJson<T>(response: Response): Promise<T> {
  if (!response.ok) {
    const payload = (await response.json().catch(() => null)) as { detail?: string } | null
    throw new Error(payload?.detail || `接口返回 ${response.status}，未更新`)
  }
  return (await response.json()) as T
}

export async function loadRouteGroups(): Promise<RouteGroup[]> {
  const response = await request('/api/route-groups')
  const payload = await readJson<{ groups: RouteGroup[] }>(response)
  return payload.groups
}

export async function loadRouteDetail(routeId: number): Promise<RouteDetail> {
  const response = await request(`/api/routes/${routeId}/detail`)
  return readJson<RouteDetail>(response)
}

export async function startReview(payload: {
  routeId?: number
  pointIds: number[]
  actor: string
}): Promise<SessionState> {
  const response = await request('/api/route-sessions', {
    method: 'POST',
    body: JSON.stringify({
      route_id: payload.routeId,
      point_ids: payload.pointIds,
      actor: payload.actor,
    }),
  })
  const result = await readJson<{ entry: SessionState }>(response)
  return result.entry
}

export async function submitSegment(
  sessionId: number,
  segment: 'north' | 'estuary',
  actor: string,
): Promise<SessionState> {
  const response = await request(`/api/route-sessions/${sessionId}/segments/${segment}/submit`, {
    method: 'POST',
    body: JSON.stringify({ actor, dispatch: true }),
  })
  const result = await readJson<{ entry: SessionState }>(response)
  return result.entry
}

export async function dispatchSegment(
  sessionId: number,
  segment: 'north' | 'estuary',
  actor: string,
): Promise<SessionState> {
  const response = await request(`/api/route-sessions/${sessionId}/segments/${segment}/dispatch`, {
    method: 'POST',
    body: JSON.stringify({ actor }),
  })
  const result = await readJson<{ session: SessionState }>(response)
  return result.session
}

export async function holdRound(sessionId: number, actor: string): Promise<SessionState> {
  const response = await request(`/api/route-sessions/${sessionId}/hold`, {
    method: 'POST',
    body: JSON.stringify({ actor }),
  })
  const result = await readJson<{ entry: SessionState }>(response)
  return result.entry
}

export async function resolveT5(
  sessionId: number,
  payload: { actor: string; decision: string; locationId: number | null; note?: string },
): Promise<SessionState> {
  const response = await request(`/api/route-sessions/${sessionId}/t5`, {
    method: 'POST',
    body: JSON.stringify({
      actor: payload.actor,
      decision: payload.decision,
      location_id: payload.locationId,
      note: payload.note ?? '',
    }),
  })
  const result = await readJson<{ entry: SessionState }>(response)
  return result.entry
}

export async function loadAssignments(): Promise<Assignment[]> {
  const response = await request('/api/assignments')
  const payload = await readJson<{ assignments: Assignment[] }>(response)
  return payload.assignments
}

export async function claimAssignment(assignmentId: number, claimer: string): Promise<Assignment> {
  const response = await request(`/api/assignments/${assignmentId}/claim`, {
    method: 'POST',
    body: JSON.stringify({ claimer }),
  })
  const payload = await readJson<{ entry: Assignment }>(response)
  return payload.entry
}
