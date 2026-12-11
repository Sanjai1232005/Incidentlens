// Splits pretty-printed JSON into typed tokens for colouring. The tokens are rendered as
// React text children, so tool output is never interpreted as HTML.

export type TokenKind = 'key' | 'string' | 'number' | 'literal' | 'plain'
export interface Token {
  kind: TokenKind
  text: string
}

const RE = /("(?:\\u[a-fA-F0-9]{4}|\\[^u]|[^\\"])*")(\s*:)?|\b(true|false|null)\b|(-?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?)/g

export function tokenize(src: string): Token[] {
  const out: Token[] = []
  let last = 0
  for (const m of src.matchAll(RE)) {
    const i = m.index ?? 0
    if (i > last) out.push({ kind: 'plain', text: src.slice(last, i) })
    if (m[1] !== undefined) {
      out.push({ kind: m[2] ? 'key' : 'string', text: m[1] })
      if (m[2]) out.push({ kind: 'plain', text: m[2] })
    } else if (m[3] !== undefined) out.push({ kind: 'literal', text: m[3] })
    else out.push({ kind: 'number', text: m[4] })
    last = i + m[0].length
  }
  if (last < src.length) out.push({ kind: 'plain', text: src.slice(last) })
  return out
}
