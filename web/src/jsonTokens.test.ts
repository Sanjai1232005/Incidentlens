import { describe, expect, it } from 'vitest'

import { tokenize } from './jsonTokens'

describe('tokenize', () => {
  it('labels keys, strings, numbers and literals and keeps every character', () => {
    const src = JSON.stringify({ svc: 'cart"service', z: -1.5e3, ok: true, n: null }, null, 1)
    const tokens = tokenize(src)
    expect(tokens.map((t) => t.text).join('')).toBe(src)
    const kinds = tokens.filter((t) => t.kind !== 'plain').map((t) => `${t.kind}:${t.text}`)
    expect(kinds).toEqual([
      'key:"svc"', 'string:"cart\\"service"', 'key:"z"', 'number:-1500', 'key:"ok"', 'literal:true',
      'key:"n"', 'literal:null',
    ])
  })

  it('keeps markup as plain text', () => {
    const src = JSON.stringify({ log: '<script>alert(1)</script>' })
    expect(tokenize(src).map((t) => t.text).join('')).toBe(src)
  })
})
