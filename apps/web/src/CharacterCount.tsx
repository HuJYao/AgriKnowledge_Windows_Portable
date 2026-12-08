import React from 'react';

export function characterCount(value: string, trim = true) {
  return Array.from(trim ? value.trim() : value).length;
}

export function CharacterCount({value, minimum, trim = true}: {
  value: string;
  minimum: number;
  trim?: boolean;
}) {
  const count = characterCount(value, trim);
  const remaining = minimum - count;
  return <small className={remaining > 0 ? 'character-count' : 'character-count met'}>
    {count} / {minimum} 字 · {remaining > 0 ? '不达标，还差 '+remaining+' 字' : '✓ 达标'}
  </small>;
}
