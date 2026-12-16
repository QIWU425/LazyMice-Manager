import axios from 'axios'
import { ElMessage } from 'element-plus'

const api = axios.create({
  baseURL: '/api',
  timeout: 60000,
})

// Share only in-flight lookups. Mutations and account switches always start a fresh read.
const lookups = new Map()
function lookup(url) {
  const key = localStorage.getItem('qiwulab_token') + ':' + url
  if (!lookups.has(key)) {
    const pending = api.get(url).finally(() => {
      if (lookups.get(key) === pending) lookups.delete(key)
    })
    lookups.set(key, pending)
  }
  return lookups.get(key)
}

export const qiwulabApi = {
  startGelBoard: samples => api.post('/qiwulab/gel-boards', { samples }),
  gelBoards: () => api.get('/qiwulab/gel-boards'),
  gelBoard: id => api.get('/qiwulab/gel-boards/' + id),
  gelBandTemplate: (id, strain, gene) => api.get('/qiwulab/gel-boards/' + id + '/band-template', {params:{strain,gene}}),
  saveGelBandTemplate: (id, data) => api.put('/qiwulab/gel-boards/' + id + '/band-template', data),
  appendGelSamples: (id, version, samples) => api.post('/qiwulab/gel-boards/' + id + '/samples', {samples}, {params:{version}}),
  boardAsset: (id, asset) => api.get('/qiwulab/gel-boards/' + id + '/images/' + asset, { responseType: 'blob' }),
  addGelSource: (id, version, data) => api.post('/qiwulab/gel-boards/' + id + '/sources', data, { params: { version } }),
  saveGelBoard: (id, version, data) => api.put('/qiwulab/gel-boards/' + id, data, { params: { version } }),
  archiveGelBoard: (id, version, data, overwrite) => api.post('/qiwulab/gel-boards/' + id + '/archive', data, { params: { version, overwrite } }),
  intakeMice: (data) => api.post('/qiwulab/mouse-intake', data),
  workCandidates: params => api.get('/qiwulab/work-candidates', { params }),
  litterQuantity: (id, data) => api.put(`/qiwulab/litters/${id}/quantity`, data),
  deleteLitter: (id, data) => api.post(`/qiwulab/litters/${id}/delete`, data),
  workPlans: () => lookup('/qiwulab/work-plans'),
  workPlan: id => api.get(`/qiwulab/work-plans/${id}`),
  workCarryover: id => api.get(`/qiwulab/work-plans/${id}/carryover`),
  copyWorkCarryover: (id, data) => api.post(`/qiwulab/work-plans/${id}/carryover`, data),
  deleteWorkPlan: (id, version) => api.delete(`/qiwulab/work-plans/${id}`, { params: { version } }),
  createWorkPlan: data => api.post('/qiwulab/work-plans', data),
  addWorkItem: (id, data) => api.post(`/qiwulab/work-plans/${id}/items`, data),
  updateWorkItem: (id, key, data) => api.put(`/qiwulab/work-plans/${id}/items/${key}`, data),
  setEarBaseline: data => api.put('/qiwulab/ear-tags/baseline', data),
  removeWorkItem: (id, key, version) => api.delete(`/qiwulab/work-plans/${id}/items/${key}`, { params: { version } }),
  workFeeding: (id, data) => api.put(`/qiwulab/work-plans/${id}/feeding`, data),
  exportWorkPlan: (id, data) => api.post(`/qiwulab/work-plans/${id}/export`, data),
  archiveWorkPlan: (id, data) => api.post(`/qiwulab/work-plans/${id}/archive`, data),
  workStatus: (id, data) => api.post(`/qiwulab/work-plans/${id}/status`, data),
  completeWorkItem: (id, key, data) => api.post(`/qiwulab/work-plans/${id}/items/${key}/complete`, data),
  finishWorkExecution: (id, data) => api.post(`/qiwulab/work-plans/${id}/finish-execution`, data),
  home: params => api.get('/qiwulab/home', { params }),
  homeWorkHistory: params => api.get('/qiwulab/home/work-history', { params }),
  homeBreeding: strain => api.get('/qiwulab/home/breeding', { params: { strain } }),
  homeGenotype: params => api.get('/qiwulab/home/genotype', { params }),
  addWorkItems: (id, data) => api.post(`/qiwulab/work-plans/${id}/items/batch`, data),
  addMarks: data => api.post('/qiwulab/mice/marks', data),
  removeMark: id => api.delete(`/qiwulab/mice/marks/${id}`),
  batchRemoveMarks: data => api.post('/qiwulab/mice/marks/batch-remove', data),
  notes: params => api.get('/qiwulab/notes', { params }),
  addNote: data => api.post('/qiwulab/notes', data),
  fate: (id, data) => api.post(`/qiwulab/mice/${id}/fate`, data),
  mouseArchive: id => api.get(`/qiwulab/mice/${id}/archive`),
  mouseStatus: (id, data) => api.post(`/qiwulab/mice/${id}/status`, data),
  batchMouseStatus: data => api.post('/qiwulab/mice/batch-status', data),
  earHistory: id => api.get(`/qiwulab/mice/${id}/ear-changes`),
  previewEarChange: (id, data) => api.post(`/qiwulab/mice/${id}/ear-changes/preview`, data),
  confirmEarChange: (id, data) => api.post(`/qiwulab/mice/${id}/ear-changes`, data),
  previewMouseVoid: id => api.get(`/qiwulab/mice/${id}/void-entry`),
  voidMouseEntry: (id, data) => api.post(`/qiwulab/mice/${id}/void-entry`, data),
  strainTransfers: () => api.get('/qiwulab/strain-transfers'),
  requestStrainTransfer: data => api.post('/qiwulab/strain-transfers', data),
  decideStrainTransfer: (id, data) => api.post(`/qiwulab/strain-transfers/${id}/decision`, data),
  sourceRecords: params => api.get('/qiwulab/source-records', { params }),
  saveStrainManagers: data => api.put('/qiwulab/strain-managers', data),
  previewHandoff: data => api.post('/qiwulab/responsibility/preview', data),
  transferResponsibility: data => api.post('/qiwulab/responsibility/transfer', data),
  options: () => lookup('/qiwulab/options'),
  settings: data => api.put('/qiwulab/settings', data),
  mice: params => api.get('/qiwulab/mice', { params }),
  mouseTable: data => api.post('/qiwulab/mice/table', data),
  batchMoveMice: data => api.post('/qiwulab/mice/batch-move', data),
  batchTailExclusion: data => api.post('/qiwulab/mice/batch-tail-exclusion', data),
  profile: (id, data) => api.put(`/qiwulab/mice/${id}/profile`, data),
  procedures: id => api.get(`/qiwulab/mice/${id}/procedures`),
  addProcedure: (id, data) => api.post(`/qiwulab/mice/${id}/procedures`, data),
  housing: () => lookup('/qiwulab/housing'),
  cageHistory: (params) => api.get('/qiwulab/housing/history', { params }),
  historicalCage: (id) => api.get(`/qiwulab/housing/history/${id}`),
  cancelCageActivation: (id) => api.post(`/qiwulab/cages/${id}/cancel-activation`),
  clearCageSlot: (id) => api.post(`/qiwulab/cages/${id}/clear-slot`),
  rack: (id, data) => api.put(`/qiwulab/racks/${id}`, data),
  cage: (id, data) => api.put(`/qiwulab/cages/${id}`, data),
  placement: (id, data) => api.put(`/qiwulab/cages/${id}/placement`, data),
  litter: data => api.post('/qiwulab/litters', data),
  litterDefaults: (id, birth_date) => api.get(`/qiwulab/cages/${id}/litter-defaults`, { params: { birth_date } }),
  tailQueue: params => api.get('/qiwulab/tail-queue', { params }),
  excludeLitter: (id, excluded) => api.put(`/qiwulab/litters/${id}/tail-exclusion`, { excluded }),
  batches: () => api.get('/qiwulab/batches'),
  batch: id => api.get(`/qiwulab/batches/${id}`),
  image: (id, annotated = false) => api.get(`/qiwulab/images/${id}`, { params: { annotated }, responseType: 'blob' }),
}

// Request Interceptor
api.interceptors.request.use(
  (config) => {
    if (config.method !== 'get') lookups.clear()
    const token = localStorage.getItem('qiwulab_token')
    if (token) {
      config.headers.Authorization = `Bearer ${token}`
    }
    return config
  },
  (error) => Promise.reject(error)
)

// Response Interceptor
api.interceptors.response.use(
  response => {
    if (response.config.method !== 'get') lookups.clear()
    return response.data
  },
  (error) => {
    // If 401 unauthorized, user needs to login
    if (error.response?.status === 401 && error.config?.headers?.Authorization ===
        'Bearer ' + localStorage.getItem('qiwulab_token')) {
      localStorage.removeItem('qiwulab_token')
      localStorage.removeItem('qiwulab_user')
      window.dispatchEvent(new Event('auth-unauthorized'))
    }
    return Promise.reject(error)
  }
)

export const authApi = {
  login: (data) => api.post('/auth/login', data),
  getMe: () => api.get('/auth/me'),
  updateMe: data => api.patch('/auth/me', data),
  updateMyPassword: data => api.put('/auth/me/password', data),
  listAdmins: () => api.get('/auth/admins'),
  createAdmin: (data) => api.post('/auth/admins', data),
  updateRole: (id, data) => api.put(`/auth/admins/${id}/role`, data),
  updateAdminDisplayName: (id, data) => api.put(`/auth/admins/${id}/display-name`, data),
  updateAdminPassword: (id, data) => api.put(`/auth/admins/${id}/password`, data),
  deleteAdmin: (id) => api.delete(`/auth/admins/${id}`),
}

export const settingsApi = {
  getPublic: () => api.get('/settings/public'),
  update: (data) => api.put('/settings', data),
  addTransferRoom: (data) => api.post('/settings/transfer-rooms', data),
  renameTransferRoom: (oldName, data) => api.put(`/settings/transfer-rooms/${encodeURIComponent(oldName)}`, data),
  deleteTransferRoom: (name) => api.delete(`/settings/transfer-rooms/${encodeURIComponent(name)}`),
}

export const miceApi = {
  listMice: (params) => api.get('/mice', { params }),
  getMouse: (id) => api.get(`/mice/${id}`),
  getMouseByCode: (code) => api.get(`/mice/by-code/${encodeURIComponent(code)}`),
  createMouse: (data) => api.post('/mice', data),
  batchCreateMice: (data) => api.post('/mice/batch-create', data),
  updateMouse: (id, data) => api.put(`/mice/${id}`, data),
  deleteMouse: (id) => api.delete(`/mice/${id}`),
  batchSetOwner: (data) => api.post('/mice/batch-set-owner', data),
  batchTransfer: (data) => api.post('/mice/batch-transfer', data),
  batchSplitTransfer: (data) => api.post('/mice/batch-split-transfer', data),
  batchUpdateStatus: (data) => api.post('/mice/batch-update-status', data),
  batchUpdateFields: (data) => api.post('/mice/batch-update-fields', data),
  getAllStrains: () => api.get('/mice/all-strains'),
  getAllParents: () => api.get('/mice/all-parents'),
  parseParents: (parents) => api.post('/mice/parse-parents', { parents }),
}

export const mouseStatusesApi = {
  listStatuses: () => api.get('/mouse-statuses'),
  createStatus: (data) => api.post('/mouse-statuses', data),
  renameStatus: (id, data) => api.put(`/mouse-statuses/${id}`, data),
  deleteStatus: (id, replacementStatus = null) => api.delete(`/mouse-statuses/${id}`, {
    data: { replacement_status: replacementStatus }
  }),
}

export const cagesApi = {
  listCages: (params) => api.get('/cages', { params }),
  listRooms: (params) => api.get('/cages/rooms', { params }),
  createRoom: (data) => api.post('/cages/rooms', data),
  deleteRoom: (name) => api.delete(`/cages/rooms/${encodeURIComponent(name)}`),
  getCage: (id) => api.get(`/cages/${id}`),
  createCage: (data) => api.post('/cages', data),
  batchCreateCages: (data) => api.post('/cages/batch', data),
  updateCage: (id, data) => api.put(`/cages/${id}`, data),
  deleteCage: (id) => api.delete(`/cages/${id}`),
}

export const membersApi = {
  listMembers: () => api.get('/members'),
  getMemberMice: (id) => api.get(`/members/${id}/mice`),
  createMember: (data) => api.post('/members', data),
  updateMember: (id, data) => api.put(`/members/${id}`, data),
  deleteMember: (id) => api.delete(`/members/${id}`),
}

export const claimersApi = {
  listClaimers: () => api.get('/members'),
  getClaimerMice: (id) => api.get(`/members/${id}/mice`),
  createClaimer: (data) => api.post('/members', data),
  updateClaimer: (id, data) => api.put(`/members/${id}`, data),
  deleteClaimer: (id) => api.delete(`/members/${id}`),
}

export const genotypesApi = {
  listGenotypes: (params) => api.get('/genotypes', { params, paramsSerializer: { indexes: null } }),
  getFilterOptions: () => api.get('/genotypes/filter-options'),
}

export const transfersApi = {
  listTransfers: (params) => api.get('/transfers', { params }),
}

export const primersApi = {
  listPrimers: (params) => api.get('/primers', { params }),
  createPrimer: (data) => api.post('/primers', data),
  updatePrimer: (id, data) => api.put(`/primers/${id}`, data),
  deletePrimer: (id) => api.delete(`/primers/${id}`),
}

export const strainsApi = {
  listStrains: () => api.get('/strains'),
  getStrain: (name) => api.get(`/strains/${encodeURIComponent(name)}`),
  createOrUpdateStrain: (data) => api.post('/strains', data),
  updateStrainNotes: (name, notes) => api.put(`/strains/${encodeURIComponent(name)}`, { notes }),
  syncAndMerge: () => api.post('/strains/sync/merge-cases'),
}

export const statsApi = {
  getDashboardStats: () => api.get('/stats/dashboard'),
}

export const todosApi = {
  listTodos: (params) => params?.bucket === 'today' && Object.keys(params).length === 1
    ? lookup('/todos?bucket=today')
    : api.get('/todos', { params }),
  relationOptions: () => lookup('/todos/relation-options'),
  createTodo: (data) => api.post('/todos', data),
  updateTodo: (id, data) => api.put(`/todos/${id}`, data),
  deleteTodo: (id) => api.delete(`/todos/${id}`),
}

async function downloadExcel(resource) {
  try {
    const isDatabase = resource === 'database'
    const blob = await api.get(isDatabase ? '/import-export/database/export' : `/import-export/export/${resource}`, { responseType: 'blob', timeout: 300000 })
    const url = URL.createObjectURL(blob)
    const link = document.createElement('a')
    const today = new Date()
    const date = `${today.getFullYear()}${String(today.getMonth() + 1).padStart(2, '0')}${String(today.getDate()).padStart(2, '0')}`
    link.href = url
    link.download = isDatabase ? `mouse-manager_${date}_${today.getTime()}.db` : `${resource}_export_${date}.xlsx`
    document.body.appendChild(link)
    try {
      link.click()
    } finally {
      link.remove()
      setTimeout(() => URL.revokeObjectURL(url), 1000)
    }
  } catch (error) {
    let data = error.response?.data
    if (data instanceof Blob) {
      try {
        data = JSON.parse(await data.text())
      } catch {
        data = null
      }
    }
    ElMessage.error(data?.detail || '导出失败，请稍后重试')
  }
}

export const importExportApi = {
  exportDatabase: () => downloadExcel('database'),
  restoreDatabase: (formData) => api.post('/import-export/database/restore', formData, { timeout: 300000 }),
  initLocal: () => api.post('/import-export/init-local'),
  uploadExcel: (formData) => api.post('/import-export/upload', formData, { timeout: 180000 }),
  standardBook: (kind) => api.get('/import-export/standard/' + kind, { responseType: 'blob' }),
  setupDemo: () => api.post('/import-export/standard/demo', null, { timeout: 120000 }),
  exportMice: () => downloadExcel('mice'),
  exportCages: () => downloadExcel('cages'),
  processingBackup: on_date => api.get('/import-export/processing-backups', { params: { on_date } }),
  reexportProcessingBackup: on_date => api.post('/import-export/processing-backups/reexport', null, { params: { on_date } }),
}

export default api

export const emergencyApi = {
  options: () => api.get('/qiwulab/emergency/options'),
  list: () => api.get('/qiwulab/emergency/incidents'),
  get: id => api.get(`/qiwulab/emergency/incidents/${id}`),
  create: data => api.post('/qiwulab/emergency/incidents', data),
  update: (id, data) => api.put(`/qiwulab/emergency/incidents/${id}`, data),
  checklist: (id, data) => api.put(`/qiwulab/emergency/incidents/${id}/checklist`, data),
  states: (id, data) => api.post(`/qiwulab/emergency/incidents/${id}/states`, data),
  tests: (id, data) => api.post(`/qiwulab/emergency/incidents/${id}/tests`, data),
  updateTest: (testId, params) => api.put(`/qiwulab/emergency/tests/${testId}`, null, { params }),
  transfer: (id, data) => api.post(`/qiwulab/emergency/incidents/${id}/transfer`, data),
  cull: (id, data) => api.post(`/qiwulab/emergency/incidents/${id}/cull`, data),
}

export const dutyApi = {
  list: params => api.get('/qiwulab/duty', { params }),
  day: date => api.get(`/qiwulab/duty/${date}/plan`),
  save: (date, data) => api.put(`/qiwulab/duty/${date}`, data),
  remove: date => api.delete(`/qiwulab/duty/${date}`),
  import: file => { const form = new FormData(); form.append('file', file); return api.post('/qiwulab/duty/import', form) },
}
