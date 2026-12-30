// Publish only timestamps covered by every unfinished mailbox.
export function mergePages(streams) {
  let cutoff = -Infinity;
  const rows = [];
  for (const stream of streams.values()) {
    if (stream.more) cutoff = Math.max(cutoff, stream.edge);
    rows.push(...stream.rows.values());
  }
  return {
    items: rows
      .filter((m) => m.received >= cutoff)
      .sort((a, b) => b.received - a.received),
    next: [...streams]
      .filter(([, s]) => s.more && s.edge === cutoff)
      .map(([id]) => id),
  };
}
