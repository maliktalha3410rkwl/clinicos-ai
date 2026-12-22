# ClinicOS AI — Admin Console Guide

The Admin Console is designed around four sections. It is available to users with the `Admin` or `Super Admin` role.

## 1. Overview

Start here after signing in. Operational cards show patients, doctors, today's appointments, posted revenue, low-stock medicines and pending payments. The trend charts show revenue and appointment volume for the last seven days. Recent activity lists the latest administrative changes. The management-area cards open the relevant resource group.

## 2. Data management

The Data management page is a single records workspace; it does not open a second resource sidebar or a nested resource page. Use the **Data area** selector to choose a group:

- People & access
- Clinic & staff
- Patients
- Appointments
- Clinical & diagnostics
- Pharmacy & inventory
- Billing & insurance
- AI & risk
- Operations & communication

Then use the **Table** selector to choose a resource inside that group. The selected dataset, its fields, row count and selected-row count remain visible in the same workspace. Use search, sort, status filters, pagination and the deleted-record filter to find data. Export CSV or add a record from the same workspace header.

Rows are keyboard-accessible and clickable. Clicking a row or its eye action opens the same right-side record drawer. It shows the full saved record grouped into profile, clinical/scheduling, financial/inventory and other fields. The drawer closes with its close button, backdrop click or Escape. Its footer provides Edit, Delete, Restore and Permanent delete actions according to the record state.

- **Edit:** update fields through the metadata form; the API validates the request.
- **Delete:** soft-delete the record so it can be restored.
- **More actions:** user password reset, force sign-out, Super Admin impersonation, or permanent deletion.
- **Export CSV:** download the current resource data.
- **Bulk actions:** soft-delete or restore selected records.

Permanent deletion cannot be undone and may be rejected when related records still reference the record.

## 3. Access control

Access control starts with role profile cards. Each card shows the number of assigned accounts and enabled permission grants. Select a role to open its permission configuration.

Permissions are grouped by the same resource categories used in Data management. Expand a group to see its resources and the available actions: read, create, update, delete and export. **Enable group** and **Clear** change all permissions in that group. The global **Grant all** and **Clear all** buttons apply to the selected role. Delete permissions are visually highlighted because they are high impact. Use **Save changes** to persist the matrix; permission changes are audited.

The user access directory is below the permission editor. Search for an account, open **Manage access**, select its clinic roles and save. Administrators can deactivate or reactivate accounts. Deactivation revokes active sessions. Tenant Admins cannot assign or manage the platform Super Admin role. These restrictions are enforced by the backend, not just by the UI.

The Admin role is bootstrapped with every registered clinic resource permission. Platform-only operations such as impersonation remain separately protected by server-side role checks.

## 4. Audit activity

Select an event to expand its before/after snapshots. The audit view includes action, resource, record identifier, actor, timestamp and available IP address. Audit snapshots redact credential hashes and sensitive values.

## Sign out

Use the visible **Sign out** button in the top-right application header or the labeled button in the sidebar user card.

## Security note

The Admin Console is a privileged interface. Use it only with authorized administrator accounts. Patient contact and clinical fields may be shown to administrators for operational management; access should follow clinic policy. Never expose bootstrap secrets, `.env`, password hashes or session token hashes.
