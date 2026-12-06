import { parseNotes } from '@/utils/format'

function flatChars(container) {
  const segments = []
  const walker = document.createTreeWalker(container, NodeFilter.SHOW_TEXT)
  let node
  while ((node = walker.nextNode())) {
    if (node.textContent.length && !node.parentElement?.closest('.annotation-ref')) segments.push(node)
  }
  const flat = []
  for (const segment of segments) {
    for (let index = 0; index < segment.textContent.length; index += 1) flat.push({ node: segment, abs: index })
  }
  return flat
}

function buildMap(flat, squashAll) {
  let text = ''
  const map = []
  let previousSpace = false
  for (let index = 0; index < flat.length; index += 1) {
    const char = flat[index].node.textContent[flat[index].abs]
    if (/\s/.test(char)) {
      if (squashAll) continue
      if (!previousSpace) {
        text += ' '
        map.push(index)
        previousSpace = true
      }
    } else {
      text += char
      map.push(index)
      previousSpace = false
    }
  }
  return { text, map }
}

function nodePath(node, root) {
  const path = []
  let current = node
  while (current && current !== root) {
    let index = 0
    let sibling = current.previousSibling
    while (sibling) { index += 1; sibling = sibling.previousSibling }
    path.unshift(index)
    current = current.parentNode
  }
  return current === root ? path : []
}

function resolvePath(root, path) {
  if (!Array.isArray(path) || !path.length) return null
  let node = root
  for (const index of path) {
    if (!node) return null
    node = node.childNodes[index]
  }
  return node?.nodeType === Node.TEXT_NODE ? node : null
}

function clampOffset(node, offset) {
  return Math.max(0, Math.min(Number(offset) || 0, node.textContent.length))
}

function wrapRange(startNode, startOffset, endNode, endOffset, note, number, root) {
  if (!startNode || !endNode || !root.contains(startNode) || !root.contains(endNode)) return false
  try {
    const range = document.createRange()
    range.setStart(startNode, clampOffset(startNode, startOffset))
    range.setEnd(endNode, clampOffset(endNode, endOffset))
    if (range.collapsed) return false
    const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT)
    const targets = []
    let node
    while ((node = walker.nextNode())) {
      if (node.textContent.length && range.intersectsNode(node)) targets.push(node)
    }
    if (!targets.length) return false
    const first = targets[0]
    const last = targets[targets.length - 1]
    const marks = []
    for (const targetNode of targets) {
      const length = targetNode.textContent.length
      const start = targetNode === first ? clampOffset(targetNode, startOffset) : 0
      const end = targetNode === last ? clampOffset(targetNode, endOffset) : length
      if (end <= start) continue
      let target = targetNode
      if (start > 0 && start < target.textContent.length) target = target.splitText(start)
      const keep = end - start
      if (keep < target.textContent.length) target.splitText(keep)
      const mark = document.createElement('mark')
      mark.className = 'annotation'
      mark.dataset.note = note.note || ''
      mark.dataset.index = String(number)
      target.parentNode.insertBefore(mark, target)
      mark.appendChild(target)
      marks.push(mark)
    }
    if (!marks.length) return false
    marks[0].id = `annotation-${number}`
    const reference = document.createElement('sup')
    reference.className = 'annotation-ref'
    reference.textContent = `[${number}]`
    marks[marks.length - 1].appendChild(reference)
    return true
  } catch {
    return false
  }
}

function highlightByText(root, note, number) {
  if (!note.text) return false
  const flat = flatChars(root)
  if (!flat.length) return false
  const passes = [
    { squash: false, needle: note.text.replace(/\s+/g, ' ').trim() },
    { squash: true, needle: note.text.replace(/\s+/g, '') },
  ]
  for (const pass of passes) {
    if (!pass.needle) continue
    const { text, map } = buildMap(flat, pass.squash)
    let from = 0
    let found = -1
    let seen = -1
    while (from <= text.length) {
      const position = text.indexOf(pass.needle, from)
      if (position < 0) break
      seen += 1
      if (typeof note.occ !== 'number' || note.occ < 0 || seen === note.occ) { found = position; break }
      from = position + 1
    }
    if (found < 0) continue
    const startIndex = map[found]
    const endIndex = map[found + pass.needle.length - 1]
    if (startIndex === undefined || endIndex === undefined) continue
    const start = flat[startIndex]
    const end = flat[endIndex]
    if (wrapRange(start.node, start.abs, end.node, end.abs + 1, note, number, root)) return true
  }
  return false
}

export function restoreAnnotations(root, value) {
  if (!root) return
  const notes = parseNotes(value)
  notes.forEach((note, index) => {
    if (!note.text || !note.note) return
    const number = index + 1
    let applied = false
    if (Array.isArray(note.startPath) && Array.isArray(note.endPath)) {
      applied = wrapRange(
        resolvePath(root, note.startPath), note.startOffset,
        resolvePath(root, note.endPath), note.endOffset,
        note, number, root,
      )
    }
    if (!applied) highlightByText(root, note, number)
  })
}

export function createAnnotation(range, root, text) {
  return {
    text: range.toString(),
    note: text,
    startPath: nodePath(range.startContainer, root),
    startOffset: range.startOffset,
    endPath: nodePath(range.endContainer, root),
    endOffset: range.endOffset,
    occ: countOccurrence(root, range.toString(), range.startContainer, range.startOffset),
  }
}

export function countOccurrence(root, text, beforeNode, beforeOffset) {
  try {
    const needle = (text || '').replace(/\s+/g, ' ').trim()
    if (!root || !needle) return 0
    const flat = flatChars(root)
    const { text: haystack, map } = buildMap(flat, false)
    let flatIndex = -1
    for (let index = 0; index < flat.length; index += 1) {
      if (flat[index].node === beforeNode && flat[index].abs === beforeOffset) { flatIndex = index; break }
    }
    const limit = flatIndex >= 0 ? (map.indexOf(flatIndex) >= 0 ? map.indexOf(flatIndex) : haystack.length) : haystack.length
    let count = 0
    let from = 0
    while (from <= haystack.length) {
      const position = haystack.indexOf(needle, from)
      if (position < 0 || position >= limit) break
      count += 1
      from = position + 1
    }
    return count
  } catch {
    return 0
  }
}
