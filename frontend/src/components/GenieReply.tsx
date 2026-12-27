// Only format common menu markup. React escapes all text, including catalogue data.
function inline(text: string, streaming: boolean) {
  const parts = text.split(/(\*\*[^*]+\*\*|`[^`]+`|\*[^*]+\*)/g);
  return parts.map((part, i) => {
    if (i % 2 === 0) return streaming ? part.replace(/(^|\s)[*`]{1,2}(?=\S|$)/g, '$1') : part;
    if (part.startsWith('**')) return <strong key={i} className="font-semibold">{part.slice(2,-2)}</strong>;
    if (part.startsWith('`')) return <code key={i} className="text-xs font-mono">{part.slice(1,-1)}</code>;
    return <em key={i}>{part.slice(1,-1)}</em>;
  });
}

export function GenieReply({text, streaming = false}: {text: string; streaming?: boolean}) {
  const rows = text.trim().split(/\r?\n/);
  return <span className="break-words">{rows.map((row,i) => {
    if (!row.trim()) return null;
    const bullet = /^\s*[-*+]\s+/.test(row);
    const heading = /^\s*#{1,6}\s+/.test(row);
    const body = inline(row.trim().replace(/^(?:[-*+]|#{1,6})\s+/, ''), streaming);
    return <span key={i} className={i && !rows[i-1].trim() ? 'block mt-3' : 'block'}>
      {bullet ? <span className="flex gap-2"><span aria-hidden="true" className="text-orange-600">•</span><span className="min-w-0">{body}</span></span>
        : heading ? <strong>{body}</strong> : body}
    </span>;
  })}</span>;
}
