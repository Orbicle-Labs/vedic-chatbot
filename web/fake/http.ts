// Small HTTP helpers shared by the fake API's handlers. Node's own modules only.

import type { IncomingMessage, ServerResponse } from 'node:http';

const MAX_BODY_BYTES = 16_384;

export function sendJson(res: ServerResponse, status: number, body: unknown, headers: Record<string, string> = {}): void {
  res.writeHead(status, { 'Content-Type': 'application/json', ...headers });
  res.end(JSON.stringify(body));
}

/** The request body as text, or null when it is larger than the fake accepts. */
export async function readBody(req: IncomingMessage): Promise<string | null> {
  const chunks: Buffer[] = [];
  let size = 0;
  for await (const chunk of req) {
    const buffer = chunk as Buffer;
    size += buffer.length;
    if (size > MAX_BODY_BYTES) {
      return null;
    }
    chunks.push(buffer);
  }
  return Buffer.concat(chunks).toString('utf-8');
}

/** A JSON object, or null for anything else. An empty body counts as an empty object. */
export function jsonObject(text: string | null, emptyIsObject = false): Record<string, unknown> | null {
  if (text === null) {
    return null;
  }
  if (emptyIsObject && text.trim() === '') {
    return {};
  }
  try {
    const body: unknown = JSON.parse(text);
    return typeof body === 'object' && body !== null && !Array.isArray(body) ? (body as Record<string, unknown>) : null;
  } catch {
    return null;
  }
}
