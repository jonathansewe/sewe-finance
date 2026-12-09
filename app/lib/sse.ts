/**
 * Read a server-sent-event stream: lines of `data: {json}` separated by a
 * blank line. A network chunk can end in the middle of an event, so
 * `parseSse` returns the unfinished tail to be glued to the next chunk.
 */

export function parseSse<T>(buffer: string): { events: T[]; rest: string } {
  const parts = buffer.split('\n\n');
  const rest = parts.pop() ?? '';
  const events: T[] = [];
  for (const part of parts) {
    for (const line of part.split('\n')) {
      if (!line.startsWith('data: ')) continue;
      try {
        events.push(JSON.parse(line.slice(6)) as T);
      } catch {
        // A malformed event is skipped; the stream's own `done` still ends the turn.
      }
    }
  }
  return { events, rest };
}
