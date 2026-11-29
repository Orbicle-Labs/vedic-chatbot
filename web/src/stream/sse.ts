// A parser of a server-sent event stream, fed text as it arrives (the WHATWG event-stream
// format). POST /v1/ask is read through fetch, because an EventSource cannot send a POST.

export interface SseMessage {
  event: string;
  data: string;
}

export interface SseParser {
  /** Feed the next piece of text; get the messages it completed. */
  push(text: string): SseMessage[];
}

export function createSseParser(): SseParser {
  let buffer = '';
  let event = '';
  let data: string[] = [];

  function line(text: string, out: SseMessage[]): void {
    if (text === '') {
      // a blank line ends the message; a message without data is not sent
      if (data.length > 0) {
        out.push({ event: event || 'message', data: data.join('\n') });
      }
      event = '';
      data = [];
      return;
    }
    if (text.startsWith(':')) {
      return; // a comment, such as a keep-alive
    }
    const colon = text.indexOf(':');
    const field = colon === -1 ? text : text.slice(0, colon);
    let value = colon === -1 ? '' : text.slice(colon + 1);
    if (value.startsWith(' ')) {
      value = value.slice(1);
    }
    if (field === 'event') {
      event = value;
    } else if (field === 'data') {
      data.push(value);
    }
    // id and retry are not used by the page
  }

  return {
    push(text: string): SseMessage[] {
      buffer += text;
      const out: SseMessage[] = [];
      let start = 0;
      for (let i = 0; i < buffer.length; i += 1) {
        const ch = buffer[i];
        if (ch === '\n') {
          line(buffer.slice(start, i), out);
          start = i + 1;
        } else if (ch === '\r') {
          if (i + 1 === buffer.length) {
            break; // a \r at the end may be the first half of \r\n: wait for more
          }
          line(buffer.slice(start, i), out);
          if (buffer[i + 1] === '\n') {
            i += 1;
          }
          start = i + 1;
        }
      }
      buffer = buffer.slice(start);
      return out;
    },
  };
}
