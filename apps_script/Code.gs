/**
 * Maple Court LEASING SYSTEM - Phase 1 (CRM-Optimized)
 * Google Apps Script Backend
 * 
 * Features:
 * - 3 Sheet Structure: APPLICATIONS, MOVEINS, EMAIL_TEMPLATES
 * - Google Chat Bot with slash commands
 * - Automated morning briefings
 * - Interactive cards
 */

// =============================================================================
// CONFIGURATION
// =============================================================================

const CONFIG = {
  SPREADSHEET_NAME: 'Maple Court Leasing System',
  SHEETS: {
    APPLICATIONS: 'APPLICATIONS',
    MOVEINS: 'MOVEINS',
    TEMPLATES: 'EMAIL_TEMPLATES'
  },
  ALERTS: {
    URGENT_HOURS: 72,
    WARNING_HOURS: 48,
    MOVEIN_URGENT_DAYS: 2,
    MOVEIN_WARNING_DAYS: 7
  },
  BRIEFING_HOUR: 9, // 9 AM
  TIMEZONE: 'America/Los_Angeles'
};

// Application stages dropdown values
const APPLICATION_STAGES = [
  'App Received - Awaiting Documents',
  'Docs Requested - W2',
  'Docs Requested - Contractor',
  'Docs Requested - Business Owner',
  'Docs Requested - Retired',
  'Docs Received - Partial',
  'Docs Complete - Ready for Two Dots',
  'Two Dots - Submitted',
  'Two Dots - Verified',
  'Manager Review - Pending',
  'APPROVED',
  'Denied',
  'Cancelled'
];

// Employment types
const EMPLOYMENT_TYPES = [
  'W-2 Employee',
  'Independent Contractor',
  'Business Owner',
  'Retired',
  'Student',
  'Other'
];

// =============================================================================
// WEB APP ENTRY POINT
// =============================================================================

function doGet(e) {
  const page = e?.parameter?.page || 'list';
  
  if (page === 'test') {
    return HtmlService.createHtmlOutputFromFile('TestPage')
      .setTitle('Test Page')
      .setXFrameOptionsMode(HtmlService.XFrameOptionsMode.ALLOWALL);
  }
  
  if (page === 'applications') {
    return HtmlService.createHtmlOutputFromFile('ApplicationsView')
      .setTitle('Maple Court Applications')
      .addMetaTag('viewport', 'width=device-width, initial-scale=1')
      .setXFrameOptionsMode(HtmlService.XFrameOptionsMode.ALLOWALL)
      .setSandboxMode(HtmlService.SandboxMode.IFRAME);
  }
  
  return HtmlService.createHtmlOutputFromFile('ApplicantList')
    .setTitle('Maple Court Move-In Checklists')
    .addMetaTag('viewport', 'width=device-width, initial-scale=1')
    .setXFrameOptionsMode(HtmlService.XFrameOptionsMode.ALLOWALL);
}

// =============================================================================
// SPREADSHEET MANAGEMENT
// =============================================================================

/**
 * Get or create the main spreadsheet with all required sheets
 */
function getSpreadsheet() {
  const scriptProperties = PropertiesService.getScriptProperties();
  let spreadsheetId = scriptProperties.getProperty('SPREADSHEET_ID');
  
  if (!spreadsheetId) {
    const ss = SpreadsheetApp.create(CONFIG.SPREADSHEET_NAME);
    spreadsheetId = ss.getId();
    scriptProperties.setProperty('SPREADSHEET_ID', spreadsheetId);
    
    // Initialize all sheets
    initializeAllSheets(ss);
  }
  
  return SpreadsheetApp.openById(spreadsheetId);
}

function getSpreadsheetUrl() {
  return getSpreadsheet().getUrl();
}

/**
 * Initialize all sheets with proper structure
 */
function initializeAllSheets(ss) {
  // Rename default sheet to APPLICATIONS
  const defaultSheet = ss.getActiveSheet();
  defaultSheet.setName(CONFIG.SHEETS.APPLICATIONS);
  initializeApplicationsSheet(defaultSheet);
  
  // Create MOVEINS sheet
  const moveInsSheet = ss.insertSheet(CONFIG.SHEETS.MOVEINS);
  initializeMoveInsSheet(moveInsSheet);
  
  // Create EMAIL_TEMPLATES sheet
  const templatesSheet = ss.insertSheet(CONFIG.SHEETS.TEMPLATES);
  initializeTemplatesSheet(templatesSheet);
  
  // Create Applicants sheet (for move-in checklist compatibility)
  const applicantsSheet = ss.insertSheet('Applicants');
  initializeApplicantsSheet(applicantsSheet);
}

/**
 * Initialize the Applicants sheet (for move-in checklists)
 */
function initializeApplicantsSheet(sheet) {
  const headers = [
    'Applicant ID', 'Resident Name', 'Unit Number', 'Move-In Date', 
    'Lease Start Date', 'Last Updated', 'Progress', 'Checkbox Data', 'Field Data'
  ];
  sheet.getRange(1, 1, 1, headers.length).setValues([headers]);
  sheet.getRange(1, 1, 1, headers.length).setFontWeight('bold');
  sheet.getRange(1, 1, 1, headers.length).setBackground('#e8f5e9');
  sheet.setFrozenRows(1);
}

/**
 * Initialize APPLICATIONS sheet
 */
function initializeApplicationsSheet(sheet) {
  const headers = [
    'CRM Guest Card ID',     // A
    'Applicant Name',        // B
    'Unit Number',           // C
    'Agent Assigned',        // D
    'Application Date',      // E
    'Current Stage',         // F
    'Employment Type',       // G
    'Documents Status',      // H
    'Two Dots Status',       // I
    'Manager Approval Status', // J
    'Hours Since Update',    // K (formula)
    'Alert Level',           // L (formula)
    'Next Action',           // M (formula)
    'Internal Notes',        // N
    'CRM Status',            // O
    'Last Updated',          // P
    'Last Updated By'        // Q
  ];
  
  sheet.getRange(1, 1, 1, headers.length).setValues([headers]);
  sheet.getRange(1, 1, 1, headers.length).setFontWeight('bold');
  sheet.getRange(1, 1, 1, headers.length).setBackground('#e8f5e9');
  sheet.setFrozenRows(1);
  
  // Set column widths
  sheet.setColumnWidth(1, 140); // Guest Card ID
  sheet.setColumnWidth(2, 180); // Name
  sheet.setColumnWidth(6, 250); // Current Stage
  sheet.setColumnWidth(8, 250); // Documents Status
  sheet.setColumnWidth(13, 300); // Next Action
  sheet.setColumnWidth(14, 300); // Notes
  
  // Add data validation for Stage column (F)
  const stageRule = SpreadsheetApp.newDataValidation()
    .requireValueInList(APPLICATION_STAGES, true)
    .build();
  sheet.getRange('F2:F1000').setDataValidation(stageRule);
  
  // Add data validation for Employment Type column (G)
  const empRule = SpreadsheetApp.newDataValidation()
    .requireValueInList(EMPLOYMENT_TYPES, true)
    .build();
  sheet.getRange('G2:G1000').setDataValidation(empRule);
}

/**
 * Initialize MOVEINS sheet
 */
function initializeMoveInsSheet(sheet) {
  const headers = [
    'CRM Guest Card ID',     // A
    'Resident Name',         // B
    'Unit Number',           // C
    'Agent Responsible',     // D
    'Approval Date',         // E
    'Move-In Date',          // F
    'Days Until Move-In',    // G (formula)
    'Move-In Stage',         // H
    'Checklist Progress',    // I
    'Critical Items Pending', // J
    'Alert Level',           // K (formula)
    'Next Action',           // L (formula)
    'Lease Status',          // M
    'Payment Status',        // N
    'Unit Prep Status',      // O
    'Welcome Email Sent',    // P
    'Internal Notes',        // Q
    'Last Updated',          // R
    'Last Updated By'        // S
  ];
  
  sheet.getRange(1, 1, 1, headers.length).setValues([headers]);
  sheet.getRange(1, 1, 1, headers.length).setFontWeight('bold');
  sheet.getRange(1, 1, 1, headers.length).setBackground('#e3f2fd');
  sheet.setFrozenRows(1);
  
  // Set column widths
  sheet.setColumnWidth(2, 180); // Name
  sheet.setColumnWidth(10, 250); // Critical Items
  sheet.setColumnWidth(17, 300); // Notes
}

/**
 * Initialize EMAIL_TEMPLATES sheet with pre-built templates
 */
function initializeTemplatesSheet(sheet) {
  const headers = [
    'Template ID',
    'Template Name',
    'Use Case',
    'Subject Line',
    'Email Body',
    'Placeholders',
    'Last Updated'
  ];
  
  sheet.getRange(1, 1, 1, headers.length).setValues([headers]);
  sheet.getRange(1, 1, 1, headers.length).setFontWeight('bold');
  sheet.getRange(1, 1, 1, headers.length).setBackground('#fff3e0');
  sheet.setFrozenRows(1);
  
  // Set column widths
  sheet.setColumnWidth(5, 500); // Email Body
  
  // Add default templates
  const templates = getDefaultTemplates();
  if (templates.length > 0) {
    sheet.getRange(2, 1, templates.length, templates[0].length).setValues(templates);
  }
}

/**
 * Get default email templates
 */
function getDefaultTemplates() {
  const now = new Date().toISOString();
  
  return [
    [
      'TOUR_01',
      'Post-Tour Follow-Up',
      'After showing units to prospects',
      'Following Up on Your Tour at Maple Court Apartments',
      `Hi {{PROSPECT_NAME}},

Thank you for taking the time to tour Maple Court Apartments today! It was a pleasure showing you around.

I wanted to follow up and see if you had any questions about the {{UNIT_DETAILS}} we viewed or about our community amenities.

If you're ready to move forward, I'd be happy to walk you through the application process. Our online application takes about 10-15 minutes to complete.

Feel free to reach out anytime!

Best regards,
{{AGENT_NAME}}
{{AGENT_PHONE}}`,
      '{{PROSPECT_NAME}}, {{UNIT_DETAILS}}, {{AGENT_NAME}}, {{AGENT_PHONE}}',
      now
    ],
    [
      'APP_W2',
      'Application Documents - W2 Employee',
      'W-2 employees needing to submit docs',
      'Next Steps for Your Application at Maple Court',
      `Hi {{APPLICANT_NAME}},

Great news - we received your application for Unit {{UNIT_NUMBER}}!

To move forward with processing, please provide the following documents:

Required Documents:
- Last 1 month of paystubs
- Last 3 months of bank statements
- Copy of government-issued ID (front and back)

You can reply to this email with the documents attached, or upload them directly to your applicant portal.

We'll review everything as soon as we receive your documents and get back to you within 24-48 hours.

Let me know if you have any questions!

Best regards,
{{AGENT_NAME}}`,
      '{{APPLICANT_NAME}}, {{UNIT_NUMBER}}, {{AGENT_NAME}}',
      now
    ],
    [
      'APP_CONTRACTOR',
      'Application Documents - Contractor',
      'Independent contractors',
      'Next Steps for Your Application at Maple Court',
      `Hi {{APPLICANT_NAME}},

Thank you for applying for Unit {{UNIT_NUMBER}} at Maple Court!

Since you're self-employed/an independent contractor, we'll need the following documents:

Required Documents:
- Last 2 years of tax returns (or IRS Tax Transcripts)
- Last 3 months of bank statements
- Copy of government-issued ID (front and back)
- 1099 forms from the past year (if available)

You can reply to this email with the documents attached.

Please let me know if you have any questions about the requirements!

Best regards,
{{AGENT_NAME}}`,
      '{{APPLICANT_NAME}}, {{UNIT_NUMBER}}, {{AGENT_NAME}}',
      now
    ],
    [
      'APP_BUSINESS',
      'Application Documents - Business Owner',
      'Business owners',
      'Next Steps for Your Application at Maple Court',
      `Hi {{APPLICANT_NAME}},

Thank you for applying for Unit {{UNIT_NUMBER}} at Maple Court!

As a business owner, we'll need the following documents to process your application:

Required Documents:
- Last 2 years of personal tax returns
- Last 2 years of business tax returns
- Last 3 months of personal bank statements
- Last 3 months of business bank statements
- Proof of business ownership (business license, articles of incorporation, etc.)
- Copy of government-issued ID (front and back)

You can reply to this email with the documents attached.

Let me know if you have any questions!

Best regards,
{{AGENT_NAME}}`,
      '{{APPLICANT_NAME}}, {{UNIT_NUMBER}}, {{AGENT_NAME}}',
      now
    ],
    [
      'APP_RETIRED',
      'Application Documents - Retired',
      'Retired applicants',
      'Next Steps for Your Application at Maple Court',
      `Hi {{APPLICANT_NAME}},

Thank you for applying for Unit {{UNIT_NUMBER}} at Maple Court!

For retired applicants, we'll need the following documents:

Required Documents:
- Social Security benefit statement or pension statement
- Last 3 months of bank statements
- Last year's tax return (if filed)
- Copy of government-issued ID (front and back)

If you have additional income sources (investments, rental income, etc.), please include documentation for those as well.

You can reply to this email with the documents attached.

Please let me know if you have any questions!

Best regards,
{{AGENT_NAME}}`,
      '{{APPLICANT_NAME}}, {{UNIT_NUMBER}}, {{AGENT_NAME}}',
      now
    ],
    [
      'MOVEIN_01',
      'Welcome Home Email',
      'Approved applicants',
      'Welcome Home to Maple Court!',
      `Hi {{RESIDENT_NAME}},

Congratulations and welcome to Maple Court Apartments! We're thrilled to have you join our community.

Here are your move-in details:

MOVE-IN INFORMATION:
- Unit: {{UNIT}}
- Address: {{ADDRESS}}
- Move-In Date: {{MOVE_IN_DATE}}
- Mailbox Number: {{MAILBOX}}
- Parking Space: {{PARKING}}

MOVE-IN COSTS:
{{BREAKDOWN}}

Total Due: {{TOTAL_COSTS}}

WHAT TO BRING ON MOVE-IN DAY:
- Government-issued photo ID
- Certified funds or confirmation of payment
- Renter's insurance policy (if using your own)

We've attached:
- Move-In Report
- Domuso Payment Flyer

Please let us know if you have any questions before your move-in date!

Welcome home!

Best regards,
The Maple Court Leasing Team`,
      '{{RESIDENT_NAME}}, {{UNIT}}, {{ADDRESS}}, {{MAILBOX}}, {{PARKING}}, {{MOVE_IN_DATE}}, {{TOTAL_COSTS}}, {{BREAKDOWN}}',
      now
    ],
    [
      'FOLLOWUP_01',
      'Document Follow-Up Reminder',
      'When docs are overdue',
      'Quick Check-In: Application Documents',
      `Hi {{APPLICANT_NAME}},

Hope you're doing well! I wanted to follow up on the documents we requested for your application for Unit {{UNIT_NUMBER}}.

We're still waiting on:
{{MISSING_DOCS}}

Once we receive these, we can move forward with your application right away.

Let me know if you have any questions or need help with anything!

Best regards,
{{AGENT_NAME}}
{{AGENT_PHONE}}`,
      '{{APPLICANT_NAME}}, {{UNIT_NUMBER}}, {{MISSING_DOCS}}, {{AGENT_NAME}}, {{AGENT_PHONE}}',
      now
    ]
  ];
}

// =============================================================================
// SHEET: APPLICATIONS
// =============================================================================

function getApplicationsSheet() {
  const ss = getSpreadsheet();
  let sheet = ss.getSheetByName(CONFIG.SHEETS.APPLICATIONS);
  if (!sheet) {
    sheet = ss.insertSheet(CONFIG.SHEETS.APPLICATIONS);
    initializeApplicationsSheet(sheet);
  }
  return sheet;
}

/**
 * Get all applications
 */
function getAllApplications() {
  const sheet = getApplicationsSheet();
  const data = sheet.getDataRange().getValues();
  
  if (data.length <= 1) return [];
  
  const applications = [];
  const now = new Date();
  
  for (let i = 1; i < data.length; i++) {
    const row = data[i];
    const lastUpdated = row[15] ? new Date(row[15]) : null;
    const hoursSinceUpdate = lastUpdated ? Math.floor((now - lastUpdated) / (1000 * 60 * 60)) : null;
    
    applications.push({
      rowIndex: i + 1,
      guestCardId: String(row[0] || ''),
      applicantName: String(row[1] || ''),
      unitNumber: String(row[2] || ''),
      agentAssigned: String(row[3] || ''),
      applicationDate: row[4] ? formatDate(row[4]) : '',
      currentStage: String(row[5] || ''),
      employmentType: String(row[6] || ''),
      documentsStatus: String(row[7] || ''),
      twoDotsStatus: String(row[8] || ''),
      managerApproval: String(row[9] || ''),
      hoursSinceUpdate: hoursSinceUpdate,
      alertLevel: getAlertLevel(hoursSinceUpdate),
      nextAction: getNextAction(String(row[5] || '')),
      internalNotes: String(row[13] || ''),
      crmStatus: String(row[14] || ''),
      lastUpdated: row[15] ? formatDateTime(row[15]) : '',
      lastUpdatedBy: String(row[16] || '')
    });
  }
  
  return applications;
}

/**
 * Get a single application by guest card ID
 */
function getApplicationById(guestCardId) {
  const applications = getAllApplications();
  return applications.find(app => 
    normalizeId(app.guestCardId) === normalizeId(guestCardId)
  ) || null;
}

/**
 * Get applications by name (partial match)
 */
function getApplicationsByName(name) {
  const applications = getAllApplications();
  const searchTerm = name.toLowerCase();
  return applications.filter(app => 
    app.applicantName.toLowerCase().includes(searchTerm)
  );
}

/**
 * Create a new application
 */
function createApplication(data) {
  const sheet = getApplicationsSheet();
  const existingApps = getAllApplications();
  
  // Check for duplicate
  if (existingApps.some(app => normalizeId(app.guestCardId) === normalizeId(data.guestCardId))) {
    return { success: false, message: 'Application with this Guest Card ID already exists' };
  }
  
  const now = new Date();
  const row = [
    data.guestCardId || '',
    data.applicantName || '',
    data.unitNumber || '',
    data.agentAssigned || '',
    data.applicationDate || now,
    data.currentStage || APPLICATION_STAGES[0],
    data.employmentType || '',
    data.documentsStatus || '',
    data.twoDotsStatus || 'Not yet submitted',
    data.managerApproval || 'Pending',
    '', // Hours Since Update (calculated client-side)
    '', // Alert Level (calculated client-side)
    '', // Next Action (calculated client-side)
    data.internalNotes || '',
    data.crmStatus || 'Application in Progress',
    now.toISOString(),
    data.lastUpdatedBy || ''
  ];
  
  sheet.appendRow(row);
  return { success: true, guestCardId: data.guestCardId };
}

/**
 * Update an application
 */
function updateApplication(guestCardId, updates) {
  const sheet = getApplicationsSheet();
  const data = sheet.getDataRange().getValues();
  const searchId = normalizeId(guestCardId);
  
  for (let i = 1; i < data.length; i++) {
    if (normalizeId(data[i][0]) === searchId) {
      const rowNum = i + 1;
      const now = new Date();
      
      // Update only provided fields
      if (updates.applicantName !== undefined) sheet.getRange(rowNum, 2).setValue(updates.applicantName);
      if (updates.unitNumber !== undefined) sheet.getRange(rowNum, 3).setValue(updates.unitNumber);
      if (updates.agentAssigned !== undefined) sheet.getRange(rowNum, 4).setValue(updates.agentAssigned);
      if (updates.applicationDate !== undefined) sheet.getRange(rowNum, 5).setValue(updates.applicationDate);
      if (updates.currentStage !== undefined) sheet.getRange(rowNum, 6).setValue(updates.currentStage);
      if (updates.employmentType !== undefined) sheet.getRange(rowNum, 7).setValue(updates.employmentType);
      if (updates.documentsStatus !== undefined) sheet.getRange(rowNum, 8).setValue(updates.documentsStatus);
      if (updates.twoDotsStatus !== undefined) sheet.getRange(rowNum, 9).setValue(updates.twoDotsStatus);
      if (updates.managerApproval !== undefined) sheet.getRange(rowNum, 10).setValue(updates.managerApproval);
      if (updates.internalNotes !== undefined) sheet.getRange(rowNum, 14).setValue(updates.internalNotes);
      if (updates.crmStatus !== undefined) sheet.getRange(rowNum, 15).setValue(updates.crmStatus);
      
      // Always update timestamp and user
      sheet.getRange(rowNum, 16).setValue(now.toISOString());
      if (updates.lastUpdatedBy) sheet.getRange(rowNum, 17).setValue(updates.lastUpdatedBy);
      
      return { success: true };
    }
  }
  
  return { success: false, message: 'Application not found' };
}

/**
 * Delete an application
 */
function deleteApplication(guestCardId) {
  const sheet = getApplicationsSheet();
  const data = sheet.getDataRange().getValues();
  const searchId = normalizeId(guestCardId);
  
  for (let i = 1; i < data.length; i++) {
    if (normalizeId(data[i][0]) === searchId) {
      sheet.deleteRow(i + 1);
      return { success: true };
    }
  }
  
  return { success: false, message: 'Application not found' };
}

/**
 * Get urgent applications (alerts)
 */
function getUrgentApplications() {
  const applications = getAllApplications();
  return applications.filter(app => app.alertLevel === 'URGENT');
}

// =============================================================================
// SHEET: MOVEINS (Extends existing functionality)
// =============================================================================

function getMoveInsSheet() {
  const ss = getSpreadsheet();
  let sheet = ss.getSheetByName(CONFIG.SHEETS.MOVEINS);
  if (!sheet) {
    sheet = ss.insertSheet(CONFIG.SHEETS.MOVEINS);
    initializeMoveInsSheet(sheet);
  }
  return sheet;
}

/**
 * Get all move-ins
 */
function getAllMoveIns() {
  const sheet = getMoveInsSheet();
  const data = sheet.getDataRange().getValues();
  
  if (data.length <= 1) return [];
  
  const moveIns = [];
  const today = new Date();
  today.setHours(0, 0, 0, 0);
  
  for (let i = 1; i < data.length; i++) {
    const row = data[i];
    const moveInDate = row[5] ? new Date(row[5]) : null;
    let daysUntilMoveIn = null;
    
    if (moveInDate) {
      moveInDate.setHours(0, 0, 0, 0);
      daysUntilMoveIn = Math.floor((moveInDate - today) / (1000 * 60 * 60 * 24));
    }
    
    moveIns.push({
      rowIndex: i + 1,
      guestCardId: String(row[0] || ''),
      residentName: String(row[1] || ''),
      unitNumber: String(row[2] || ''),
      agentResponsible: String(row[3] || ''),
      approvalDate: row[4] ? formatDate(row[4]) : '',
      moveInDate: row[5] ? formatDate(row[5]) : '',
      daysUntilMoveIn: daysUntilMoveIn,
      moveInStage: String(row[7] || ''),
      checklistProgress: String(row[8] || '0/21'),
      criticalItems: String(row[9] || ''),
      alertLevel: getMoveInAlertLevel(daysUntilMoveIn),
      nextAction: String(row[11] || ''),
      leaseStatus: String(row[12] || ''),
      paymentStatus: String(row[13] || ''),
      unitPrepStatus: String(row[14] || ''),
      welcomeEmailSent: String(row[15] || 'No'),
      internalNotes: String(row[16] || ''),
      lastUpdated: row[17] ? formatDateTime(row[17]) : '',
      lastUpdatedBy: String(row[18] || '')
    });
  }
  
  return moveIns;
}

/**
 * Get move-in by guest card ID
 */
function getMoveInById(guestCardId) {
  const moveIns = getAllMoveIns();
  return moveIns.find(m => normalizeId(m.guestCardId) === normalizeId(guestCardId)) || null;
}

/**
 * Create a move-in record
 */
function createMoveIn(data) {
  const sheet = getMoveInsSheet();
  const now = new Date();
  
  const row = [
    data.guestCardId || '',
    data.residentName || '',
    data.unitNumber || '',
    data.agentResponsible || '',
    data.approvalDate || now,
    data.moveInDate || '',
    '', // Days Until (calculated)
    data.moveInStage || 'Lease Preparation',
    '0/21',
    data.criticalItems || '',
    '', // Alert Level (calculated)
    '', // Next Action (calculated)
    data.leaseStatus || 'Not Started',
    data.paymentStatus || 'Awaiting',
    data.unitPrepStatus || 'Not Scheduled',
    'No',
    data.internalNotes || '',
    now.toISOString(),
    data.lastUpdatedBy || ''
  ];
  
  sheet.appendRow(row);
  return { success: true, guestCardId: data.guestCardId };
}

/**
 * Update move-in record
 */
function updateMoveIn(guestCardId, updates) {
  const sheet = getMoveInsSheet();
  const data = sheet.getDataRange().getValues();
  const searchId = normalizeId(guestCardId);
  
  for (let i = 1; i < data.length; i++) {
    if (normalizeId(data[i][0]) === searchId) {
      const rowNum = i + 1;
      const now = new Date();
      
      if (updates.residentName !== undefined) sheet.getRange(rowNum, 2).setValue(updates.residentName);
      if (updates.unitNumber !== undefined) sheet.getRange(rowNum, 3).setValue(updates.unitNumber);
      if (updates.agentResponsible !== undefined) sheet.getRange(rowNum, 4).setValue(updates.agentResponsible);
      if (updates.approvalDate !== undefined) sheet.getRange(rowNum, 5).setValue(updates.approvalDate);
      if (updates.moveInDate !== undefined) sheet.getRange(rowNum, 6).setValue(updates.moveInDate);
      if (updates.moveInStage !== undefined) sheet.getRange(rowNum, 8).setValue(updates.moveInStage);
      if (updates.checklistProgress !== undefined) sheet.getRange(rowNum, 9).setValue(updates.checklistProgress);
      if (updates.criticalItems !== undefined) sheet.getRange(rowNum, 10).setValue(updates.criticalItems);
      if (updates.leaseStatus !== undefined) sheet.getRange(rowNum, 13).setValue(updates.leaseStatus);
      if (updates.paymentStatus !== undefined) sheet.getRange(rowNum, 14).setValue(updates.paymentStatus);
      if (updates.unitPrepStatus !== undefined) sheet.getRange(rowNum, 15).setValue(updates.unitPrepStatus);
      if (updates.welcomeEmailSent !== undefined) sheet.getRange(rowNum, 16).setValue(updates.welcomeEmailSent);
      if (updates.internalNotes !== undefined) sheet.getRange(rowNum, 17).setValue(updates.internalNotes);
      
      sheet.getRange(rowNum, 18).setValue(now.toISOString());
      if (updates.lastUpdatedBy) sheet.getRange(rowNum, 19).setValue(updates.lastUpdatedBy);
      
      return { success: true };
    }
  }
  
  return { success: false, message: 'Move-in record not found' };
}

/**
 * Get urgent move-ins (within 7 days)
 */
function getUrgentMoveIns() {
  const moveIns = getAllMoveIns();
  return moveIns.filter(m => 
    m.daysUntilMoveIn !== null && 
    m.daysUntilMoveIn <= CONFIG.ALERTS.MOVEIN_WARNING_DAYS
  );
}

// =============================================================================
// SHEET: EMAIL_TEMPLATES
// =============================================================================

function getTemplatesSheet() {
  const ss = getSpreadsheet();
  let sheet = ss.getSheetByName(CONFIG.SHEETS.TEMPLATES);
  if (!sheet) {
    sheet = ss.insertSheet(CONFIG.SHEETS.TEMPLATES);
    initializeTemplatesSheet(sheet);
  }
  return sheet;
}

/**
 * Get all email templates
 */
function getAllTemplates() {
  const sheet = getTemplatesSheet();
  const data = sheet.getDataRange().getValues();
  
  if (data.length <= 1) return [];
  
  return data.slice(1).map((row, i) => ({
    rowIndex: i + 2,
    templateId: String(row[0] || ''),
    templateName: String(row[1] || ''),
    useCase: String(row[2] || ''),
    subjectLine: String(row[3] || ''),
    emailBody: String(row[4] || ''),
    placeholders: String(row[5] || ''),
    lastUpdated: row[6] ? formatDateTime(row[6]) : ''
  }));
}

/**
 * Get template by ID
 */
function getTemplateById(templateId) {
  const templates = getAllTemplates();
  return templates.find(t => 
    t.templateId.toLowerCase() === templateId.toLowerCase()
  ) || null;
}

/**
 * Generate email from template with data substitution
 */
function generateEmail(templateId, data) {
  const template = getTemplateById(templateId);
  if (!template) {
    return { success: false, message: 'Template not found' };
  }
  
  let subject = template.subjectLine;
  let body = template.emailBody;
  
  // Replace placeholders
  for (const [key, value] of Object.entries(data)) {
    const placeholder = `{{${key.toUpperCase()}}}`;
    subject = subject.split(placeholder).join(value || '');
    body = body.split(placeholder).join(value || '');
  }
  
  return {
    success: true,
    subject: subject,
    body: body,
    templateName: template.templateName
  };
}

// =============================================================================
// GOOGLE CHAT BOT HANDLERS
// =============================================================================

/**
 * Main entry point for Google Chat events
 */
function onMessage(event) {
  const message = event.message.text.trim();
  const user = event.user.displayName || 'User';
  
  // Handle slash commands
  if (message.startsWith('/')) {
    return handleSlashCommand(message, user, event);
  }
  
  // Handle @mentions or regular messages
  return handleChatMessage(message, user, event);
}

/**
 * Handle slash commands
 */
function handleSlashCommand(message, user, event) {
  const parts = message.split(' ');
  const command = parts[0].toLowerCase();
  const args = parts.slice(1).join(' ');
  
  switch (command) {
    case '/help':
      return buildHelpCard();
    
    case '/morning':
      return buildMorningBriefingCard(user);
    
    case '/app':
      return handleAppCommand(args);
    
    case '/update':
      return handleUpdateCommand(args, user);
    
    case '/movein':
      return handleMoveInCommand(args);
    
    case '/email':
      return handleEmailCommand(args);
    
    case '/urgent':
      return buildUrgentItemsCard();
    
    case '/log':
      return handleLogCommand(args, user);
    
    case '/assist':
      return handleAssistCommand(args, user);
    
    default:
      return {
        text: `Unknown command: ${command}\nType /help to see available commands.`
      };
  }
}

/**
 * Handle chat messages (non-commands)
 */
function handleChatMessage(message, user, event) {
  // Simple response for non-command messages
  return {
    text: `Hi ${user}! I'm Maple Court Assistant. Type /help to see what I can do.`
  };
}

// =============================================================================
// SLASH COMMAND HANDLERS
// =============================================================================

function handleAppCommand(args) {
  if (!args) {
    return { text: 'Usage: /app [guest_card_id or name]\nExample: /app p0000000' };
  }
  
  // Try to find by ID first
  let app = getApplicationById(args);
  
  // If not found, try by name
  if (!app) {
    const matches = getApplicationsByName(args);
    if (matches.length === 1) {
      app = matches[0];
    } else if (matches.length > 1) {
      return buildMultipleMatchesCard(matches, 'application');
    }
  }
  
  if (!app) {
    return { text: `No application found for: ${args}` };
  }
  
  return buildApplicationStatusCard(app);
}

function handleMoveInCommand(args) {
  if (!args) {
    return { text: 'Usage: /movein [guest_card_id or name]\nExample: /movein p0000000' };
  }
  
  const moveIn = getMoveInById(args);
  
  if (!moveIn) {
    return { text: `No move-in record found for: ${args}` };
  }
  
  return buildMoveInStatusCard(moveIn);
}

function handleUpdateCommand(args, user) {
  const parts = args.split(' ');
  if (parts.length < 2) {
    return { text: 'Usage: /update [guest_card_id] [new_stage]\nExample: /update p0000000 Docs Complete - Ready for Two Dots' };
  }
  
  const guestCardId = parts[0];
  const newStage = parts.slice(1).join(' ');
  
  // Validate stage
  if (!APPLICATION_STAGES.includes(newStage)) {
    return {
      text: `Invalid stage: "${newStage}"\n\nValid stages:\n${APPLICATION_STAGES.map((s, i) => `${i + 1}. ${s}`).join('\n')}`
    };
  }
  
  const result = updateApplication(guestCardId, {
    currentStage: newStage,
    lastUpdatedBy: user
  });
  
  if (result.success) {
    return {
      text: `Updated ${guestCardId} to stage: ${newStage}`
    };
  } else {
    return { text: result.message };
  }
}

function handleEmailCommand(args) {
  const parts = args.split(' ');
  if (parts.length < 2) {
    const templates = getAllTemplates();
    return {
      text: `Usage: /email [template_id] [guest_card_id]\n\nAvailable templates:\n${templates.map(t => `• ${t.templateId}: ${t.templateName}`).join('\n')}`
    };
  }
  
  const templateId = parts[0];
  const guestCardId = parts[1];
  
  // Get application data
  const app = getApplicationById(guestCardId);
  if (!app) {
    return { text: `Application not found: ${guestCardId}` };
  }
  
  // Generate email
  const result = generateEmail(templateId, {
    APPLICANT_NAME: app.applicantName,
    PROSPECT_NAME: app.applicantName,
    RESIDENT_NAME: app.applicantName,
    UNIT_NUMBER: app.unitNumber,
    UNIT: app.unitNumber,
    AGENT_NAME: app.agentAssigned
  });
  
  if (!result.success) {
    return { text: result.message };
  }
  
  return buildEmailPreviewCard(result, app);
}

function handleLogCommand(args, user) {
  if (!args) {
    return { text: 'Usage: /log [what you did]\nExample: /log Called the applicant, they will upload docs tonight' };
  }
  
  // For now, just acknowledge. Full implementation would parse and find relevant app
  return {
    text: `Logged by ${user}: "${args}"\n\nTo attach this note to an application, use:\n/app [guest_card_id] note [your note]`
  };
}

function handleAssistCommand(args, user) {
  const parts = args.split(' ');
  if (parts.length < 3) {
    return { text: 'Usage: /assist [agent] [guest_card_id] [what you did]\nExample: /assist Alex p0000000 Called about bank statements' };
  }
  
  const agent = parts[0];
  const guestCardId = parts[1];
  const action = parts.slice(2).join(' ');
  
  return {
    text: `Team assist logged!\nAgent: ${agent}\nApplication: ${guestCardId}\nAction: ${action}\nLogged by: ${user}`
  };
}

// =============================================================================
// GOOGLE CHAT CARD BUILDERS
// =============================================================================

/**
 * Build help card
 */
function buildHelpCard() {
  return {
    cardsV2: [{
      cardId: 'help-card',
      card: {
        header: {
          title: 'Maple Court Assistant Commands',
          subtitle: 'Available slash commands'
        },
        sections: [{
          widgets: [
            { textParagraph: { text: '<b>/help</b> - Show this help message' }},
            { textParagraph: { text: '<b>/morning</b> - Get today\'s briefing' }},
            { textParagraph: { text: '<b>/app [id or name]</b> - Check application status' }},
            { textParagraph: { text: '<b>/update [id] [stage]</b> - Update application stage' }},
            { textParagraph: { text: '<b>/movein [id or name]</b> - Check move-in progress' }},
            { textParagraph: { text: '<b>/email [template] [id]</b> - Generate email from template' }},
            { textParagraph: { text: '<b>/urgent</b> - Show all urgent items' }},
            { textParagraph: { text: '<b>/log [note]</b> - Quick note logging' }},
            { textParagraph: { text: '<b>/assist [agent] [id] [action]</b> - Log team assist' }}
          ]
        }]
      }
    }]
  };
}

/**
 * Build morning briefing card
 */
function buildMorningBriefingCard(userName) {
  const today = new Date();
  const dateStr = Utilities.formatDate(today, CONFIG.TIMEZONE, 'EEEE, MMMM d, yyyy');
  
  const urgentApps = getUrgentApplications();
  const urgentMoveIns = getUrgentMoveIns();
  const allApps = getAllApplications();
  const allMoveIns = getAllMoveIns();
  
  const sections = [];
  
  // Header section
  sections.push({
    widgets: [{
      decoratedText: {
        topLabel: dateStr,
        text: `Good morning, ${userName}!`
      }
    }]
  });
  
  // Urgent applications
  if (urgentApps.length > 0) {
    const urgentWidgets = urgentApps.slice(0, 3).map(app => ({
      decoratedText: {
        topLabel: `${app.applicantName} (${app.guestCardId})`,
        text: `${app.currentStage}`,
        bottomLabel: `${app.hoursSinceUpdate}h since last update`
      }
    }));
    
    sections.push({
      header: 'URGENT - Applications',
      widgets: urgentWidgets
    });
  }
  
  // Urgent move-ins
  if (urgentMoveIns.length > 0) {
    const moveInWidgets = urgentMoveIns.slice(0, 3).map(m => ({
      decoratedText: {
        topLabel: `${m.residentName} (Unit ${m.unitNumber})`,
        text: `Move-in: ${m.moveInDate}`,
        bottomLabel: `${m.daysUntilMoveIn} days - ${m.checklistProgress} complete`
      }
    }));
    
    sections.push({
      header: 'URGENT - Move-Ins',
      widgets: moveInWidgets
    });
  }
  
  // Summary
  sections.push({
    header: 'Today\'s Summary',
    widgets: [{
      decoratedText: {
        text: `Active Applications: ${allApps.length}\nUpcoming Move-Ins: ${allMoveIns.length}\nUrgent Items: ${urgentApps.length + urgentMoveIns.length}`
      }
    }]
  });
  
  return {
    cardsV2: [{
      cardId: 'morning-briefing',
      card: {
        header: {
          title: 'Morning Briefing',
          subtitle: 'Maple Court Leasing Dashboard'
        },
        sections: sections
      }
    }]
  };
}

/**
 * Build application status card
 */
function buildApplicationStatusCard(app) {
  const alertEmoji = app.alertLevel === 'URGENT' ? '🔴' : 
                     app.alertLevel === 'WARNING' ? '🟡' : '🟢';
  
  return {
    cardsV2: [{
      cardId: 'app-status',
      card: {
        header: {
          title: app.applicantName,
          subtitle: `Guest Card: ${app.guestCardId}`
        },
        sections: [
          {
            widgets: [
              {
                decoratedText: {
                  topLabel: 'Current Stage',
                  text: `${alertEmoji} ${app.currentStage}`,
                  bottomLabel: app.hoursSinceUpdate !== null ? `${app.hoursSinceUpdate}h since update` : ''
                }
              },
              {
                decoratedText: {
                  topLabel: 'Unit',
                  text: app.unitNumber || 'TBD'
                }
              },
              {
                decoratedText: {
                  topLabel: 'Agent',
                  text: app.agentAssigned || 'Unassigned'
                }
              }
            ]
          },
          {
            header: 'Documents',
            widgets: [{
              textParagraph: {
                text: app.documentsStatus || 'No document status recorded'
              }
            }]
          },
          {
            header: 'Next Action',
            widgets: [{
              textParagraph: {
                text: app.nextAction || 'Update status'
              }
            }]
          },
          {
            widgets: [{
              buttonList: {
                buttons: [
                  {
                    text: 'Generate Follow-Up Email',
                    onClick: {
                      action: {
                        function: 'generateFollowUpEmail',
                        parameters: [{ key: 'guestCardId', value: app.guestCardId }]
                      }
                    }
                  },
                  {
                    text: 'Update Status',
                    onClick: {
                      action: {
                        function: 'showUpdateDialog',
                        parameters: [{ key: 'guestCardId', value: app.guestCardId }]
                      }
                    }
                  }
                ]
              }
            }]
          }
        ]
      }
    }]
  };
}

/**
 * Build move-in status card
 */
function buildMoveInStatusCard(moveIn) {
  const alertEmoji = moveIn.alertLevel === 'PAST_DUE' ? '🔴' :
                     moveIn.alertLevel === 'URGENT' ? '🔴' :
                     moveIn.alertLevel === 'THIS_WEEK' ? '🟡' : '🟢';
  
  return {
    cardsV2: [{
      cardId: 'movein-status',
      card: {
        header: {
          title: moveIn.residentName,
          subtitle: `Unit ${moveIn.unitNumber} | ${moveIn.guestCardId}`
        },
        sections: [
          {
            widgets: [
              {
                decoratedText: {
                  topLabel: 'Move-In Date',
                  text: `${alertEmoji} ${moveIn.moveInDate}`,
                  bottomLabel: moveIn.daysUntilMoveIn !== null ? 
                    (moveIn.daysUntilMoveIn < 0 ? `${Math.abs(moveIn.daysUntilMoveIn)} days ago` : `${moveIn.daysUntilMoveIn} days away`) : ''
                }
              },
              {
                decoratedText: {
                  topLabel: 'Checklist Progress',
                  text: moveIn.checklistProgress
                }
              }
            ]
          },
          {
            header: 'Status',
            widgets: [
              {
                decoratedText: {
                  topLabel: 'Lease',
                  text: moveIn.leaseStatus || 'Not Started'
                }
              },
              {
                decoratedText: {
                  topLabel: 'Payment',
                  text: moveIn.paymentStatus || 'Awaiting'
                }
              },
              {
                decoratedText: {
                  topLabel: 'Unit Prep',
                  text: moveIn.unitPrepStatus || 'Not Scheduled'
                }
              }
            ]
          },
          {
            header: 'Critical Items',
            widgets: [{
              textParagraph: {
                text: moveIn.criticalItems || 'No critical items'
              }
            }]
          }
        ]
      }
    }]
  };
}

/**
 * Build urgent items card
 */
function buildUrgentItemsCard() {
  const urgentApps = getUrgentApplications();
  const urgentMoveIns = getUrgentMoveIns();
  
  if (urgentApps.length === 0 && urgentMoveIns.length === 0) {
    return { text: 'No urgent items! Everything is on track.' };
  }
  
  const sections = [];
  
  if (urgentApps.length > 0) {
    sections.push({
      header: `🔴 URGENT APPLICATIONS (${urgentApps.length})`,
      widgets: urgentApps.map(app => ({
        decoratedText: {
          topLabel: app.guestCardId,
          text: app.applicantName,
          bottomLabel: `${app.currentStage} - ${app.hoursSinceUpdate}h`
        }
      }))
    });
  }
  
  if (urgentMoveIns.length > 0) {
    sections.push({
      header: `🔴 URGENT MOVE-INS (${urgentMoveIns.length})`,
      widgets: urgentMoveIns.map(m => ({
        decoratedText: {
          topLabel: m.guestCardId,
          text: `${m.residentName} - Unit ${m.unitNumber}`,
          bottomLabel: `Move-in: ${m.moveInDate} (${m.daysUntilMoveIn}d)`
        }
      }))
    });
  }
  
  return {
    cardsV2: [{
      cardId: 'urgent-items',
      card: {
        header: {
          title: 'Urgent Items',
          subtitle: `${urgentApps.length + urgentMoveIns.length} items need attention`
        },
        sections: sections
      }
    }]
  };
}

/**
 * Build email preview card
 */
function buildEmailPreviewCard(email, app) {
  return {
    cardsV2: [{
      cardId: 'email-preview',
      card: {
        header: {
          title: 'Email Ready',
          subtitle: email.templateName
        },
        sections: [
          {
            widgets: [
              {
                decoratedText: {
                  topLabel: 'To',
                  text: app.applicantName
                }
              },
              {
                decoratedText: {
                  topLabel: 'Subject',
                  text: email.subject
                }
              }
            ]
          },
          {
            header: 'Email Body',
            widgets: [{
              textParagraph: {
                text: email.body.substring(0, 500) + (email.body.length > 500 ? '...' : '')
              }
            }]
          },
          {
            widgets: [{
              buttonList: {
                buttons: [
                  {
                    text: 'Copy to Clipboard',
                    onClick: {
                      action: {
                        function: 'copyEmail',
                        parameters: [
                          { key: 'subject', value: email.subject },
                          { key: 'body', value: email.body }
                        ]
                      }
                    }
                  }
                ]
              }
            }]
          }
        ]
      }
    }]
  };
}

/**
 * Build card for multiple matches
 */
function buildMultipleMatchesCard(matches, type) {
  return {
    cardsV2: [{
      cardId: 'multiple-matches',
      card: {
        header: {
          title: 'Multiple Matches Found',
          subtitle: `Found ${matches.length} ${type}s`
        },
        sections: [{
          widgets: matches.slice(0, 5).map(m => ({
            decoratedText: {
              topLabel: m.guestCardId,
              text: m.applicantName || m.residentName,
              bottomLabel: `Use: /app ${m.guestCardId}`
            }
          }))
        }]
      }
    }]
  };
}

// =============================================================================
// SCHEDULED FUNCTIONS
// =============================================================================

/**
 * Send morning briefing to Chat space
 * Set up as a daily trigger at 9 AM
 */
function sendDailyBriefing() {
  // This requires the Chat space webhook URL to be configured
  const webhookUrl = PropertiesService.getScriptProperties().getProperty('CHAT_WEBHOOK_URL');
  
  if (!webhookUrl) {
    console.log('Chat webhook URL not configured');
    return;
  }
  
  const briefing = buildMorningBriefingCard('Team');
  
  const options = {
    method: 'post',
    contentType: 'application/json',
    payload: JSON.stringify(briefing)
  };
  
  try {
    UrlFetchApp.fetch(webhookUrl, options);
    console.log('Daily briefing sent successfully');
  } catch (error) {
    console.error('Failed to send daily briefing:', error);
  }
}

/**
 * Check for alerts and notify
 */
function checkAndNotifyAlerts() {
  const webhookUrl = PropertiesService.getScriptProperties().getProperty('CHAT_WEBHOOK_URL');
  
  if (!webhookUrl) return;
  
  const urgentApps = getUrgentApplications();
  const urgentMoveIns = getUrgentMoveIns().filter(m => m.daysUntilMoveIn <= 2);
  
  if (urgentApps.length === 0 && urgentMoveIns.length === 0) return;
  
  const card = buildUrgentItemsCard();
  
  UrlFetchApp.fetch(webhookUrl, {
    method: 'post',
    contentType: 'application/json',
    payload: JSON.stringify(card)
  });
}

// =============================================================================
// HELPER FUNCTIONS
// =============================================================================

function normalizeId(id) {
  return String(id).replace(/[^a-zA-Z0-9_\-]/g, '').toLowerCase();
}

function formatDate(date) {
  if (!date) return '';
  const d = new Date(date);
  return Utilities.formatDate(d, CONFIG.TIMEZONE, 'MM/dd/yyyy');
}

function formatDateTime(date) {
  if (!date) return '';
  const d = new Date(date);
  return Utilities.formatDate(d, CONFIG.TIMEZONE, 'MM/dd/yyyy h:mm a');
}

function getAlertLevel(hoursSinceUpdate) {
  if (hoursSinceUpdate === null) return 'OK';
  if (hoursSinceUpdate > CONFIG.ALERTS.URGENT_HOURS) return 'URGENT';
  if (hoursSinceUpdate > CONFIG.ALERTS.WARNING_HOURS) return 'WARNING';
  return 'OK';
}

function getMoveInAlertLevel(daysUntilMoveIn) {
  if (daysUntilMoveIn === null) return 'OK';
  if (daysUntilMoveIn < 0) return 'PAST_DUE';
  if (daysUntilMoveIn <= CONFIG.ALERTS.MOVEIN_URGENT_DAYS) return 'URGENT';
  if (daysUntilMoveIn <= CONFIG.ALERTS.MOVEIN_WARNING_DAYS) return 'THIS_WEEK';
  return 'OK';
}

function getNextAction(stage) {
  const actions = {
    'App Received - Awaiting Documents': 'Identify employment type and request docs',
    'Docs Requested - W2': 'Follow up: Need 1mo paystubs + 3mo bank statements',
    'Docs Requested - Contractor': 'Follow up: Need tax transcripts + 3mo statements',
    'Docs Requested - Business Owner': 'Follow up: Need business + personal tax returns',
    'Docs Requested - Retired': 'Follow up: Need SSA statement + bank statements',
    'Docs Received - Partial': 'Check which documents still missing',
    'Docs Complete - Ready for Two Dots': 'Submit to Two Dots screening',
    'Two Dots - Submitted': 'Check Two Dots portal for results',
    'Two Dots - Verified': 'Prepare for manager approval',
    'Manager Review - Pending': 'Awaiting manager approval',
    'APPROVED': 'Create move-in record and send welcome email',
    'Denied': 'Send denial notification',
    'Cancelled': 'Archive application'
  };
  
  return actions[stage] || 'Update status';
}

// =============================================================================
// LEGACY COMPATIBILITY (for existing ApplicantList.html)
// =============================================================================

// Keep existing functions for backward compatibility with the move-in checklist

function getAllApplicants() {
  try {
    const sheet = getSpreadsheet().getSheetByName('Applicants');
    if (!sheet) {
      console.log('Applicants sheet not found, falling back to MOVEINS');
      // Fall back to new structure
      const moveIns = getAllMoveIns();
      return moveIns.map(m => ({
        id: m.guestCardId,
        residentName: m.residentName,
        unitNumber: m.unitNumber,
        moveInDate: m.moveInDate,
        leaseStartDate: m.approvalDate,
        lastUpdated: m.lastUpdated,
        progress: m.checklistProgress
      }));
    }
    
    const data = sheet.getDataRange().getValues();
    console.log('Applicants sheet has ' + data.length + ' rows (including header)');
    
    if (data.length <= 1) {
      console.log('No applicant data rows, returning empty array');
      return [];
    }
    
    const applicants = [];
    for (let i = 1; i < data.length; i++) {
      const row = data[i];
      // Skip empty rows
      if (!row[0]) continue;
      
      applicants.push({
        id: String(row[0]),
        residentName: String(row[1] || ''),
        unitNumber: String(row[2] || ''),
        moveInDate: row[3] ? String(row[3]) : '',
        leaseStartDate: row[4] ? String(row[4]) : '',
        lastUpdated: row[5] ? String(row[5]) : '',
        progress: String(row[6] || '0/41')
      });
    }
    
    console.log('Returning ' + applicants.length + ' applicants');
    return applicants;
  } catch (e) {
    console.error('Error in getAllApplicants:', e);
    throw new Error('Failed to load applicants: ' + e.message);
  }
}

function getApplicantData(applicantId) {
  const sheet = getSpreadsheet().getSheetByName('Applicants');
  if (!sheet) return { error: 'Applicants sheet not found' };
  
  const data = sheet.getDataRange().getValues();
  const searchId = normalizeId(applicantId);
  
  for (let i = 1; i < data.length; i++) {
    const rowId = normalizeId(data[i][0]);
    if (rowId === searchId) {
      try {
        return {
          id: String(data[i][0]),
          residentName: String(data[i][1] || ''),
          unitNumber: String(data[i][2] || ''),
          moveInDate: data[i][3] ? String(data[i][3]) : '',
          leaseStartDate: data[i][4] ? String(data[i][4]) : '',
          checkboxes: JSON.parse(data[i][7] || '{}'),
          fields: JSON.parse(data[i][8] || '{}')
        };
      } catch (e) {
        return { error: 'JSON Error: ' + e.toString() };
      }
    }
  }
  
  return { error: 'Applicant not found' };
}

function createApplicant(applicantId, residentName) {
  const sheet = getSpreadsheet().getSheetByName('Applicants');
  if (!sheet) return { success: false, message: 'Applicants sheet not found' };
  
  const data = sheet.getDataRange().getValues();
  
  for (let i = 1; i < data.length; i++) {
    if (normalizeId(data[i][0]) === normalizeId(applicantId)) {
      return { success: false, message: 'Applicant ID already exists' };
    }
  }
  
  const initialFields = { residentName: residentName || '' };
  
  sheet.appendRow([
    applicantId,
    residentName || '',
    '', '', '',
    new Date().toISOString(),
    '0/41',
    '{}',
    JSON.stringify(initialFields)
  ]);
  
  return { success: true, id: applicantId };
}

function saveApplicantData(applicantId, checkboxes, fields) {
  const sheet = getSpreadsheet().getSheetByName('Applicants');
  if (!sheet) return { success: false, message: 'Applicants sheet not found' };
  
  const data = sheet.getDataRange().getValues();
  const searchId = normalizeId(applicantId);
  
  for (let i = 1; i < data.length; i++) {
    if (normalizeId(data[i][0]) === searchId) {
      const rowNum = i + 1;
      const totalItems = 41;
      let checkedItems = 0;
      for (let key in checkboxes) {
        if (checkboxes[key]) checkedItems++;
      }
      const progress = checkedItems + '/' + totalItems;
      const timestamp = new Date().toISOString();
      
      const existingName = data[i][1];
      const existingUnit = data[i][2];
      const existingMoveIn = data[i][3];
      const existingLeaseStart = data[i][4];
      
      const newRowData = [
        fields.residentName || existingName || '',
        fields.unitNumber || existingUnit || '',
        fields.moveInDate || existingMoveIn || '',
        fields.leaseStartDate || existingLeaseStart || '',
        timestamp,
        progress,
        JSON.stringify(checkboxes),
        JSON.stringify(fields)
      ];
      
      sheet.getRange(rowNum, 2, 1, 8).setValues([newRowData]);
      
      return { success: true, progress: progress };
    }
  }
  
  return { success: false, message: 'Applicant not found' };
}

function deleteApplicant(applicantId) {
  const sheet = getSpreadsheet().getSheetByName('Applicants');
  if (!sheet) return { success: false, message: 'Applicants sheet not found' };
  
  const data = sheet.getDataRange().getValues();
  
  for (let i = 1; i < data.length; i++) {
    if (normalizeId(data[i][0]) === normalizeId(applicantId)) {
      sheet.deleteRow(i + 1);
      return { success: true };
    }
  }
  
  return { success: false, message: 'Applicant not found' };
}

function getDebugInfo() {
  try {
    const ss = getSpreadsheet();
    const sheets = ss.getSheets().map(s => s.getName());
    
    const appSheet = ss.getSheetByName(CONFIG.SHEETS.APPLICATIONS);
    const moveInSheet = ss.getSheetByName(CONFIG.SHEETS.MOVEINS);
    const templateSheet = ss.getSheetByName(CONFIG.SHEETS.TEMPLATES);
    
    return {
      spreadsheetId: ss.getId(),
      spreadsheetUrl: ss.getUrl(),
      sheets: sheets,
      applications: appSheet ? getAllApplications().length : 'Sheet not found',
      moveIns: moveInSheet ? getAllMoveIns().length : 'Sheet not found',
      templates: templateSheet ? getAllTemplates().length : 'Sheet not found'
    };
  } catch (e) {
    return { error: e.toString() };
  }
}

function diagnoseApplicant(inputId) {
  const sheet = getSpreadsheet().getSheetByName('Applicants');
  if (!sheet) return 'Applicants sheet not found';
  
  const data = sheet.getDataRange().getValues();
  const search = normalizeId(inputId);
  
  let log = ['Searching for: "' + inputId + '" (Normalized: "' + search + '")'];
  
  for (let i = 1; i < data.length; i++) {
    const raw = String(data[i][0]);
    const norm = normalizeId(raw);
    
    if (i < 5 || norm.includes(search) || search.includes(norm)) {
      log.push(`Row ${i + 1}: Raw="${raw}" | Norm="${norm}" | Match=${norm === search}`);
    }
    
    if (norm === search) {
      log.push(`*** MATCH FOUND at Row ${i + 1} ***`);
    }
  }
  
  return log.join('\n');
}

// =============================================================================
// SETUP FUNCTIONS
// =============================================================================

/**
 * Initialize the system - run this once to set up everything
 */
function initializeSystem() {
  const ss = getSpreadsheet();
  console.log('System initialized!');
  console.log('Spreadsheet URL: ' + ss.getUrl());
  
  // Ensure all sheets exist
  const sheets = ss.getSheets().map(s => s.getName());
  
  if (!sheets.includes(CONFIG.SHEETS.APPLICATIONS)) {
    const sheet = ss.insertSheet(CONFIG.SHEETS.APPLICATIONS);
    initializeApplicationsSheet(sheet);
    console.log('Created APPLICATIONS sheet');
  }
  
  if (!sheets.includes(CONFIG.SHEETS.MOVEINS)) {
    const sheet = ss.insertSheet(CONFIG.SHEETS.MOVEINS);
    initializeMoveInsSheet(sheet);
    console.log('Created MOVEINS sheet');
  }
  
  if (!sheets.includes(CONFIG.SHEETS.TEMPLATES)) {
    const sheet = ss.insertSheet(CONFIG.SHEETS.TEMPLATES);
    initializeTemplatesSheet(sheet);
    console.log('Created EMAIL_TEMPLATES sheet');
  }
  
  // Create Applicants sheet for move-in checklists
  if (!sheets.includes('Applicants')) {
    const sheet = ss.insertSheet('Applicants');
    initializeApplicantsSheet(sheet);
    console.log('Created Applicants sheet');
  }
  
  return {
    success: true,
    spreadsheetUrl: ss.getUrl(),
    sheets: ss.getSheets().map(s => s.getName())
  };
}

/**
 * Set up daily briefing trigger
 */
function setupDailyBriefingTrigger() {
  // Remove existing triggers
  const triggers = ScriptApp.getProjectTriggers();
  triggers.forEach(trigger => {
    if (trigger.getHandlerFunction() === 'sendDailyBriefing') {
      ScriptApp.deleteTrigger(trigger);
    }
  });
  
  // Create new trigger for 9 AM
  ScriptApp.newTrigger('sendDailyBriefing')
    .timeBased()
    .atHour(CONFIG.BRIEFING_HOUR)
    .everyDays(1)
    .inTimezone(CONFIG.TIMEZONE)
    .create();
  
  console.log('Daily briefing trigger set for ' + CONFIG.BRIEFING_HOUR + ':00 ' + CONFIG.TIMEZONE);
}

/**
 * Set webhook URL for Chat notifications
 */
function setChatWebhookUrl(url) {
  PropertiesService.getScriptProperties().setProperty('CHAT_WEBHOOK_URL', url);
  console.log('Chat webhook URL saved');
}

/**
 * Test function to verify all sheets exist and functions work
 */
function testSystem() {
  console.log('=== Maple Court System Test ===');
  
  const ss = getSpreadsheet();
  console.log('✓ Spreadsheet found: ' + ss.getUrl());
  
  const sheets = ss.getSheets().map(s => s.getName());
  console.log('✓ Sheets: ' + sheets.join(', '));
  
  // Test required sheets
  const requiredSheets = ['APPLICATIONS', 'MOVEINS', 'EMAIL_TEMPLATES', 'Applicants'];
  requiredSheets.forEach(name => {
    if (sheets.includes(name)) {
      console.log('  ✓ ' + name + ' exists');
    } else {
      console.log('  ✗ ' + name + ' MISSING!');
    }
  });
  
  // Test getAllApplicants
  try {
    const applicants = getAllApplicants();
    console.log('✓ getAllApplicants() returned ' + applicants.length + ' items');
  } catch (e) {
    console.log('✗ getAllApplicants() failed: ' + e.message);
  }
  
  // Test getAllApplications
  try {
    const applications = getAllApplications();
    console.log('✓ getAllApplications() returned ' + applications.length + ' items');
  } catch (e) {
    console.log('✗ getAllApplications() failed: ' + e.message);
  }
  
  // Test getAllMoveIns
  try {
    const moveIns = getAllMoveIns();
    console.log('✓ getAllMoveIns() returned ' + moveIns.length + ' items');
  } catch (e) {
    console.log('✗ getAllMoveIns() failed: ' + e.message);
  }
  
  // Test getAllTemplates
  try {
    const templates = getAllTemplates();
    console.log('✓ getAllTemplates() returned ' + templates.length + ' templates');
  } catch (e) {
    console.log('✗ getAllTemplates() failed: ' + e.message);
  }
  
  console.log('=== Test Complete ===');
  
  return {
    success: true,
    spreadsheetUrl: ss.getUrl(),
    sheets: sheets,
    counts: {
      applicants: getAllApplicants().length,
      applications: getAllApplications().length,
      moveIns: getAllMoveIns().length,
      templates: getAllTemplates().length
    }
  };
}
