import { h } from 'vue'
import { ElCheckbox, ElCheckboxGroup, ElMessage, ElMessageBox } from 'element-plus'

async function choosePair(offer) {
  const { cage_id, cage_code, parents, triggers, cycle_id } = offer
  let chosen = parents.filter(parent => parents.filter(p => p.sex === parent.sex).length === 1).map(p => p.id)
  const group = h({
    data: () => ({ selected: chosen }),
    render() {
      return h('div', [
        h('p', '请勾选实际参与配对的亲本，包含本次拟配对的小鼠。'),
        h(ElCheckboxGroup, { modelValue: this.selected, 'onUpdate:modelValue': ids => { this.selected = chosen = ids } },
          () => parents.map(parent => h(ElCheckbox, { value: parent.id, key: parent.id },
            () => `${parent.code}（${parent.sex === 'M' ? '雄' : '雌'}）`))),
      ])
    },
  })
  try {
    await ElMessageBox({
      title: `${cage_code} · ${cycle_id ? '更新配对并新建繁殖周期' : '设为繁殖笼？'}`,
      message: group, showCancelButton: true, confirmButtonText: '新建繁殖周期', cancelButtonText: '暂不新建',
      distinguishCancelAndClose: true, closeOnClickModal: false,
      beforeClose(action, _instance, done) {
        const selected = parents.filter(parent => chosen.includes(parent.id))
        if (action === 'confirm' && (new Set(selected.map(parent => parent.sex)).size !== 2 || !chosen.some(id => triggers.includes(id)))) {
          ElMessage.warning('请选择至少一雄一雌，并包含本次拟配对的小鼠')
          return
        }
        done()
      },
    })
    return { cage_id, action: 'start', parent_ids: chosen }
  } catch (error) {
    if (error === 'cancel') return { cage_id, action: 'skip' }
    throw error
  }
}

async function chooseDeparture(offer) {
  const last = offer.kind === 'last_parent'
  const title = `${offer.cage_code} · ${last ? '最后亲本离笼' : '亲本离笼'}`
  const detail = `本次离笼 ${offer.departed.join('、')}。` + (last
    ? `${offer.prepared ? '本笼已标记待取消。' : ''}可取消繁殖用途，也可保留笼位等待新配对。`
    : `在笼亲本 ${offer.remaining.join('、')}。可继续保留，或等剩余亲本离笼后取消繁殖用途。`)
  try {
    await ElMessageBox.confirm(detail, title, {
      confirmButtonText: last ? '取消繁殖用途' : '标记待取消', cancelButtonText: '保留繁殖笼',
      distinguishCancelAndClose: true, closeOnClickModal: false,
    })
    return { cage_id: offer.cage_id, action: last ? 'close' : 'prepare_close' }
  } catch (error) {
    if (error === 'cancel') return { cage_id: offer.cage_id, action: 'keep' }
    throw error
  }
}

export async function withBreedingReview(send) {
  let review = {}
  while (true) {
    try {
      return await send(review)
    } catch (error) {
      const detail = error.response?.data?.detail
      if (detail?.kind !== 'breeding_review') throw error
      const decisions = []
      for (const offer of detail.offers) decisions.push(await (offer.kind === 'pair' ? choosePair(offer) : chooseDeparture(offer)))
      review = { fingerprint: detail.fingerprint, decisions }
    }
  }
}

export function notifyBreedingUpdated() {
  window.dispatchEvent(new Event('breeding-state-updated'))
}
