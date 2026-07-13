/**
 * Static checklist definitions + empty-state factories.
 *
 * Item IDs are STABLE keys (state is stored against them), so labels can be
 * reworded later without losing anyone's progress.
 *
 * Move-in content is verbatim from applicant_movein_pipelines/move-in_checklist.txt.
 * Applicant content is from applicant_checklist.txt, with the income/pet/rental
 * branches expanded.
 */

// ============================ MOVE-IN CHECKLIST ============================
// Section 1 = editable detail fields (not counted toward task progress).
// Sections 2..10 = task checkboxes.

export const MOVEIN_DETAIL_FIELDS = [
  { key: 'residentName', label: 'Resident Name', placeholder: 'First and Last Name' },
  { key: 'moveInDate', label: 'Move In Date', placeholder: 'MM/DD/YYYY' },
  { key: 'unitNumber', label: 'Unit Number', placeholder: 'Enter Unit Number' },
  { key: 'pets', label: 'Pets', placeholder: 'Yes/No, Breed, Name, ESA?' },
  { key: 'parking', label: 'Parking', placeholder: 'Space # / None / Waitlist #' },
];

export const MOVEIN_SECTIONS = [
  {
    n: 2,
    title: 'Parking Setup',
    items: [
      { id: 'm_park_tracker', label: 'Assign parking in Parking Tracker' },
      { id: 'm_park_crm', label: 'Assign parking as a rentable item in CRM' },
      { id: 'm_mailbox', label: 'Find mailbox number' },
    ],
  },
  {
    n: 3,
    title: 'Welcome Home Email',
    items: [
      { id: 'm_movein_report', label: 'Generate & attach Move-In Report on Yardi Voyager' },
      { id: 'm_domuso', label: 'Attach Domuso Flyer' },
      { id: 'm_welcome_email', label: 'Send Welcome Home Email' },
    ],
  },
  {
    n: 4,
    title: 'Lease Documents',
    items: [
      { id: 'm_gen_lease', label: 'Generate and send lease' },
      { id: 'm_lease_sig', label: 'Receive lease signature by all leaseholders' },
      {
        id: 'm_countersign',
        label: 'Request countersignature from the property manager — Very Last Step (Monday–Friday only)',
      },
    ],
  },
  {
    n: 5,
    title: 'Utilities & Insurance',
    items: [
      { id: 'm_ladwp_get', label: 'Get LADWP account number' },
      { id: 'm_ladwp_attach', label: 'Attach LADWP account number to guest card' },
      {
        id: 'm_insurance_confirm',
        label:
          "Confirm renter's insurance policy: Building's liability only ($11.50/month) OR their own policy",
      },
      { id: 'm_insurance_attach', label: 'Attach insurance policy to guest card uploads' },
    ],
  },
  {
    n: 6,
    title: 'Unit Preparation',
    note: 'Contact: Unit Prep Coordinator — (555) 555-0100',
    items: [
      {
        id: 'm_walk_unit',
        label:
          "Walk unit to ensure it's move-in ready (appliances, AC, no leaks in dishwasher/washing machine, no major damage)",
      },
      { id: 'm_porter', label: 'Communicate unit cleaning with porter 48–72 hours prior to move-in' },
    ],
  },
  {
    n: 7,
    title: 'Move-In Gift',
    items: [
      { id: 'm_gift_paper', label: 'Blue wrapping paper' },
      { id: 'm_gift_soap', label: 'Dial hand soap' },
      { id: 'm_gift_sponge', label: 'Sponge' },
      { id: 'm_gift_clorox', label: 'Clorox wipes' },
      { id: 'm_gift_skittles', label: 'Freeze dried Skittles' },
      { id: 'm_gift_donut', label: 'Ring donut box + gift card' },
    ],
  },
  {
    n: 8,
    title: 'Move-In Folder',
    items: [
      { id: 'm_folder_map', label: 'Map of property' },
      { id: 'm_folder_letter', label: 'Welcome home letter' },
      { id: 'm_folder_wifi', label: 'WiFi agreement' },
      { id: 'm_folder_mimo', label: 'MIMO packet (print pages 80–83 from lease)' },
    ],
  },
  {
    n: 9,
    title: 'Keys',
    items: [
      { id: 'm_keys_make', label: 'Make room key fob(s)' },
      { id: 'm_keys_test', label: 'Test fob(s) on room + amenities' },
      { id: 'm_keys_butterfly', label: 'Invite to ButterflyMX' },
      { id: 'm_keys_garage', label: 'Garage access if they got parking' },
    ],
  },
  {
    n: 10,
    title: 'Payment Confirmation',
    items: [
      { id: 'm_pay_confirm', label: 'Confirm move-in costs receipt with the property manager (if paid through Domuso)' },
      { id: 'm_pay_certified', label: 'OR communicate that resident will pay with certified funds at move-in' },
    ],
  },
];

// ============================ APPLICANT CHECKLIST ============================

// Per-applicant universal items (each applicant on the card gets their own set).
export const APPLICANT_UNIVERSAL = [
  { id: 'appCompleted', label: 'Application completed', group: 'Application' },
  { id: 'ssn', label: 'SSN provided', group: 'Application' },
  { id: 'feePaid', label: '$55 application fee paid', group: 'Application' },
  { id: 'idVerified', label: 'ID verification', group: 'Two Dots' },
  { id: 'income', label: 'Income verification', group: 'Two Dots' },
  { id: 'credit', label: 'Credit Report', group: 'Two Dots' },
  { id: 'criminal', label: 'Criminal Report', group: 'Two Dots' },
  { id: 'eviction', label: 'Eviction Report', group: 'Two Dots' },
];

// Income sources the agent can add as a block (per applicant, per source).
export const INCOME_SOURCES = [
  {
    id: 'w2',
    label: 'W-2 Employee',
    items: [
      { id: 'paystubs', label: 'Last 1 month of paystubs (employer portal — no photos/photocopies)' },
      { id: 'bank', label: 'Last 3 months bank statements OR linked bank account to Two Dots' },
    ],
  },
  {
    id: 'new_w2',
    label: 'New W-2 Employee (offer letter)',
    items: [
      { id: 'offer', label: 'Signed offer letter PDF (name, title, hours, wage, start date)' },
      { id: 'hr', label: "Contact info for employer's HR department (email)" },
    ],
  },
  {
    id: 'self_personal',
    label: 'Self-Employed (personal bank account)',
    items: [
      { id: 'bank3', label: 'Last 3 months personal bank statements (avg balance ≥ 12 months rent)' },
      { id: 'tax', label: 'Filed prior-year tax docs (Tax Return / Account / Record of Account Transcript)' },
    ],
  },
  {
    id: 'self_business',
    label: 'Self-Employed / Business Owner (business bank account)',
    items: [
      { id: 'bank3b', label: 'Last 3 months business bank statements (avg balance ≥ 12 months rent per owner)' },
      { id: 'articles', label: "Business's Articles of Organization" },
      { id: 'btax', label: 'Filed prior-year business tax docs (Business Tax Return / Account / Record of Account)' },
    ],
  },
  {
    id: 'retired',
    label: 'Retired / personal savings',
    items: [
      { id: 'bank3r', label: 'Last 3 months bank statements (avg balance ≥ 12 months rent)' },
      { id: 'proof', label: 'Proof of retirement/trust/investment income (SSI, welfare, disability, etc.)' },
    ],
  },
];

export function incomeSourceDef(sourceId) {
  return INCOME_SOURCES.find((s) => s.id === sourceId) || null;
}

// Household-level Pets toggle.
export const PETS_DOCS = [
  { id: 'esaLetter', label: 'Valid ESA letter provided (for ESA)' },
  { id: 'serviceDocs', label: 'Service animal documentation provided (for service animal)' },
  { id: 'vaccines', label: 'Most recent vaccination records for all pets provided' },
];

// Household-level Rental Verification toggle.
export const RENTAL_RENTING_DOCS = [
  { id: 'landlordForm', label: 'Signed rental verification from landlord / property manager received' },
  { id: 'ledger', label: 'Full ledger for full residence (balance column, all charges + payments)' },
];
export const RENTAL_NOT_RENTING_DOCS = [
  { id: 'reason', label: 'Reason for no rental verification uploaded (homeowner / lives with family / not on lease)' },
];

// ============================ EMPTY-STATE FACTORIES ============================

export function emptyApplicantState() {
  return {
    schemaVersion: 1,
    roster: [], // [{ id, name }]
    perApplicant: {}, // applicantId -> { appCompleted, ssn, feePaid, idVerified, income, credit, criminal, eviction }
    incomeBlocks: [], // [{ id, applicantId, source, items: { itemId: bool } }]
    household: {
      pets: { hasPets: '', esaLetter: false, serviceDocs: false, vaccines: false },
      rental: { situation: '', landlordForm: false, ledger: false, reason: false },
    },
  };
}

export function emptyMoveinState() {
  return {
    schemaVersion: 1,
    details: { residentName: '', moveInDate: '', unitNumber: '', pets: '', parking: '' },
    items: {}, // itemId -> bool
  };
}

export function newPerApplicant() {
  return {
    appCompleted: false,
    ssn: false,
    feePaid: false,
    idVerified: false,
    income: false,
    credit: false,
    criminal: false,
    eviction: false,
  };
}
