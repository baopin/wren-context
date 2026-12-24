import type {ReactNode} from 'react';
import {getColumnTypeIcon} from '@/utils/columnType';

function Glyph({children}:{children:ReactNode}) {
  return <svg aria-hidden="true" width="1em" height="1em" viewBox="0 0 16 16" fill="none"
    stroke="currentColor" strokeWidth="1.4" strokeLinecap="round" strokeLinejoin="round">{children}</svg>;
}

export function CubeIcon() {
  return <Glyph><path d="M8 1.2 14 4.6v6.8L8 14.8l-6-3.4V4.6L8 1.2ZM2 4.6 8 8l6-3.4M8 8v6.8"/></Glyph>;
}

export function KeyIcon() {
  return <span className="modeling-key" role="img" aria-label="主键"><Glyph>
    <path d="M6.4 7.5a4.2 4.2 0 1 1 2.2 2.2l-1.4 1.5H5.5V13H3.8v1.6H1.4v-2.3Z"/>
    <circle cx="11.5" cy="4.6" r=".65"/>
  </Glyph></span>;
}

export function FieldIcon({type}:{type:string}) {
  const kind=(type||'').toUpperCase().split('(')[0];
  if (/^(VAR)?CHAR|^STRING$|^TEXT$|^BPCHAR$|^NAME$/.test(kind)) {
    return <Glyph><path d="m.9 11.6 3.2-7.2 3.2 7.2M2.1 9h4M15 6.2v5.4"/>
      <circle cx="12.35" cy="8.9" r="2.65"/></Glyph>;
  }
  if (/^U?(TINYINT|SMALLINT|INTEGER|BIGINT|HUGEINT|INT\d*|FLOAT\d*|DECIMAL|NUMBER|NUMERIC|DOUBLE( PRECISION)?|REAL)$/.test(kind)) {
    return <Glyph><path d="M6.4 1.5 4.2 14.5M11.8 1.5 9.6 14.5M2.3 5.5h12M1.7 10.5h12"/></Glyph>;
  }
  if (/^(TIME|DATE)/.test(kind)) {
    return <Glyph><rect x="1.5" y="1.5" width="13" height="13" rx="1.5"/><path d="M7.2 2v12"/></Glyph>;
  }
  return getColumnTypeIcon({type:kind});
}

export function AssistantIcon() {
  return <Glyph><path d="m7 1 1.3 5.7L14 8l-5.7 1.3L7 15 5.7 9.3 0.8 8l4.9-1.3Zm6 .1v3m-1.5-1.5h3"/>
    <circle cx="2.3" cy="13.2" r="1.2"/></Glyph>;
}

export function FoldIcon() {
  return <Glyph><rect x="1.6" y="1.7" width="12.8" height="12.6" rx="1.2"/><path d="M6 2v12m5.6-8L9.5 8l2.1 2"/></Glyph>;
}
