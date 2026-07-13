/**
 * Move-in checklist renderer.
 *
 * Section 1 (Confirm Details) = editable fields, prefilled by the panel, not
 * counted toward progress. Sections 2..10 = task checkboxes, each section
 * collapsible with its own "x/y" so the agent sees exactly where they are.
 */

import { h, clear, checkRow, fieldRow } from './ui.js';
import { MOVEIN_DETAIL_FIELDS, MOVEIN_SECTIONS } from './checklist_defs.js';

function sectionCounts(section, items) {
  let total = 0;
  let checked = 0;
  for (const it of section.items) {
    total += 1;
    if (items[it.id]) checked += 1;
  }
  return { total, checked };
}

export function computeMoveinProgress(state) {
  let total = 0;
  let checked = 0;
  for (const section of MOVEIN_SECTIONS) {
    for (const it of section.items) {
      total += 1;
      if (state.items[it.id]) checked += 1;
    }
  }
  return { checked, total };
}

export function renderMovein(root, state, ctx) {
  clear(root);
  const { onChange } = ctx;
  if (!state.details) state.details = {};
  if (!state.items) state.items = {};

  // ---- Section 1: Confirm Details (fields) ----
  const detailsCard = h('details', { class: 'card', open: true });
  detailsCard.append(
    h('summary', { class: 'card-summary' }, [h('span', { class: 'summary-title', text: '1. Confirm Details' })])
  );
  const dbody = h('div', { class: 'card-body' });
  for (const f of MOVEIN_DETAIL_FIELDS) {
    dbody.append(
      fieldRow(f.label, state.details[f.key], f.placeholder, (val) => {
        state.details[f.key] = val;
        onChange();
      })
    );
  }
  detailsCard.append(dbody);
  root.append(detailsCard);

  // ---- Sections 2..10: task checkboxes ----
  for (const section of MOVEIN_SECTIONS) {
    const card = h('details', { class: 'card', open: true });
    const countSpan = h('span', { class: 'section-count' });
    const setCount = () => {
      const c = sectionCounts(section, state.items);
      countSpan.textContent = `${c.checked}/${c.total}`;
      countSpan.classList.toggle('done', c.checked === c.total && c.total > 0);
    };
    card.append(
      h('summary', { class: 'card-summary' }, [
        h('span', { class: 'summary-title', text: `${section.n}. ${section.title}` }),
        countSpan,
      ])
    );

    const body = h('div', { class: 'card-body' });
    if (section.note) body.append(h('div', { class: 'note', text: section.note }));
    for (const it of section.items) {
      body.append(
        checkRow(it.label, state.items[it.id], (v) => {
          state.items[it.id] = v;
          setCount();
          onChange();
        })
      );
    }
    card.append(body);
    root.append(card);
    setCount();
  }
}
