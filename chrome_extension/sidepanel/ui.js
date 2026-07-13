/** Tiny DOM helpers (no framework). */

export function h(tag, attrs = {}, children = []) {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs || {})) {
    if (v == null || v === false) continue;
    if (k === 'class') e.className = v;
    else if (k === 'text') e.textContent = v;
    else if (k === 'html') e.innerHTML = v;
    else if (k === 'value') e.value = v;
    else if (k.startsWith('on') && typeof v === 'function') {
      e.addEventListener(k.slice(2).toLowerCase(), v);
    } else if (v === true) e.setAttribute(k, '');
    else e.setAttribute(k, v);
  }
  const kids = Array.isArray(children) ? children : [children];
  for (const c of kids) {
    if (c == null || c === false) continue;
    e.append(c.nodeType ? c : document.createTextNode(String(c)));
  }
  return e;
}

export function clear(node) {
  while (node.firstChild) node.removeChild(node.firstChild);
}

/** A checkbox + label row using a native checkbox (accessible). */
export function checkRow(label, checked, onToggle) {
  const input = h('input', { type: 'checkbox' });
  input.checked = !!checked;
  input.addEventListener('change', () => onToggle(input.checked));
  return h('label', { class: 'check-row' }, [input, h('span', { class: 'cb-label', text: label })]);
}

/** A labeled text input row. Fires onInput on every keystroke (no re-render). */
export function fieldRow(label, value, placeholder, onInput) {
  const input = h('input', { type: 'text', class: 'field-input', placeholder: placeholder || '', value: value || '' });
  input.addEventListener('input', () => onInput(input.value));
  return h('label', { class: 'field-row' }, [h('span', { class: 'field-label', text: label }), input]);
}
