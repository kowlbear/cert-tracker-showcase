// SSE 파서. EventSource는 POST·인증 헤더를 쓸 수 없어 fetch 스트림을 직접 읽는다.
// 규칙(WHATWG SSE): 줄 끝은 LF·CRLF·CR, 빈 줄이 이벤트 경계, `:`로 시작하는 줄은 주석(keepalive),
// data 줄이 여러 개면 개행으로 이어 붙인다, 값 앞의 공백 하나는 버린다.

export interface SseMessage {
  event: string
  data: string
  id?: string
}

const CR = '\r'
const LF = '\n'

export class SseParser {
  private buffer = ''
  private eventName = ''
  private dataLines: string[] = []
  private lastId: string | undefined
  private readonly onMessage: (msg: SseMessage) => void

  constructor(onMessage: (msg: SseMessage) => void) {
    this.onMessage = onMessage
  }

  /** 디코딩된 문자열 조각을 넣는다. 조각은 줄 중간에서 잘려도 된다. */
  push(chunk: string): void {
    this.buffer += chunk
    let start = 0
    for (;;) {
      let end = -1
      for (let i = start; i < this.buffer.length; i++) {
        const c = this.buffer[i]
        if (c === LF || c === CR) {
          end = i
          break
        }
      }
      if (end === -1) break
      // 조각 끝의 CR은 다음 조각의 LF와 한 줄 끝일 수 있어 기다린다
      if (this.buffer[end] === CR && end === this.buffer.length - 1) break
      const line = this.buffer.slice(start, end)
      start = end + 1
      if (this.buffer[end] === CR && this.buffer[start] === LF) start += 1
      this.handleLine(line)
    }
    this.buffer = this.buffer.slice(start)
  }

  /** 스트림이 끝났을 때. 경계(빈 줄) 없이 끝난 마지막 이벤트는 버린다(명세와 같다). */
  end(): void {
    if (this.buffer.endsWith(CR)) this.push(LF) // 끝에서 기다리던 CR을 줄 끝으로 확정
    this.buffer = ''
    this.eventName = ''
    this.dataLines = []
  }

  private handleLine(line: string): void {
    if (line === '') {
      this.dispatch()
      return
    }
    if (line.startsWith(':')) return // 주석(keepalive)
    const colon = line.indexOf(':')
    const field = colon === -1 ? line : line.slice(0, colon)
    let value = colon === -1 ? '' : line.slice(colon + 1)
    if (value.startsWith(' ')) value = value.slice(1)
    if (field === 'event') this.eventName = value
    else if (field === 'data') this.dataLines.push(value)
    else if (field === 'id') this.lastId = value
    // retry 등 다른 필드는 쓰지 않는다
  }

  private dispatch(): void {
    if (this.dataLines.length === 0) {
      this.eventName = ''
      return
    }
    const msg: SseMessage = {
      event: this.eventName || 'message',
      data: this.dataLines.join(LF),
      id: this.lastId,
    }
    this.eventName = ''
    this.dataLines = []
    this.onMessage(msg)
  }
}

/** 응답 본문을 끝까지 읽어 이벤트마다 콜백을 부른다. 바이트 조각은 UTF-8 다바이트 경계를 넘어 이어 붙인다. */
export async function readSseStream(
  body: ReadableStream<Uint8Array>,
  onMessage: (msg: SseMessage) => void,
): Promise<void> {
  const reader = body.getReader()
  const decoder = new TextDecoder('utf-8')
  const parser = new SseParser(onMessage)
  try {
    for (;;) {
      const { done, value } = await reader.read()
      if (done) break
      parser.push(decoder.decode(value, { stream: true }))
    }
    parser.push(decoder.decode())
    parser.end()
  } finally {
    reader.releaseLock()
  }
}
