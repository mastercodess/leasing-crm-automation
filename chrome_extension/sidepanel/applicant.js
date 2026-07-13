/**
 * Applicant checklist renderer.
 *
 * Layout (clean, navigable):
 *   - One collapsible card per applicant (the "roster") — each holds the
 *     applicant's name, their per-applicant universal items, and their income
 *     blocks. Adding/removing an applicant cleanly adds/removes ONLY that
 *     applicant's per-applicant items and income blocks (stable internal IDs;
 *     names are display-only labels, so renaming never corrupts state).
 *   - Household section: Pets + Rental Verification toggles that reveal docs.
 */

import { h, clear, checkRow, fieldRow } from './ui.js';
import {
  APPLICANT_UNIVERSAL,
  INCOME_SOURCES,
  incomeSourceDef,
  PETS_DOCS,
  RENTAL_RENTING_DOCS,
  RENTAL_NOT_RENTING_DOCS,
  newPerApplicant,
} from './checklist_defs.js';

function selectRow(labelText, value, options, onChange) {
  const sel = h('select', { class: 'select-input' });
  for (const opt of options) {
    const o = h('option', { value: opt.value }, opt.label);
    if (opt.value === value) o.selected = true;
    sel.append(o);
  }
  sel.addEventListener('change', () => onChange(sel.value));
  return h('label', { class: 'field-row' }, [h('span', { class: 'field-label', text: labelText }), sel]);
}

function groupHeading(text) {
  return h('div', { class: 'group-heading', text });
}

export function computeApplicantProgress(state) {
  let total = 0;
  let checked = 0;
  const bump = (v) => {
    total += 1;
    if (v) checked += 1;
  };

  for (const a of state.roster || []) {
    const pa = state.perApplicant[a.id] || {};
    for (const item of APPLICANT_UNIVERSAL) bump(pa[item.id]);
  }
  for (const block of state.incomeBlocks || []) {
    const def = incomeSourceDef(block.source);
    if (!def) continue;
    for (const item of def.items) bump(block.items && block.items[item.id]);
  }
  const pets = (state.household && state.household.pets) || {};
  if (pets.hasPets === 'yes') for (const d of PETS_DOCS) bump(pets[d.id]);
  const rental = (state.household && state.household.rental) || {};
  if (rental.situation === 'renting') for (const d of RENTAL_RENTING_DOCS) bump(rental[d.id]);
  if (rental.situation === 'not_renting') for (const d of RENTAL_NOT_RENTING_DOCS) bump(rental[d.id]);

  return { checked, total };
}

export function renderApplicant(root, state, ctx) {
  clear(root);
  const { onChange, requestRerender } = ctx;

  // ---- helpers that mutate state then re-render where structure changes ----
  const addApplicant = (name = '') => {
    const id = crypto.randomUUID();
    state.roster.push({ id, name });
    state.perApplicant[id] = newPerApplicant();
    requestRerender();
    onChange();
  };
  const removeApplicant = (id) => {
    state.roster = state.roster.filter((a) => a.id !== id);
    delete state.perApplicant[id];
    state.incomeBlocks = state.incomeBlocks.filter((b) => b.applicantId !== id);
    requestRerender();
    onChange();
  };
  const addIncomeBlock = (applicantId, source) => {
    state.incomeBlocks.push({ id: crypto.randomUUID(), applicantId, source, items: {} });
    requestRerender();
    onChange();
  };
  const removeIncomeBlock = (blockId) => {
    state.incomeBlocks = state.incomeBlocks.filter((b) => b.id !== blockId);
    requestRerender();
    onChange();
  };

  // ---------------------------- Applicant cards ----------------------------
  state.roster.forEach((appl, idx) => {
    if (!state.perApplicant[appl.id]) state.perApplicant[appl.id] = newPerApplicant();
    const pa = state.perApplicant[appl.id];

    const card = h('details', { class: 'card appl-card', open: true });
    const summary = h('summary', { class: 'card-summary' }, [
      h('span', { class: 'summary-title', text: `Applicant ${idx + 1}: ${appl.name || '(unnamed)'}` }),
    ]);
    card.append(summary);

    const body = h('div', { class: 'card-body' });

    // Name + remove
    body.append(
      fieldRow('Name', appl.name, 'First and Last Name', (val) => {
        appl.name = val;
        summary.querySelector('.summary-title').textContent = `Applicant ${idx + 1}: ${val || '(unnamed)'}`;
        onChange();
      })
    );
    body.append(
      h('button', {
        class: 'link-danger',
        type: 'button',
        text: 'Remove applicant',
        onClick: () => {
          if (confirm(`Remove ${appl.name || 'this applicant'} and all their items?`)) removeApplicant(appl.id);
        },
      })
    );

    // Universal groups (Application / Two Dots)
    let currentGroup = null;
    for (const item of APPLICANT_UNIVERSAL) {
      if (item.group !== currentGroup) {
        currentGroup = item.group;
        body.append(groupHeading(currentGroup));
      }
      body.append(
        checkRow(item.label, pa[item.id], (v) => {
          pa[item.id] = v;
          onChange();
        })
      );
    }

    // Income blocks for this applicant
    body.append(groupHeading('Income Verification'));
    const blocks = state.incomeBlocks.filter((b) => b.applicantId === appl.id);
    for (const block of blocks) {
      const def = incomeSourceDef(block.source);
      const blockEl = h('div', { class: 'income-block' });
      blockEl.append(
        h('div', { class: 'income-head' }, [
          h('span', { class: 'income-title', text: def ? def.label : block.source }),
          h('button', {
            class: 'link-danger small',
            type: 'button',
            text: '× remove',
            onClick: () => removeIncomeBlock(block.id),
          }),
        ])
      );
      if (def) {
        for (const item of def.items) {
          blockEl.append(
            checkRow(item.label, block.items[item.id], (v) => {
              block.items[item.id] = v;
              onChange();
            })
          );
        }
      }
      body.append(blockEl);
    }
    body.append(
      selectRow(
        '+ Add income source',
        '',
        [{ value: '', label: '— choose —' }, ...INCOME_SOURCES.map((s) => ({ value: s.id, label: s.label }))],
        (val) => {
          if (val) addIncomeBlock(appl.id, val);
        }
      )
    );

    card.append(body);
    root.append(card);
  });

  root.append(
    h('button', { class: 'add-btn', type: 'button', text: '+ Add applicant', onClick: () => addApplicant() })
  );

  // ------------------------------- Household -------------------------------
  const household = h('details', { class: 'card household-card', open: true });
  household.append(h('summary', { class: 'card-summary' }, [h('span', { class: 'summary-title', text: 'Household' })]));
  const hbody = h('div', { class: 'card-body' });

  // Pets
  const pets = state.household.pets;
  hbody.append(groupHeading('Pets'));
  hbody.append(
    selectRow(
      'Pets / animals?',
      pets.hasPets,
      [
        { value: '', label: '—' },
        { value: 'no', label: 'No pets' },
        { value: 'yes', label: 'Has pet(s)/animal(s)' },
      ],
      (val) => {
        pets.hasPets = val;
        requestRerender();
        onChange();
      }
    )
  );
  if (pets.hasPets === 'yes') {
    for (const d of PETS_DOCS) {
      hbody.append(
        checkRow(d.label, pets[d.id], (v) => {
          pets[d.id] = v;
          onChange();
        })
      );
    }
  }

  // Rental Verification
  const rental = state.household.rental;
  hbody.append(groupHeading('Rental Verification'));
  hbody.append(
    selectRow(
      'Living situation',
      rental.situation,
      [
        { value: '', label: '—' },
        { value: 'renting', label: 'Renting / on a lease' },
        { value: 'not_renting', label: 'Not renting (homeowner / family / exempt)' },
      ],
      (val) => {
        rental.situation = val;
        requestRerender();
        onChange();
      }
    )
  );
  if (rental.situation === 'renting') {
    for (const d of RENTAL_RENTING_DOCS) {
      hbody.append(
        checkRow(d.label, rental[d.id], (v) => {
          rental[d.id] = v;
          onChange();
        })
      );
    }
  } else if (rental.situation === 'not_renting') {
    for (const d of RENTAL_NOT_RENTING_DOCS) {
      hbody.append(
        checkRow(d.label, rental[d.id], (v) => {
          rental[d.id] = v;
          onChange();
        })
      );
    }
  }

  household.append(hbody);
  root.append(household);
}
