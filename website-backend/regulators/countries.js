'use strict';
// Regulator dataset for every country. Built by tools/build-regulators.js into
// src/regulators.json (served by the API and embedded in the website pop-up).
//
// Row format: [regulator, control / reference, requirement, modules]
// modules: c Cybersecurity · o OT and ICS · p Privacy · b Business Continuity · t Preparedness Testing
//
// Guidance only, not legal advice. Deadlines are given only where the law sets
// a clear one; otherwise the requirement is worded generally. Review yearly.

// ---------- helpers ----------
const P = (auth, law, req) => [auth, law, req || 'Notify the authority, and affected individuals where required, of personal data breaches.', 'p'];
const C = (agency, ref, req) => [agency, ref, req || 'Report significant cyber incidents to the national CERT and keep a tested incident response capability.', 'c'];
const B = (bank, ref, req) => [bank, ref || 'IT risk and business continuity guidelines', req || 'Banks and other licensed financial firms must maintain and regularly test business continuity and incident response plans.', 'c,b'];
const NOLAW = (body, note) => [body, note || 'No comprehensive data protection law in force', 'Apply sector privacy rules and international good practice; plan breach response before a law requires it.', 'p'];

// EU / EEA member state: national DPA (GDPR), NIS2 authority/CSIRT, financial supervisor (DORA).
const eu = (n, dpa, nis, fin, nisRef) => ({
  n,
  r: [
    [dpa, 'GDPR Article 33', 'Notify the supervisory authority within 72 hours of becoming aware of a personal data breach.', 'p'],
    [nis, nisRef || 'NIS2 (national transposition)', 'Essential and important entities: early warning within 24 hours, incident notification within 72 hours, final report within one month.', 'c,o'],
    [fin, 'DORA', 'Financial entities must report major ICT incidents and run digital operational resilience testing, including scenario-based tests.', 'c,b']
  ]
});
const eea = (n, dpa, nis, fin, nisRef) => {
  const e = eu(n, dpa, nis, fin, nisRef || 'NIS / Digital security legislation');
  e.r[1][2] = 'Operators of essential services must report significant incidents to the national authority without undue delay.';
  e.r[2] = [fin, 'ICT and operational risk regulation (DORA via EEA)', 'Financial institutions must manage ICT risk, report major incidents and test continuity plans.', 'c,b'];
  return e;
};

const C_ = {
  // ---------------- European Union ----------------
  AT: eu('Austria', 'Datenschutzbehörde (DSB)', 'CERT.at / Federal Ministry of the Interior', 'FMA'),
  BE: eu('Belgium', 'Data Protection Authority (APD-GBA)', 'Centre for Cybersecurity Belgium (CCB)', 'NBB / FSMA', 'NIS2 Law of 26 April 2024'),
  BG: eu('Bulgaria', 'Commission for Personal Data Protection', 'National CSIRT / Ministry of e-Government', 'Bulgarian National Bank / FSC'),
  HR: eu('Croatia', 'Personal Data Protection Agency (AZOP)', 'National CERT / ZSIS', 'HNB / HANFA', 'Cybersecurity Act 2024'),
  CY: eu('Cyprus', 'Commissioner for Personal Data Protection', 'Digital Security Authority / CSIRT-CY', 'Central Bank of Cyprus / CySEC'),
  CZ: eu('Czechia', 'Office for Personal Data Protection (ÚOOÚ)', 'NÚKIB', 'Czech National Bank', 'Cybersecurity Act 2025'),
  DK: eu('Denmark', 'Datatilsynet', 'Danish Agency for Digital Resilience (CFCS)', 'Finanstilsynet'),
  EE: eu('Estonia', 'Data Protection Inspectorate (AKI)', 'Information System Authority (RIA / CERT-EE)', 'Finantsinspektsioon', 'Cybersecurity Act'),
  FI: eu('Finland', 'Data Protection Ombudsman', 'Traficom NCSC-FI', 'FIN-FSA', 'Cybersecurity Act 2025'),
  FR: eu('France', 'CNIL', 'ANSSI / CERT-FR', 'ACPR / AMF'),
  DE: eu('Germany', 'BfDI and state data protection authorities', 'BSI', 'BaFin', 'NIS2 Implementation Act (BSIG)'),
  GR: eu('Greece', 'Hellenic Data Protection Authority', 'National Cybersecurity Authority', 'Bank of Greece / HCMC', 'Law 5160/2024'),
  HU: eu('Hungary', 'NAIH', 'National Cyber Security Center (NKI)', 'Magyar Nemzeti Bank', 'Act LXIX of 2024'),
  IE: eu('Ireland', 'Data Protection Commission', 'NCSC Ireland', 'Central Bank of Ireland'),
  IT: eu('Italy', 'Garante per la protezione dei dati personali', 'National Cybersecurity Agency (ACN)', 'Banca d’Italia / CONSOB', 'Legislative Decree 138/2024'),
  LV: eu('Latvia', 'Data State Inspectorate', 'CERT.LV', 'Latvijas Banka', 'National Cybersecurity Law'),
  LT: eu('Lithuania', 'State Data Protection Inspectorate', 'National Cyber Security Centre (NKSC)', 'Bank of Lithuania', 'Law on Cybersecurity'),
  LU: eu('Luxembourg', 'CNPD', 'ILR / GOVCERT.LU', 'CSSF / CAA'),
  MT: eu('Malta', 'Information and Data Protection Commissioner', 'CSIRTMalta / NCC', 'MFSA'),
  NL: eu('Netherlands', 'Autoriteit Persoonsgegevens', 'NCSC-NL', 'DNB / AFM', 'Cyberbeveiligingswet'),
  PL: eu('Poland', 'UODO', 'CERT Polska / CSIRT GOV / CSIRT MON', 'KNF', 'National Cybersecurity System Act'),
  PT: eu('Portugal', 'CNPD', 'Centro Nacional de Cibersegurança (CNCS)', 'Banco de Portugal / CMVM'),
  RO: eu('Romania', 'ANSPDCP', 'National Cyber Security Directorate (DNSC)', 'BNR / ASF', 'GEO 155/2024'),
  SK: eu('Slovakia', 'Office for Personal Data Protection', 'National Security Authority (NBÚ) / SK-CERT', 'Národná banka Slovenska', 'Cybersecurity Act'),
  SI: eu('Slovenia', 'Information Commissioner', 'SI-CERT / URSIV', 'Banka Slovenije', 'Information Security Act 2025'),
  ES: eu('Spain', 'AEPD', 'INCIBE-CERT / CCN-CERT', 'Banco de España / CNMV'),
  SE: eu('Sweden', 'IMY', 'CERT-SE / MSB', 'Finansinspektionen', 'Cybersecurity Act 2025'),
  // ---------------- EEA / EFTA ----------------
  NO: eea('Norway', 'Datatilsynet', 'NSM / NorCERT', 'Finanstilsynet', 'Digital Security Act'),
  IS: eea('Iceland', 'Persónuvernd', 'CERT-IS', 'Central Bank of Iceland'),
  LI: eea('Liechtenstein', 'Datenschutzstelle', 'Stabsstelle Cyber-Sicherheit', 'FMA Liechtenstein'),
  CH: { n: 'Switzerland', r: [
    P('FDPIC', 'Federal Act on Data Protection (revFADP)', 'Notify the FDPIC as soon as possible of a breach likely to cause a high risk to the people concerned.'),
    C('National Cyber Security Centre (BACS)', 'Information Security Act · reporting obligation', 'Critical infrastructure operators must report cyberattacks to BACS within 24 hours of discovery.'),
    ['FINMA', 'Circular 2023/1 Operational risks and resilience', 'Banks must define critical functions, set disruption tolerances and test operational resilience.', 'c,b']
  ] },

  // ---------------- Rest of Europe ----------------
  UA: { n: 'Ukraine', r: [
    P('Ukrainian Parliament Commissioner for Human Rights', 'Law on Personal Data Protection', 'Personal data processors must protect data and inform the Commissioner where the law requires.'),
    C('CERT-UA / State Service of Special Communications', 'Law on the Basic Principles of Cybersecurity', 'Critical infrastructure operators must report cyber incidents to CERT-UA and run cyber protection programmes.'),
    B('National Bank of Ukraine', 'Cyber protection and information security regulations')
  ] },
  RS: { n: 'Serbia', r: [
    P('Commissioner for Information of Public Importance and PDP', 'Law on Personal Data Protection 2018', 'Notify the Commissioner within 72 hours of becoming aware of a personal data breach.'),
    C('RATEL National CERT / Ministry of Information', 'Law on Information Security', 'ICT systems of special importance must report incidents that significantly affect security.'),
    B('National Bank of Serbia', 'Decision on minimum standards of information system management')
  ] },
  ME: { n: 'Montenegro', r: [
    P('Agency for Personal Data Protection and Free Access', 'Law on Personal Data Protection'),
    C('CIRT.ME / Cybersecurity Agency', 'Law on Information Security'),
    B('Central Bank of Montenegro')
  ] },
  MK: { n: 'North Macedonia', r: [
    P('Personal Data Protection Agency', 'Law on Personal Data Protection 2020', 'Notify the Agency within 72 hours of becoming aware of a personal data breach.'),
    C('MKD-CIRT', 'Law on Electronic Communications · national cybersecurity strategy'),
    B('National Bank of the Republic of North Macedonia')
  ] },
  AL: { n: 'Albania', r: [
    P('Information and Data Protection Commissioner (IDP)', 'Law 124/2024 on Personal Data Protection', 'Notify the Commissioner within 72 hours of becoming aware of a personal data breach.'),
    C('National Cyber Security Authority (AKSK)', 'Law 25/2024 on Cybersecurity', 'Critical and important infrastructure must report significant cyber incidents to AKSK.'),
    B('Bank of Albania')
  ] },
  BA: { n: 'Bosnia and Herzegovina', r: [
    P('Personal Data Protection Agency', 'Law on Personal Data Protection'),
    C('CERT RS / state and entity CERTs', 'Information security legislation'),
    B('Central Bank / FBA and ABRS banking agencies')
  ] },
  XK: { n: 'Kosovo', r: [
    P('Information and Privacy Agency', 'Law 06/L-082 on Personal Data Protection', 'Notify the Agency within 72 hours of becoming aware of a personal data breach.'),
    C('KOS-CERT / Cyber Security Agency', 'Law on Cyber Security 2023'),
    B('Central Bank of the Republic of Kosovo')
  ] },
  MD: { n: 'Moldova', r: [
    P('National Center for Personal Data Protection', 'Law 133/2011 on Personal Data Protection'),
    C('Cybersecurity Agency / CERT-GOV-MD', 'Law 48/2023 on Cybersecurity', 'Service providers in scope must notify significant cyber incidents to the national authority.'),
    B('National Bank of Moldova')
  ] },
  BY: { n: 'Belarus', r: [
    P('National Personal Data Protection Center', 'Law 99-Z on Personal Data Protection', 'Notify the Center immediately, and no later than 3 working days, after detecting a breach.'),
    C('Operational-Analytical Center (OAC) / CERT.BY', 'Information security regulations'),
    B('National Bank of the Republic of Belarus')
  ] },
  RU: { n: 'Russia', r: [
    P('Roskomnadzor', 'Federal Law 152-FZ on Personal Data', 'Notify Roskomnadzor within 24 hours of an unlawful disclosure, with full results within 72 hours.'),
    C('NCCCI / FSB (GosSOPKA)', 'Federal Law 187-FZ on Critical Information Infrastructure', 'Critical information infrastructure owners must report computer incidents to GosSOPKA within set deadlines.'),
    B('Bank of Russia', 'Regulations 683-P · 716-P · 787-P')
  ] },
  GE: { n: 'Georgia', r: [
    P('Personal Data Protection Service', 'Law on Personal Data Protection 2023', 'Notify the Service within 72 hours of a breach unless it is unlikely to cause harm.'),
    C('Digital Governance Agency / CERT.GOV.GE', 'Law on Information Security'),
    B('National Bank of Georgia', 'Cyber security framework for financial institutions')
  ] },
  AM: { n: 'Armenia', r: [
    P('Personal Data Protection Agency', 'Law on Protection of Personal Data'),
    C('CERT AM / National Security Service', 'Law on Cybersecurity'),
    B('Central Bank of Armenia')
  ] },
  AZ: { n: 'Azerbaijan', r: [
    P('Ministry of Digital Development and Transport', 'Law on Personal Data'),
    C('CERT.AZ / State Service of Special Communication', 'Information security regulations'),
    B('Central Bank of Azerbaijan')
  ] },
  TR: { n: 'Türkiye', r: [
    P('KVKK (Personal Data Protection Authority)', 'Law 6698 (KVKK)', 'Notify the Board within 72 hours of learning of a personal data breach.'),
    C('Cybersecurity Presidency / USOM', 'Cybersecurity Law 7545 (2025)', 'Report cyber incidents to the authority and keep security operations and response capability.'),
    B('BDDK (Banking Regulation and Supervision Agency)', 'Regulation on information systems and electronic banking')
  ] },
  IM: { n: 'Isle of Man', r: [
    P('Information Commissioner', 'Data Protection (Application of GDPR) Order 2018', 'Notify the Commissioner within 72 hours of becoming aware of a reportable breach.'),
    C('Isle of Man CSC (Cyber Security Centre)', 'National cyber security strategy'),
    B('Isle of Man Financial Services Authority')
  ] },
  JE: { n: 'Jersey', r: [
    P('Jersey Office of the Information Commissioner', 'Data Protection (Jersey) Law 2018', 'Notify the Commissioner within 72 hours of becoming aware of a reportable breach.'),
    C('CERT.JE', 'National cyber security strategy'),
    B('Jersey Financial Services Commission', 'Codes of practice: operational resilience')
  ] },
  GG: { n: 'Guernsey', r: [
    P('Office of the Data Protection Authority', 'Data Protection (Bailiwick of Guernsey) Law 2017', 'Notify the ODPA within 72 hours of becoming aware of a breach.'),
    C('Guernsey States cyber security function', 'National cyber security strategy'),
    B('Guernsey Financial Services Commission', 'Cyber Security Rules 2021')
  ] },
  GI: { n: 'Gibraltar', r: [
    P('Gibraltar Regulatory Authority', 'Gibraltar GDPR · Data Protection Act 2004', 'Notify the GRA within 72 hours of becoming aware of a reportable breach.'),
    C('Gibraltar Regulatory Authority', 'Civil Contingencies Act · NIS Regulations'),
    B('Gibraltar Financial Services Commission')
  ] },
  AD: { n: 'Andorra', r: [
    P('Andorran Data Protection Agency (APDA)', 'Law 29/2021 on Personal Data Protection', 'Notify the APDA within 72 hours of becoming aware of a personal data breach.'),
    C('Andorran Cybersecurity Agency', 'Law on Cybersecurity'),
    B('AFA (Andorran Financial Authority)')
  ] },
  MC: { n: 'Monaco', r: [
    P('APDP (Personal Data Protection Authority)', 'Law 1.565 of 2024', 'Notify the APDP within 72 hours of becoming aware of a personal data breach.'),
    C('AMSN (Monaco Digital Security Agency)', 'Law 1.435 on digital security'),
    B('CCAF / French ACPR (banking supervision)')
  ] },
  SM: { n: 'San Marino', r: [
    P('Data Protection Authority', 'Law 171/2018', 'Notify the Authority within 72 hours of becoming aware of a personal data breach.'),
    C('Cybersecurity Authority', 'National cybersecurity legislation'),
    B('Central Bank of the Republic of San Marino')
  ] },
  VA: { n: 'Vatican City', r: [
    NOLAW('Governorate of Vatican City State', 'Internal data protection norms'),
    C('Directorate of Telecommunications and IT', 'Internal security norms'),
    B('Supervisory and Financial Information Authority (ASIF)')
  ] },

  // ---------------- Americas ----------------
  MX: { n: 'Mexico', r: [
    P('Secretaría Anticorrupción y Buen Gobierno', 'LFPDPPP 2025', 'Inform affected data subjects without delay of breaches that significantly affect their rights.'),
    C('CERT-MX / Guardia Nacional', 'National cybersecurity policy'),
    B('CNBV / Banco de México', 'CUB (banking rules) · operational continuity requirements')
  ] },
  BR: { n: 'Brazil', r: [
    P('ANPD', 'LGPD · Resolution CD/ANPD 15/2024', 'Notify the ANPD and data subjects within 3 working days of learning of a relevant security incident.'),
    C('CTIR Gov / GSI', 'National Cybersecurity Policy (PNCiber)'),
    ['Banco Central do Brasil', 'Resolution CMN 4,893 · BCB 85', 'Keep a cybersecurity policy, incident response plan and tested business continuity for relevant services.', 'c,b']
  ] },
  AR: { n: 'Argentina', r: [
    P('AAIP (Agency for Access to Public Information)', 'Law 25.326 · AAIP Resolution 47/2018'),
    C('National Directorate of Cybersecurity / CERT.ar', 'National Cybersecurity Strategy'),
    B('BCRA (Central Bank)', 'Communications on IT and cyber risk management')
  ] },
  CL: { n: 'Chile', r: [
    P('Personal Data Protection Agency', 'Law 21.719 on Personal Data Protection', 'Report security breaches to the Agency without undue delay, and to data subjects where required.'),
    C('ANCI / CSIRT Nacional', 'Framework Cybersecurity Law 21.663', 'Essential services must send an early alert within 3 hours of a significant incident, followed by fuller reports.'),
    B('CMF (Financial Market Commission)', 'RAN 20-10 information security and cybersecurity')
  ] },
  CO: { n: 'Colombia', r: [
    P('SIC (Superintendence of Industry and Commerce)', 'Law 1581/2012', 'Report security incidents to the SIC within 15 business days of detecting them.'),
    C('colCERT / ColCERT-MinTIC', 'CONPES 3995 national digital trust and security policy'),
    B('SFC (Financial Superintendence)', 'External Circular 007/2018 · 033/2020')
  ] },
  PE: { n: 'Peru', r: [
    P('National Authority for Personal Data Protection', 'Law 29733 · Supreme Decree 016-2024-JUS', 'Notify the Authority within 48 hours of becoming aware of a personal data breach.'),
    C('National Digital Security Center (PCM)', 'Emergency Decree 007-2020 Digital Trust Framework', 'Digital service providers must report digital security incidents to the National Center.'),
    B('SBS (Superintendence of Banking, Insurance and AFP)', 'Resolution 504-2021 information security and cybersecurity')
  ] },
  EC: { n: 'Ecuador', r: [
    P('Superintendence of Personal Data Protection', 'Organic Law on Personal Data Protection 2021', 'Notify the authority within 5 days of becoming aware of a personal data breach.'),
    C('EcuCERT (ARCOTEL)', 'Organic Law on Digital Transformation'),
    B('Superintendence of Banks', 'Operational risk and information security standards')
  ] },
  BO: { n: 'Bolivia', r: [
    NOLAW('AGETIC', 'Constitutional habeas data · no general data protection law'),
    C('CGII / AGETIC', 'Information security plan for public entities'),
    B('ASFI (Financial System Supervisory Authority)', 'Regulation on information security management')
  ] },
  PY: { n: 'Paraguay', r: [
    P('MITIC / data protection authority', 'Personal Data Protection Law (2025)'),
    C('CERT-PY (MITIC)', 'National Cybersecurity Plan'),
    B('Banco Central del Paraguay', 'Information security and business continuity regulations')
  ] },
  UY: { n: 'Uruguay', r: [
    P('URCDP (Personal Data Regulatory and Control Unit)', 'Law 18.331 · Decree 64/020', 'Notify the URCDP within 72 hours of becoming aware of a breach.'),
    C('CERTuy (AGESIC)', 'Decree 66/025 on cybersecurity', 'Report security incidents to CERTuy and keep an incident management process.'),
    B('Banco Central del Uruguay', 'Compilation of standards: information technology and business continuity')
  ] },
  VE: { n: 'Venezuela', r: [
    NOLAW('SUSCERTE', 'Constitutional habeas data · no general data protection law'),
    C('VenCERT (SUSCERTE)', 'Law on Information Infrastructure'),
    B('SUDEBAN (Superintendence of Banking)', 'Technology risk management standards')
  ] },
  GY: { n: 'Guyana', r: [
    P('Data Protection Commissioner', 'Data Protection Act 2023'),
    C('Guyana National CIRT', 'Cybercrime Act 2018'),
    B('Bank of Guyana', 'Supervision guidelines on business continuity')
  ] },
  SR: { n: 'Suriname', r: [
    NOLAW('Ministry of Justice and Police'),
    C('SURCSIRT', 'National cybersecurity policy'),
    B('Centrale Bank van Suriname')
  ] },
  PA: { n: 'Panama', r: [
    P('ANTAI', 'Law 81/2019 · Executive Decree 285/2021', 'Notify ANTAI and data subjects within 72 hours of becoming aware of a breach.'),
    C('CSIRT Panamá (AIG)', 'National Cybersecurity Strategy'),
    B('Superintendencia de Bancos de Panamá', 'Agreement 3-2012 · 6-2011 technology and continuity risk')
  ] },
  CR: { n: 'Costa Rica', r: [
    P('PRODHAB', 'Law 8968', 'Report security breaches to PRODHAB and affected people within 5 business days.'),
    C('CSIRT-CR (MICITT)', 'National Cybersecurity Strategy'),
    B('SUGEF / CONASSIF', 'Regulation on information technology management')
  ] },
  GT: { n: 'Guatemala', r: [
    NOLAW('Ministry of Interior', 'Law on Access to Public Information · no general data protection law'),
    C('CSIRT-GT', 'National Cybersecurity Strategy'),
    B('Superintendencia de Bancos', 'Technology risk management regulation')
  ] },
  HN: { n: 'Honduras', r: [
    NOLAW('Institute for Access to Public Information (IAIP)'),
    C('CSIRT-HN / national cybersecurity unit', 'National cybersecurity strategy'),
    B('CNBS (National Banking and Insurance Commission)', 'Technology risk management standards')
  ] },
  SV: { n: 'El Salvador', r: [
    P('Cybersecurity and Data Protection Agency', 'Personal Data Protection Law 2024'),
    C('National Cybersecurity Agency', 'Cybersecurity and Information Security Law 2024', 'Critical operators must report cyber incidents to the Agency and keep response plans.'),
    B('Superintendencia del Sistema Financiero', 'Technology risk management standards (NRP)')
  ] },
  NI: { n: 'Nicaragua', r: [
    P('Personal Data Protection Directorate', 'Law 787 on Personal Data Protection'),
    C('TELCOR', 'Special Law on Cybercrime'),
    B('SIBOIF (Superintendence of Banks)', 'Technology risk management standards')
  ] },
  BZ: { n: 'Belize', r: [
    P('Information Commissioner', 'Data Protection Act 2021'),
    C('National CIRT', 'Cybercrime Act 2020'),
    B('Central Bank of Belize')
  ] },
  CU: { n: 'Cuba', r: [
    P('Ministry of Communications', 'Law 149/2022 on Personal Data Protection'),
    C('OSRI / Ministry of Communications', 'Decree-Law 35 and cybersecurity regulations'),
    B('Banco Central de Cuba')
  ] },
  DO: { n: 'Dominican Republic', r: [
    P('Ministry of Industry and Commerce / courts', 'Law 172-13 on Personal Data Protection'),
    C('National Cybersecurity Center (CNCS) / CSIRT-RD', 'Decree 230-18 · National Cybersecurity Strategy'),
    B('Superintendencia de Bancos', 'Cybersecurity and information security regulation')
  ] },
  HT: { n: 'Haiti', r: [
    NOLAW('CONATEL'),
    C('CONATEL', 'Telecommunications regulations'),
    B('Banque de la République d’Haïti')
  ] },
  JM: { n: 'Jamaica', r: [
    P('Information Commissioner', 'Data Protection Act 2020', 'Notify the Commissioner within 72 hours of becoming aware of a security breach.'),
    C('JaCIRT', 'Cybercrimes Act 2015'),
    B('Bank of Jamaica', 'Cyber resilience and business continuity standards')
  ] },
  TT: { n: 'Trinidad and Tobago', r: [
    P('Office of the Information Commissioner', 'Data Protection Act 2011 (partly in force)'),
    C('TT-CSIRT', 'National cyber security strategy'),
    B('Central Bank of Trinidad and Tobago', 'Cybersecurity guideline for financial institutions')
  ] },
  BB: { n: 'Barbados', r: [
    P('Data Protection Commissioner', 'Data Protection Act 2019', 'Notify the Commissioner within 72 hours of becoming aware of a personal data breach.'),
    C('CIRT-BB', 'Computer Misuse Act'),
    B('Central Bank of Barbados / FSC', 'Cyber security and business continuity guidelines')
  ] },
  BS: { n: 'Bahamas', r: [
    P('Data Protection Commissioner', 'Data Protection (Privacy of Personal Information) Act'),
    C('National CSIRT', 'Computer Misuse Act'),
    B('Central Bank of The Bahamas', 'Guidelines on cyber security and business continuity')
  ] },
  AG: { n: 'Antigua and Barbuda', r: [P('Information Commissioner', 'Data Protection Act 2013'), C('National CIRT', 'Electronic Crimes Act'), B('Eastern Caribbean Central Bank')] },
  DM: { n: 'Dominica', r: [NOLAW('Ministry of Governance'), C('National ICT unit', 'Electronic Crimes Act'), B('Eastern Caribbean Central Bank')] },
  GD: { n: 'Grenada', r: [P('Data Protection Commissioner', 'Data Protection Act 2023'), C('National ICT unit', 'Electronic Crimes Act'), B('Eastern Caribbean Central Bank')] },
  KN: { n: 'Saint Kitts and Nevis', r: [P('Data Protection Commissioner', 'Data Protection Act 2018'), C('National ICT unit', 'Electronic Crimes Act'), B('Eastern Caribbean Central Bank')] },
  LC: { n: 'Saint Lucia', r: [P('Data Protection Commissioner', 'Data Protection Act 2011'), C('National ICT unit', 'Computer Misuse Act'), B('Eastern Caribbean Central Bank')] },
  VC: { n: 'Saint Vincent and the Grenadines', r: [P('Data Protection Commissioner', 'Privacy Act 2003'), C('National ICT unit', 'Cybercrime Act 2016'), B('Eastern Caribbean Central Bank')] },
  BM: { n: 'Bermuda', r: [
    P('Privacy Commissioner', 'Personal Information Protection Act 2016', 'Notify the Privacy Commissioner and affected individuals of a breach without undue delay.'),
    C('Bermuda Cyber Security Unit (CIRT)', 'Cybersecurity Act 2024'),
    B('Bermuda Monetary Authority', 'Operational Cyber Risk Management Code')
  ] },
  KY: { n: 'Cayman Islands', r: [
    P('Ombudsman', 'Data Protection Act 2017', 'Notify the Ombudsman and affected individuals within 5 days of becoming aware of a breach.'),
    C('Cayman CERT / OfReg', 'Information and communications technology law'),
    B('CIMA', 'Rule and Guidance on Cybersecurity for Regulated Entities')
  ] },
  VG: { n: 'British Virgin Islands', r: [P('Information Commissioner', 'Data Protection Act 2021'), C('National cybersecurity unit', 'Computer Misuse and Cybercrime Act'), B('BVI Financial Services Commission', 'Regulatory Code: cyber security and business continuity')] },
  TC: { n: 'Turks and Caicos Islands', r: [NOLAW('Telecommunications Commission'), C('Telecommunications Commission', 'Computer Misuse Ordinance'), B('Financial Services Commission')] },
  AW: { n: 'Aruba', r: [P('Personal data supervisory committee', 'National Ordinance on Personal Data Protection'), C('Aruba CSIRT', 'National cyber security policy'), B('Centrale Bank van Aruba')] },
  CW: { n: 'Curaçao', r: [P('Personal data supervisory committee', 'National Ordinance on Personal Data Protection'), C('CSIRT Curaçao', 'National cyber security policy'), B('Central Bank of Curaçao and Sint Maarten')] },
  SX: { n: 'Sint Maarten', r: [P('Personal data supervisory committee', 'National Ordinance on Personal Data Protection'), C('Bureau of Telecommunications and Post', 'National cyber security policy'), B('Central Bank of Curaçao and Sint Maarten')] },

  // ---------------- Middle East ----------------
  QA: { n: 'Qatar', r: [
    P('National Cyber Security Agency (NDPO)', 'Law 13/2016 (PDPPL)', 'Notify the authority and affected individuals within 72 hours of a breach that may cause serious harm.'),
    C('National Cyber Security Agency (NCSA)', 'National Information Assurance Standard', 'Report cyber incidents to Q-CERT and maintain tested incident response.'),
    B('Qatar Central Bank', 'Technology risk and business continuity regulations')
  ] },
  BH: { n: 'Bahrain', r: [
    P('Personal Data Protection Authority', 'Law 30/2018 (PDPL)'),
    C('National Cyber Security Centre', 'Cybersecurity Law', 'Critical national infrastructure must report incidents to the NCSC.'),
    B('Central Bank of Bahrain', 'Rulebook OM module: cyber security and business continuity')
  ] },
  KW: { n: 'Kuwait', r: [
    P('CITRA', 'Data Privacy Protection Regulation 2024', 'Service providers must notify CITRA within 72 hours of a personal data breach.'),
    C('National Cyber Security Center', 'National Cybersecurity Framework'),
    B('Central Bank of Kuwait', 'Cyber Security Framework for Kuwaiti banks')
  ] },
  OM: { n: 'Oman', r: [
    P('Ministry of Transport, Communications and IT', 'Royal Decree 6/2022 (PDPL)', 'Notify the Ministry within 72 hours of becoming aware of a breach.'),
    C('Oman CERT / Cyber Defense Centre', 'Cybersecurity regulations'),
    B('Central Bank of Oman', 'Cyber security and business continuity regulations')
  ] },
  JO: { n: 'Jordan', r: [
    P('Personal Data Protection Council', 'Law 24/2023 on Personal Data Protection', 'Notify the Unit within 72 hours of becoming aware of a breach.'),
    C('National Cyber Security Center', 'Cybersecurity Law 16/2019'),
    B('Central Bank of Jordan', 'Cyber risk instructions')
  ] },
  IL: { n: 'Israel', r: [
    P('Privacy Protection Authority', 'Protection of Privacy Law (Amendment 13) · Data Security Regulations 2017', 'Report severe security incidents to the Authority immediately.'),
    C('Israel National Cyber Directorate (INCD)', 'National cyber defence directives'),
    B('Bank of Israel', 'Directive 361 cyber defence management · Directive 355 BCM')
  ] },
  PS: { n: 'Palestine', r: [NOLAW('Ministry of Telecom and Digital Economy'), C('PalCERT', 'Decree-Law on Cybercrime'), B('Palestine Monetary Authority')] },
  LB: { n: 'Lebanon', r: [
    P('Ministry of Economy and Trade', 'Law 81/2018 on Electronic Transactions and Personal Data'),
    C('National cybersecurity authority', 'National Cyber Security Strategy'),
    B('Banque du Liban', 'Basic Circulars on cybersecurity and BCP')
  ] },
  SY: { n: 'Syria', r: [NOLAW('Ministry of Communications'), C('National Agency for Network Services', 'Cybercrime law'), B('Central Bank of Syria')] },
  IQ: { n: 'Iraq', r: [NOLAW('Ministry of Communications'), C('National cybersecurity centre', 'National cybersecurity strategy'), B('Central Bank of Iraq', 'Cyber security and continuity instructions')] },
  IR: { n: 'Iran', r: [NOLAW('Ministry of ICT'), C('MAHER (national CERT)', 'Computer Crimes Law'), B('Central Bank of Iran')] },
  YE: { n: 'Yemen', r: [NOLAW('Ministry of Telecommunications'), C('National ICT authority', 'Telecommunications regulations'), B('Central Bank of Yemen')] },

  // ---------------- Asia ----------------
  CN: { n: 'China', r: [
    P('Cyberspace Administration of China (CAC)', 'PIPL', 'Take remedial action immediately and notify the regulator and affected individuals of a breach.'),
    C('CAC / CNCERT', 'National Cybersecurity Incident Reporting Measures (2025)', 'Report major cybersecurity incidents to the regulator within 4 hours (1 hour for critical infrastructure).'),
    B('PBOC / NFRA', 'Business continuity and IT risk guidelines for banking')
  ] },
  JP: { n: 'Japan', r: [
    P('Personal Information Protection Commission (PPC)', 'APPI', 'Send a preliminary report promptly (about 3–5 days) and a full report within 30 days (60 for malicious attacks).'),
    C('National Cybersecurity Office (NCO) / JPCERT/CC', 'Active Cyber Defense Act 2025 · Basic Act on Cybersecurity', 'Critical infrastructure operators must report specified cyber incidents to the government.'),
    B('Financial Services Agency', 'Cybersecurity guidelines for the financial sector')
  ] },
  KR: { n: 'South Korea', r: [
    P('Personal Information Protection Commission (PIPC)', 'PIPA', 'Notify the PIPC and data subjects within 72 hours of becoming aware of a breach.'),
    C('KISA / Ministry of Science and ICT', 'Network Act', 'Report infringement incidents to KISA within 24 hours.'),
    B('FSC / FSS', 'Electronic Financial Transactions Act · supervisory regulation')
  ] },
  KP: { n: 'North Korea', r: [NOLAW('State authorities'), C('State authorities', 'No published cyber incident regime'), B('Central Bank of the DPRK')] },
  TW: { n: 'Taiwan', r: [
    P('Personal Data Protection Commission (preparatory office)', 'Personal Data Protection Act'),
    C('Ministry of Digital Affairs / Administration for Cyber Security', 'Cyber Security Management Act', 'Critical infrastructure providers must report cyber incidents within 1 hour of becoming aware.'),
    B('Financial Supervisory Commission', 'Financial cybersecurity action plan · BCM rules')
  ] },
  MO: { n: 'Macao', r: [
    P('Personal Data Protection Bureau (DSPDP)', 'Law 8/2005'),
    C('Cybersecurity Incident Alert and Response Centre (CARIC)', 'Cybersecurity Law 13/2019', 'Critical infrastructure operators must report cybersecurity incidents and keep response plans.'),
    B('Monetary Authority of Macao')
  ] },
  MN: { n: 'Mongolia', r: [
    P('National Human Rights Commission', 'Law on Personal Data Protection 2021'),
    C('National Cybersecurity Center / MonCIRT', 'Law on Cyber Security 2021'),
    B('Bank of Mongolia')
  ] },
  TH: { n: 'Thailand', r: [
    P('Personal Data Protection Committee (PDPC)', 'PDPA 2019', 'Notify the Office within 72 hours of becoming aware of a breach.'),
    C('National Cyber Security Agency (NCSA)', 'Cybersecurity Act 2019', 'Critical information infrastructure must report cyber threats to the NCSA and regulator.'),
    B('Bank of Thailand', 'IT risk and business continuity regulations')
  ] },
  VN: { n: 'Vietnam', r: [
    P('Ministry of Public Security (A05)', 'Personal Data Protection Law 2025 · Decree 13/2023', 'Notify the Ministry of Public Security within 72 hours of a breach.'),
    C('National Cyber Security Center / VNCERT', 'Cybersecurity Law · Decree 85/2016'),
    B('State Bank of Vietnam', 'Circular 09/2020 on information system security')
  ] },
  KH: { n: 'Cambodia', r: [
    NOLAW('Ministry of Post and Telecommunications', 'Data protection law in draft'),
    C('CamCERT', 'Sub-decrees on cybersecurity'),
    B('National Bank of Cambodia', 'Technology risk management guidelines')
  ] },
  LA: { n: 'Laos', r: [
    P('Ministry of Technology and Communications', 'Law on Electronic Data Protection 2017'),
    C('LaoCERT', 'Law on Prevention and Combating Cyber Crime'),
    B('Bank of the Lao PDR')
  ] },
  MM: { n: 'Myanmar', r: [NOLAW('Ministry of Transport and Communications'), C('mmCERT', 'Cybersecurity Law 2025'), B('Central Bank of Myanmar')] },
  BN: { n: 'Brunei', r: [
    P('AITI (Authority for Info-communications Technology Industry)', 'Personal Data Protection Order 2025', 'Notify the Responsible Authority of notifiable breaches promptly.'),
    C('Cyber Security Brunei', 'Cybersecurity Order 2024'),
    B('Brunei Darussalam Central Bank (BDCB)')
  ] },
  TL: { n: 'Timor-Leste', r: [NOLAW('Ministry of Transport and Communications'), C('National ICT agency (TIC Timor)', 'National cybersecurity policy'), B('Central Bank of Timor-Leste')] },
  BD: { n: 'Bangladesh', r: [
    P('National Data Governance and Interoperability Authority', 'Personal Data Protection Ordinance 2025'),
    C('National Cyber Security Agency / BGD e-GOV CIRT', 'Cyber Security Ordinance 2025'),
    B('Bangladesh Bank', 'ICT Security Guideline for banks and FIs')
  ] },
  PK: { n: 'Pakistan', r: [
    NOLAW('Ministry of IT and Telecom', 'Personal Data Protection Bill pending'),
    C('National CERT (PKCERT)', 'PECA 2016 · National Cyber Security Policy 2021'),
    B('State Bank of Pakistan', 'Enterprise Technology Governance and Risk Management Framework')
  ] },
  LK: { n: 'Sri Lanka', r: [
    P('Data Protection Authority of Sri Lanka', 'Personal Data Protection Act No. 9 of 2022'),
    C('Sri Lanka CERT', 'National cyber security strategy'),
    B('Central Bank of Sri Lanka', 'Technology Risk Management and Resilience direction')
  ] },
  NP: { n: 'Nepal', r: [
    P('Ministry of Home Affairs', 'Individual Privacy Act 2018'),
    C('National Cyber Security Centre / NPCERT', 'National Cyber Security Policy 2023'),
    B('Nepal Rastra Bank', 'IT Guidelines · cyber resilience guidelines')
  ] },
  BT: { n: 'Bhutan', r: [
    P('GovTech Agency', 'Information, Communications and Media Act 2018 · data protection rules'),
    C('BtCIRT', 'National cybersecurity strategy'),
    B('Royal Monetary Authority of Bhutan')
  ] },
  MV: { n: 'Maldives', r: [
    NOLAW('Ministry of Homeland Security and Technology', 'Data protection bill pending'),
    C('National Centre for Information Technology (MV-CERT)', 'National cybersecurity strategy'),
    B('Maldives Monetary Authority')
  ] },
  AF: { n: 'Afghanistan', r: [NOLAW('Ministry of Communications and IT'), C('AFCERT', 'Telecommunications regulations'), B('Da Afghanistan Bank')] },
  KZ: { n: 'Kazakhstan', r: [
    P('Ministry of Digital Development (Information Security Committee)', 'Law on Personal Data and their Protection', 'Notify the authorised body within one working day of detecting a personal data leak.'),
    C('KZ-CERT / National Coordination Center for Information Security', 'Law on Informatization'),
    B('ARDFM / National Bank of Kazakhstan', 'Information security requirements for financial organisations')
  ] },
  UZ: { n: 'Uzbekistan', r: [
    P('State Personalization Center', 'Law on Personal Data 2019'),
    C('UZCERT / State Security Service', 'Law on Cybersecurity 2022'),
    B('Central Bank of Uzbekistan')
  ] },
  KG: { n: 'Kyrgyzstan', r: [P('State Agency for Personal Data Protection', 'Law on Personal Information'), C('National CERT', 'National cybersecurity strategy'), B('National Bank of the Kyrgyz Republic')] },
  TJ: { n: 'Tajikistan', r: [P('Ministry of Justice', 'Law on Personal Data Protection 2018'), C('TJCERT', 'Information security regulations'), B('National Bank of Tajikistan')] },
  TM: { n: 'Turkmenistan', r: [P('State authorities', 'Law on Information about Private Life 2017'), C('State Cybersecurity Service', 'Law on Cybersecurity 2019'), B('Central Bank of Turkmenistan')] },
  NZ: { n: 'New Zealand', r: [
    P('Office of the Privacy Commissioner', 'Privacy Act 2020', 'Notify the Commissioner and affected people as soon as practicable after a notifiable privacy breach.'),
    C('NCSC New Zealand (GCSB)', 'National cyber security strategy'),
    B('Reserve Bank of New Zealand', 'Guidance on cyber resilience · BS11 outsourcing')
  ] },

  // ---------------- Oceania ----------------
  FJ: { n: 'Fiji', r: [NOLAW('Ministry of Communications'), C('Fiji CERT', 'Cybercrime Act 2021'), B('Reserve Bank of Fiji', 'Cyber security and business continuity guidelines')] },
  PG: { n: 'Papua New Guinea', r: [NOLAW('Department of ICT', 'Digital Government Act 2022'), C('PNG CERT', 'Cybercrime Code Act 2016'), B('Bank of Papua New Guinea')] },
  SB: { n: 'Solomon Islands', r: [NOLAW('Ministry of Communication and Aviation'), C('National ICT unit', 'Telecommunications Act'), B('Central Bank of Solomon Islands')] },
  VU: { n: 'Vanuatu', r: [NOLAW('OGCIO'), C('CERT Vanuatu', 'Cybercrime Act 2021'), B('Reserve Bank of Vanuatu')] },
  WS: { n: 'Samoa', r: [NOLAW('Ministry of Communications and IT'), C('SamCERT', 'Crimes Act 2013 (cybercrime)'), B('Central Bank of Samoa')] },
  TO: { n: 'Tonga', r: [NOLAW('Ministry of MEIDECC'), C('CERT Tonga', 'Computer Crimes Act'), B('National Reserve Bank of Tonga')] },
  KI: { n: 'Kiribati', r: [NOLAW('Ministry of ICT'), C('Communications Commission of Kiribati', 'Cybercrime Act 2021'), B('Ministry of Finance')] },
  FM: { n: 'Micronesia', r: [NOLAW('Department of Transportation, Communications and Infrastructure'), C('National ICT unit', 'National cybersecurity policy'), B('FSM Banking Board')] },
  MH: { n: 'Marshall Islands', r: [NOLAW('Ministry of Transportation and Communication'), C('National ICT unit', 'National cybersecurity policy'), B('Banking Commission')] },
  PW: { n: 'Palau', r: [NOLAW('Ministry of Public Infrastructure'), C('National ICT unit', 'National cybersecurity policy'), B('Financial Institutions Commission')] },
  NR: { n: 'Nauru', r: [NOLAW('Department of ICT'), C('National ICT unit', 'Cybercrime Act 2015'), B('Ministry of Finance')] },
  TV: { n: 'Tuvalu', r: [NOLAW('Department of ICT'), C('National ICT unit', 'National cybersecurity policy'), B('Ministry of Finance')] },

  // ---------------- Africa ----------------
  ZA: { n: 'South Africa', r: [
    P('Information Regulator', 'POPIA section 22', 'Notify the Information Regulator (via its eServices portal) and data subjects as soon as reasonably possible.'),
    C('Cybersecurity Hub / ECSPs', 'Cybercrimes Act 2020 section 54', 'Electronic communications providers and financial institutions must report cybercrime offences to SAPS within 72 hours.'),
    ['Prudential Authority / FSCA', 'Joint Standard 1 & 2 of 2023/2024', 'Financial institutions must keep cyber resilience, report material incidents and test business continuity.', 'c,b']
  ] },
  NG: { n: 'Nigeria', r: [
    P('Nigeria Data Protection Commission (NDPC)', 'Nigeria Data Protection Act 2023', 'Notify the Commission within 72 hours of becoming aware of a breach likely to risk individuals’ rights.'),
    C('ngCERT / Office of the National Security Adviser', 'Cybercrimes (Amendment) Act 2024', 'Critical infrastructure operators must report cyber incidents to ngCERT within 72 hours.'),
    B('Central Bank of Nigeria', 'Risk-based Cybersecurity Framework')
  ] },
  KE: { n: 'Kenya', r: [
    P('Office of the Data Protection Commissioner (ODPC)', 'Data Protection Act 2019', 'Notify the Commissioner within 72 hours of becoming aware of a breach.'),
    C('National KE-CIRT/CC (Communications Authority)', 'Computer Misuse and Cybercrimes Act 2018', 'Critical information infrastructure owners must report incidents to the National Computer and Cybercrimes Co-ordination Committee.'),
    B('Central Bank of Kenya', 'Guidance Note on Cybersecurity · Prudential Guideline on BCM')
  ] },
  EG: { n: 'Egypt', r: [
    P('Personal Data Protection Centre', 'Law 151/2020 (PDPL)', 'Notify the Centre within 72 hours of becoming aware of a breach.'),
    C('EG-CERT (NTRA)', 'Anti-Cyber and Information Technology Crimes Law 175/2018'),
    B('Central Bank of Egypt', 'Cybersecurity regulatory framework')
  ] },
  MA: { n: 'Morocco', r: [
    P('CNDP', 'Law 09-08'),
    C('DGSSI / maCERT', 'Law 05-20 on Cybersecurity', 'Report cybersecurity incidents affecting information systems to the DGSSI.'),
    B('Bank Al-Maghrib', 'Directives on information security and business continuity')
  ] },
  DZ: { n: 'Algeria', r: [
    P('ANPDP (National Authority for Personal Data Protection)', 'Law 18-07 (amended 2025)', 'Notify the Authority within 5 days of becoming aware of a breach.'),
    C('ASSI / DZ-CERT', 'Presidential Decree 20-05 national information security system'),
    B('Bank of Algeria')
  ] },
  TN: { n: 'Tunisia', r: [
    P('INPDP', 'Organic Law 2004-63'),
    C('National Cybersecurity Agency (ANCS) / tunCERT', 'Decree-Law 2023-17 on Cybersecurity', 'Report cybersecurity incidents to the ANCS and audit information systems periodically.'),
    B('Banque Centrale de Tunisie', 'Circulars on IT risk and business continuity')
  ] },
  LY: { n: 'Libya', r: [NOLAW('General Authority for Communications and Informatics'), C('LibyaCERT', 'National cybersecurity policy'), B('Central Bank of Libya')] },
  SD: { n: 'Sudan', r: [NOLAW('Telecommunications and Post Regulatory Authority'), C('Sudan CERT', 'Cybercrime Law 2018'), B('Central Bank of Sudan')] },
  SS: { n: 'South Sudan', r: [NOLAW('National Communications Authority'), C('National Communications Authority', 'National cybersecurity policy'), B('Bank of South Sudan')] },
  ET: { n: 'Ethiopia', r: [
    P('Ethiopian Communications Authority', 'Personal Data Protection Proclamation 1321/2024', 'Notify the Authority within 72 hours of becoming aware of a breach.'),
    C('INSA (Information Network Security Administration)', 'Computer Crime Proclamation 958/2016'),
    B('National Bank of Ethiopia', 'Risk management and IT directives')
  ] },
  ER: { n: 'Eritrea', r: [NOLAW('Ministry of Transport and Communications'), C('Ministry of Transport and Communications', 'No published cyber incident regime'), B('Bank of Eritrea')] },
  DJ: { n: 'Djibouti', r: [NOLAW('Ministry of Digital Economy'), C('National cybersecurity agency', 'National cybersecurity strategy'), B('Banque Centrale de Djibouti')] },
  SO: { n: 'Somalia', r: [P('Data Protection Authority', 'Data Protection Act 2023'), C('National Communications Authority / SomCERT', 'Communications Act 2017'), B('Central Bank of Somalia')] },
  UG: { n: 'Uganda', r: [
    P('Personal Data Protection Office (NITA-U)', 'Data Protection and Privacy Act 2019', 'Notify the Personal Data Protection Office immediately after a breach.'),
    C('CERT.UG (NITA-U / UCC)', 'Computer Misuse Act'),
    B('Bank of Uganda', 'Cybersecurity and business continuity guidelines')
  ] },
  TZ: { n: 'Tanzania', r: [
    P('Personal Data Protection Commission', 'Personal Data Protection Act 2022', 'Notify the Commission within 72 hours of becoming aware of a breach.'),
    C('TZ-CERT (TCRA)', 'Cybercrimes Act 2015'),
    B('Bank of Tanzania', 'Cybersecurity guidelines')
  ] },
  RW: { n: 'Rwanda', r: [
    P('National Cyber Security Authority (NCSA)', 'Law 058/2021 on Data Protection and Privacy', 'Notify the NCSA within 48 hours of becoming aware of a breach.'),
    C('Rw-CSIRT (NCSA)', 'Law 26/2017 establishing the NCSA'),
    B('National Bank of Rwanda', 'Regulation on cybersecurity')
  ] },
  BI: { n: 'Burundi', r: [NOLAW('ARCT (Telecom Regulator)'), C('ARCT', 'Law on Cybercrime 2022'), B('Banque de la République du Burundi')] },
  CD: { n: 'DR Congo', r: [P('Data protection authority (Digital Code)', 'Digital Code 2023'), C('National Cybersecurity Agency (ANCY)', 'Digital Code 2023'), B('Banque Centrale du Congo')] },
  CG: { n: 'Republic of the Congo', r: [P('Data protection commission', 'Law 29-2019 on Personal Data Protection'), C('National Agency for Information Systems Security (ANSSI)', 'Law 26-2020 on Cybersecurity'), B('BEAC / COBAC')] },
  GA: { n: 'Gabon', r: [P('CNPDCP', 'Law 001/2011 on Personal Data Protection'), C('ANINF / national CERT', 'Ordinance on cybersecurity'), B('BEAC / COBAC')] },
  CM: { n: 'Cameroon', r: [P('Personal data protection authority', 'Law 2024/017 on Personal Data Protection'), C('ANTIC', 'Law 2010/012 on Cybersecurity and Cybercrime'), B('BEAC / COBAC')] },
  CF: { n: 'Central African Republic', r: [NOLAW('ARCEP'), C('ARCEP', 'National cybersecurity policy'), B('BEAC / COBAC')] },
  TD: { n: 'Chad', r: [P('ANSICE', 'Law 007/PR/2015 on Personal Data Protection'), C('ANSICE', 'Law 006/PR/2015 on cybersecurity'), B('BEAC / COBAC')] },
  GQ: { n: 'Equatorial Guinea', r: [P('Data protection authority', 'Law 1/2016 on Personal Data Protection'), C('ORTEL', 'National cybersecurity policy'), B('BEAC / COBAC')] },
  ST: { n: 'São Tomé and Príncipe', r: [P('ANPDP', 'Law 03/2016 on Personal Data Protection'), C('National ICT regulator', 'Cybercrime law'), B('Banco Central de São Tomé e Príncipe')] },
  AO: { n: 'Angola', r: [P('Data Protection Agency (APD)', 'Law 22/11 on Personal Data Protection'), C('National cybersecurity centre (INACOM)', 'Law 7/17 on Protection of Networks and Information Systems'), B('Banco Nacional de Angola', 'Notice on cybersecurity and business continuity')] },
  ZM: { n: 'Zambia', r: [
    P('Office of the Data Protection Commissioner', 'Data Protection Act 2021', 'Notify the Commissioner within 24 hours of becoming aware of a breach.'),
    C('Zambia Cyber Security Agency / ZM-CIRT', 'Cyber Security Act 2025'),
    B('Bank of Zambia', 'Cyber and information risk management guidelines')
  ] },
  ZW: { n: 'Zimbabwe', r: [
    P('POTRAZ (Data Protection Authority)', 'Cyber and Data Protection Act 2021', 'Notify POTRAZ within 24 hours of becoming aware of a breach.'),
    C('ZimCIRT (POTRAZ)', 'Cyber and Data Protection Act 2021'),
    B('Reserve Bank of Zimbabwe', 'Cyber security guidelines')
  ] },
  MW: { n: 'Malawi', r: [P('MACRA', 'Data Protection Act 2024'), C('MwCERT (MACRA)', 'Electronic Transactions and Cyber Security Act 2016'), B('Reserve Bank of Malawi')] },
  MZ: { n: 'Mozambique', r: [NOLAW('INCM / INTIC', 'Data protection bill pending'), C('CERT.MZ (INTIC)', 'Electronic Transactions Law 3/2017'), B('Banco de Moçambique', 'Cybersecurity notice')] },
  BW: { n: 'Botswana', r: [
    P('Information and Data Protection Commission', 'Data Protection Act 2024', 'Notify the Commission within 72 hours of becoming aware of a breach.'),
    C('bwCIRT (BOCRA)', 'Cybercrime and Computer Related Crimes Act 2018'),
    B('Bank of Botswana', 'Cybersecurity and business continuity guidelines')
  ] },
  NA: { n: 'Namibia', r: [NOLAW('CRAN', 'Data protection bill pending'), C('NAM-CSIRT (CRAN)', 'Electronic Transactions Act 2019'), B('Bank of Namibia', 'Determination on cybersecurity')] },
  LS: { n: 'Lesotho', r: [P('Data Protection Commission', 'Data Protection Act 2011'), C('LCA', 'Computer Crime and Cyber Security Act'), B('Central Bank of Lesotho')] },
  SZ: { n: 'Eswatini', r: [P('ESCCOM', 'Data Protection Act 2022'), C('ESCCOM / national CIRT', 'Computer Crime and Cybercrime Act 2022'), B('Central Bank of Eswatini')] },
  MG: { n: 'Madagascar', r: [P('Malagasy Commission on Informatics and Liberties (CMIL)', 'Law 2014-038 on Personal Data Protection'), C('ARTEC / national CERT', 'Law 2014-006 on cybercrime'), B('Banky Foiben’i Madagasikara')] },
  MU: { n: 'Mauritius', r: [
    P('Data Protection Office', 'Data Protection Act 2017', 'Notify the Commissioner within 72 hours of becoming aware of a breach.'),
    C('CERT-MU / National Cybersecurity Committee', 'Cybersecurity and Cybercrime Act 2021'),
    B('Bank of Mauritius', 'Guideline on Cyber and Technology Risk Management')
  ] },
  SC: { n: 'Seychelles', r: [P('Information Commission', 'Data Protection Act 2023'), C('National CSIRT', 'Cybercrimes and Other Related Crimes Act 2021'), B('Central Bank of Seychelles')] },
  KM: { n: 'Comoros', r: [NOLAW('ANRTIC'), C('ANRTIC', 'National cybersecurity policy'), B('Banque Centrale des Comores')] },
  GH: { n: 'Ghana', r: [
    P('Data Protection Commission', 'Data Protection Act 2012 (Act 843)'),
    C('Cyber Security Authority', 'Cybersecurity Act 2020 (Act 1038)', 'Critical information infrastructure owners must report cybersecurity incidents within 24 hours.'),
    B('Bank of Ghana', 'Cyber and Information Security Directive')
  ] },
  CI: { n: 'Côte d’Ivoire', r: [P('ARTCI', 'Law 2013-450 on Personal Data Protection'), C('CI-CERT (ARTCI)', 'Law 2013-451 on cybercrime'), B('BCEAO / UMOA Banking Commission', 'Circular on information systems security')] },
  SN: { n: 'Senegal', r: [P('Commission for Personal Data Protection (CDP)', 'Law 2008-12'), C('OCRSSI / national CSIRT', 'Law 2008-11 on cybercrime'), B('BCEAO / UMOA Banking Commission')] },
  ML: { n: 'Mali', r: [P('APDP (Personal Data Protection Authority)', 'Law 2013-015'), C('AGETIC / national CERT', 'Law 2019-056 on cybercrime'), B('BCEAO / UMOA Banking Commission')] },
  BF: { n: 'Burkina Faso', r: [P('CIL (Commission for Informatics and Liberties)', 'Law 001-2021 on Personal Data Protection'), C('ANSSI Burkina', 'National cybersecurity strategy'), B('BCEAO / UMOA Banking Commission')] },
  NE: { n: 'Niger', r: [P('HAPDP', 'Law 2017-28 on Personal Data Protection'), C('ANSI', 'Law 2019-33 on cybercrime'), B('BCEAO / UMOA Banking Commission')] },
  BJ: { n: 'Benin', r: [P('APDP (Personal Data Protection Authority)', 'Digital Code (Law 2017-20)', 'Notify the APDP of personal data breaches without undue delay.'), C('ANSSI Bénin / bjCSIRT', 'Digital Code (Law 2017-20)'), B('BCEAO / UMOA Banking Commission')] },
  TG: { n: 'Togo', r: [P('IPDCP', 'Law 2019-014 on Personal Data Protection'), C('ANCy / CERT.tg', 'Law 2018-026 on cybersecurity'), B('BCEAO / UMOA Banking Commission')] },
  GN: { n: 'Guinea', r: [P('Data protection authority', 'Law L/2016/037 on cybersecurity and personal data'), C('ANSSI Guinée', 'Law L/2016/037'), B('Banque Centrale de la République de Guinée')] },
  GW: { n: 'Guinea-Bissau', r: [NOLAW('ARN (National Regulatory Authority)'), C('ARN', 'National cybersecurity policy'), B('BCEAO / UMOA Banking Commission')] },
  SL: { n: 'Sierra Leone', r: [NOLAW('NATCOM', 'Data protection bill pending'), C('National Cybersecurity Coordination Centre', 'Cyber Security and Crime Act 2021'), B('Bank of Sierra Leone')] },
  LR: { n: 'Liberia', r: [NOLAW('LTA'), C('LTA / national CSIRT', 'National cybersecurity strategy'), B('Central Bank of Liberia')] },
  GM: { n: 'Gambia', r: [NOLAW('PURA', 'Data protection bill pending'), C('GM-CSIRT', 'Information and Communications Act'), B('Central Bank of The Gambia')] },
  MR: { n: 'Mauritania', r: [P('Personal data protection authority', 'Law 2017-020 on Personal Data Protection'), C('National cybersecurity agency', 'Law 2021-005 on cybersecurity'), B('Banque Centrale de Mauritanie')] },
  CV: { n: 'Cabo Verde', r: [P('CNPD', 'Law 133/V/2001 (amended 2013)'), C('CERT.CV', 'Cybercrime Law 8/IX/2017'), B('Banco de Cabo Verde')] }
};

// Territories that follow another jurisdiction's rules.
const ALIAS = {
  PR: 'US', GU: 'US', VI: 'US', AS: 'US', MP: 'US', UM: 'US',
  GF: 'FR', GP: 'FR', MQ: 'FR', RE: 'FR', YT: 'FR', PM: 'FR', BL: 'FR', MF: 'FR', NC: 'FR', PF: 'FR', WF: 'FR', TF: 'FR',
  BQ: 'NL', GL: 'DK', FO: 'DK', AX: 'FI', SJ: 'NO', BV: 'NO',
  AI: 'GB', MS: 'GB', FK: 'GB', SH: 'GB', IO: 'GB', PN: 'GB', GS: 'GB',
  CX: 'AU', CC: 'AU', NF: 'AU', HM: 'AU', CK: 'NZ', NU: 'NZ', TK: 'NZ', EH: 'MA', AQ: 'ZZ', UK: 'GB'
};

module.exports = { COUNTRIES: C_, ALIAS };
