// Read files during the user-initiated paste event. Never fetch HTML or image URLs.
const formats = new Map([
  ['image/png', 'png'], ['image/jpeg', 'jpg'], ['image/jpg', 'jpg'], ['image/webp', 'webp'],
])

export function acceptsImagePaste(target) {
  return !target?.isContentEditable && !target?.closest?.(
    'input:not([type="checkbox"]):not([type="radio"]),textarea,select,[role="textbox"],[role="dialog"],[role="alertdialog"]'
  )
}

export function clipboardImages(data) {
  let files = Array.from(data?.files || [])
  // Some browsers expose a screenshot only as an item. The two lists usually overlap.
  if (!files.length) {
    files = Array.from(data?.items || []).filter(item => item.kind === 'file')
      .map(item => item.getAsFile()).filter(Boolean)
  }
  const images = []
  let unsupported = 0
  for (const file of files) {
    const type = (file.type || '').toLowerCase()
    const extension = formats.get(type) || (!type && file.name?.match(/\.(png|jpe?g|webp)$/i)?.[1])
    if (extension) images.push(file)
    else if (type.startsWith('image/')) unsupported++
  }
  return { images, unsupported }
}

// Browser screenshots commonly all arrive as "image.png". Give anonymous ones
// distinguishable labels while retaining the exact bytes and user file names.
export function pastedName(file, index) {
  if (file.name && !/^(?:image|blob|clipboard)(?:\.(?:png|jpe?g|webp))?$/i.test(file.name)) return file.name
  const extension = formats.get(file.type?.toLowerCase()) || file.name?.split('.').pop() || 'png'
  return '粘贴胶图-' + String(index).padStart(2, '0') + '.' + extension
}
