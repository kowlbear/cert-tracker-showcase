import { describe, expect, it } from 'vitest'
import { readSseStream, SseParser, type SseMessage } from './sse'

function parse(chunks: string[]): SseMessage[] {
  const out: SseMessage[] = []
  const p = new SseParser((m) => out.push(m))
  for (const c of chunks) p.push(c)
  p.end()
  return out
}

describe('SseParser', () => {
  it('event·data·빈 줄로 이벤트를 나눈다', () => {
    const out = parse(['id: 1\nevent: token\ndata: {"text":"가"}\n\nid: 2\nevent: done\ndata: {}\n\n'])
    expect(out.map((m) => [m.event, m.data])).toEqual([
      ['token', '{"text":"가"}'],
      ['done', '{}'],
    ])
  })

  it('줄 중간에서 잘린 조각을 이어 붙인다', () => {
    const text = 'event: token\ndata: {"text":"안녕"}\n\n'
    for (let cut = 1; cut < text.length; cut++) {
      const out = parse([text.slice(0, cut), text.slice(cut)])
      expect(out).toHaveLength(1)
      expect(out[0].event).toBe('token')
      expect(out[0].data).toBe('{"text":"안녕"}')
    }
  })

  it('한 글자씩 들어와도 같은 결과다', () => {
    const text = 'event: a\ndata: x\n\nevent: b\ndata: y\n\n'
    expect(parse([...text]).map((m) => m.event)).toEqual(['a', 'b'])
  })

  it('CRLF와 CR 줄 끝을 처리하고, \\r과 \\n이 조각 경계에 걸쳐도 한 줄 끝이다', () => {
    expect(parse(['event: a\r\ndata: 1\r\n\r\n']).map((m) => m.data)).toEqual(['1'])
    expect(parse(['event: a\rdata: 1\r\r']).map((m) => m.data)).toEqual(['1'])
    const split = parse(['event: a\r', '\ndata: 1\r', '\n\r', '\n'])
    expect(split).toHaveLength(1)
    expect(split[0].data).toBe('1')
  })

  it('data 줄이 여러 개면 \\n으로 잇는다', () => {
    const out = parse(['event: token\ndata: 첫째\ndata: 둘째\ndata:\ndata: 넷째\n\n'])
    expect(out[0].data).toBe('첫째\n둘째\n\n넷째')
  })

  it('keepalive 주석은 이벤트가 아니다', () => {
    const out = parse([': keepalive\n\nevent: token\n: 주석\ndata: 1\n\n: keepalive\n\n'])
    expect(out).toHaveLength(1)
    expect(out[0].data).toBe('1')
  })

  it('event가 없으면 message, 값 앞 공백은 하나만 뗀다', () => {
    const out = parse(['data:  두칸\n\n'])
    expect(out[0]).toMatchObject({ event: 'message', data: ' 두칸' })
  })

  it('빈 줄 없이 끝난 마지막 이벤트는 버린다', () => {
    expect(parse(['event: token\ndata: 1\n'])).toEqual([])
  })
})

describe('readSseStream', () => {
  const frame = 'event: token\ndata: {"text":"한글 😀 문자"}\n\n'

  function streamOf(bytes: Uint8Array[]): ReadableStream<Uint8Array> {
    return new ReadableStream({
      start(c) {
        for (const b of bytes) c.enqueue(b)
        c.close()
      },
    })
  }

  it('UTF-8 다바이트 문자가 바이트 조각 경계에서 잘려도 깨지지 않는다', async () => {
    const all = new TextEncoder().encode(frame)
    for (let cut = 1; cut < all.length; cut++) {
      const out: SseMessage[] = []
      await readSseStream(streamOf([all.slice(0, cut), all.slice(cut)]), (m) => out.push(m))
      expect(out).toHaveLength(1)
      expect((JSON.parse(out[0].data) as { text: string }).text).toBe('한글 😀 문자')
    }
  })

  it('1바이트씩 와도 읽는다', async () => {
    const all = new TextEncoder().encode(frame)
    const out: SseMessage[] = []
    await readSseStream(
      streamOf([...all].map((b) => new Uint8Array([b]))),
      (m) => out.push(m),
    )
    expect(out).toHaveLength(1)
  })
})
