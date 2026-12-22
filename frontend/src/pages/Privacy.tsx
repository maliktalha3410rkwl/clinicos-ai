import { Link } from 'react-router-dom'
import { PageTitle, Panel } from '../components/Primitives'

const sections = [
  { title: 'Information handled', body: 'Depending on enabled modules, the clinic may process patient identifiers, contact information, appointments, clinical records, prescriptions, diagnostic results, billing records, consent records and account activity. Use synthetic data during evaluation.' },
  { title: 'Purpose and access', body: 'Information is used to operate the clinic workflow. Access is controlled through user roles, clinic membership and resource permissions. Patient portal accounts are scoped to their own linked patient record.' },
  { title: 'Security controls', body: 'The application supports encrypted-at-rest fields for selected contact and clinical text fields, signed access tokens, refresh-token revocation, audit events, and clinic-scoped queries. Clinics must provide strong secrets, HTTPS, protected backups and appropriate infrastructure controls.' },
  { title: 'Automated risk predictions', body: 'No-show and readmission predictions are decision-support signals only, not diagnoses or clinical decisions. Staff must review model outputs. The included development artifacts are trained on synthetic data and are not validated for medical use.' },
  { title: 'Retention and rights', body: 'Clinics are responsible for defining lawful retention periods, consent, patient access/correction/deletion processes and response timelines. The data model includes consent records, but automated legal request workflows and jurisdiction-specific compliance procedures must be configured by the operating clinic.' },
  { title: 'Contact and policy ownership', body: 'The clinic operating this deployment is the data controller/contact point for patient questions, privacy requests and local policy details. Each clinic must publish its legal entity name, contact details, legal bases, processors and retention schedule before enabling real patient data.' },
]

export default function Privacy() {
  return <main className="mx-auto min-h-screen max-w-4xl p-5 md:p-10">
    <PageTitle eyebrow="Privacy & data handling" title="ClinicOS AI privacy notice" description="A technical summary of the application's data-handling capabilities. The deploying clinic must complete its jurisdiction-specific legal policy before production use." />
    <div className="space-y-4">{sections.map(section => <Panel key={section.title} className="p-5"><h2 className="text-sm font-extrabold">{section.title}</h2><p className="mt-2 text-sm leading-7 text-slate-500 dark:text-slate-400">{section.body}</p></Panel>)}</div>
    <p className="mt-6 text-xs leading-6 text-slate-400">This page is informational software documentation, not legal advice and not a statement of regulatory certification. The clinic must obtain an appropriate legal/privacy review.</p>
    <Link to="/login" className="mt-6 inline-flex text-sm font-bold text-blue-600 hover:underline">Return to sign in</Link>
  </main>
}
