# Cross-department workflow diagrams (deliverable 5)

Implemented in `server/workflows/engine.py` (state machine + event bus) and `server/workflows/definitions.py`.
Every instance records owners, timestamps, approvals (`workflow_approvals`), events (`workflow_events`),
inter-agent handovers (`agent_messages`) and audit entries. Each transition is one database transaction.

Legend: 🧑 human step (permission) · 🤖 automatic agent step · 🔒 approval (explicit confirmation) · ≠ segregation of duties

## A · New student admission

```mermaid
sequenceDiagram
  participant AO as 🧑 Admissions Officer
  participant AG as 🤖 Admissions agent
  participant P as 🔒 Principal/Director
  participant F as 🧑 Finance
  participant R as 🧑 Registrar
  participant BUS as Event bus
  AO->>AO: create application (starts workflow, docs checklist)
  AO->>AO: verify documents → schedule assessment → record evaluation
  AG-->>P: non-binding recommendation (score + places available)
  P->>AG: approve / reject (confirm)
  AG->>F: offer letter + deposit invoice (handover)
  F->>R: deposit recorded
  R->>BUS: confirm enrollment → ONE student record (duplicate check), verified guardian link
  BUS-->>Academic: class placement (most free seats)
  BUS-->>Finance: billing profile + first tuition invoice
  BUS-->>IT: pending student & parent accounts (base roles only)
  BUS-->>StudentAffairs: onboarding checklist
  Note over BUS: 🤖 Student Affairs agent verifies all six expected results
```

## B · New employee recruitment

```mermaid
flowchart LR
  HOD[🧑 HOD / Principal<br/>staffing request] --> FIN[🔒 Finance<br/>budget check + reservation]
  FIN --> APP[🔒 Principal/Director<br/>approve position ≠ initiator]
  APP --> JD[🧑 HR job description] --> PUB[🧑 HR publish] --> SL[🧑 HR shortlist] --> IC[🧑 HR interviews,<br/>references, credentials]
  IC --> HD[🔒 Director/Principal<br/>hiring decision] --> CT[🔒 Director<br/>contract issuance]
  CT -->|employee.hired| IT[🤖 IT: account, base role only]
  CT -->|employee.hired| PAY[🤖 Finance: payroll profile from ACTIVE contract]
  CT -->|employee.hired| ON[🤖 HR: onboarding checklist]
  IT & PAY & ON --> V[🤖 HR agent verifies handover]
```
Rejecting at the position or budget step releases the budget reservation. Salary above the approved budget is refused.

## C · Procurement

```mermaid
flowchart LR
  REQ[🧑 Department request<br/>items + justification] --> REV[🧑 Procurement review<br/>supplier selection]
  REV --> BUD[🔒 Finance budget validation<br/>+ reservation]
  BUD -->|< threshold| STD[🔒 Principal/VP ≠ requester]
  BUD -->|≥ threshold| MAJ[🔒 Director ≠ requester]
  STD & MAJ --> PO[🔒 Procurement issues PO<br/>purchase commitment]
  PO --> GR[🧑 Receiving ≠ PO issuer<br/>inventory updated]
  GR --> INV[🧑 Finance 3-way match<br/>PO = invoice, receipt exists]
  INV --> PAY[🔒 Finance payment record ≠ verifier<br/>budget committed → spent, expense]
```
Threshold: `SOS_PROCUREMENT_MAJOR_CENTS` (default USD 2,000).

## D · Student academic intervention

```mermaid
flowchart LR
  T[🧑 Teacher raises concern<br/>only for students they teach] -->|🤖 Academic agent attaches grade/attendance trend| AC[🧑 Academic Coordinator<br/>evidence-based recommendation]
  AC --> SA[🧑 Student Affairs<br/>owner + review date]
  SA --> PC[🧑 Family communication<br/>in-app message to verified guardians]
  PC --> MON[🧑 Progress review<br/>note + rating; resolved closes plan]
```

## E · Employee payroll

```mermaid
flowchart LR
  S[🧑 Finance officer starts period] --> C[🤖 Finance agent compiles<br/>ACTIVE contracts via payroll profiles<br/>+ approved unpaid leave]
  C --> R[🧑 Review ≠ initiator]
  R --> A[🔒 Director approval]
  A --> D[🔒 Disbursement record ≠ reviewer<br/>staffing budgets: committed → spent]
```
HR has no payroll permissions; preparation, approval and disbursement are performed by three different people.

## Status tracking

| Table | Purpose |
|---|---|
| `workflow_instances` | status (`active/completed/rejected/cancelled`), current step, initiator, channel (`ui/terminal/agent/event/seed`), context |
| `workflow_steps` | per-step owner role, agent, permission, approval flag, status, data, result, who/when |
| `workflow_approvals` | approver, decision, comment, timestamp |
| `workflow_events` | event stream (`admission.started`, `enrollment.confirmed`, `employee.hired`, …) |
| `agent_messages` | inter-agent handovers |
