export const workSections = [
  {kind:'takeout',label:'带出'},
  {kind:'tail',label:'剪尾'},
  {kind:'cull',label:'淘汰'},
  {kind:'split',label:'分笼'},
  {kind:'custom',label:'自定义处理'},
  {kind:'feedback',label:'反馈'},
]

export function workSection(item) {
  return item?.section || (item?.kind==='cull' && item.cull_mode==='带出' ? 'takeout' : item?.kind)
}

export function workSectionLabel(item) {
  return workSections.find(section=>section.kind===workSection(item))?.label || ''
}
