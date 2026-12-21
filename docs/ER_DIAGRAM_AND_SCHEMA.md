# WareSoft / DevNexus ER Diagram & Database Schema

All 33 domain tables (plus `role_permissions` many-to-many join table) are modeled in `backend/app/models/` and versioned via `Flask-Migrate` (`backend/migrations/`) for **MySQL 8.0** (primary production database) and **SQLite** (local development and isolated Pytest suites).

## Entity-Relationship Diagram

```mermaid
erDiagram
    users ||--o{ user_roles : assigned
    roles ||--o{ user_roles : granted
    roles }o--o{ permissions : includes
    users ||--o{ clients : owns
    users ||--o{ notifications : receives
    users ||--o{ audit_logs : emits

    clients ||--o{ client_requirements : submits
    clients ||--o{ projects : sponsors
    clients ||--o{ invoices : billed
    clients ||--o{ support_tickets : raises

    client_requirements ||--o{ requirement_documents : attaches
    client_requirements ||--o{ quotations : generates
    quotations ||--o{ quotation_items : itemizes
    quotations ||--o{ proposals : produces
    proposals ||--o{ proposal_approvals : reviewed_by

    proposals ||--o| projects : initiates
    teams ||--o{ team_members : staffs
    projects ||--o{ project_members : allocates
    projects ||--o{ milestones : defines
    projects ||--o{ sprints : plans
    projects ||--o{ tasks : executes
    sprints ||--o{ tasks : scopes
    tasks ||--o{ task_assignments : assigns

    projects ||--o{ repositories : links
    repositories ||--o{ pull_requests : tracks
    repositories ||--o{ commits : records
    pull_requests ||--o{ commits : bundles
    tasks ||--o{ pull_requests : closes

    projects ||--o{ test_cases : defines
    projects ||--o{ bugs : reports
    test_cases ||--o{ bugs : reveals
    tasks ||--o{ bugs : fixes

    projects ||--o{ release_versions : tags
    release_versions ||--o{ deployments : deploys
    projects ||--o{ support_tickets : supports
    support_tickets ||--o{ ticket_comments : logs

    projects ||--o{ invoices : bills
    milestones ||--o{ invoices : triggers
    invoices ||--o{ invoice_items : details
    invoices ||--o{ payments : settles
```

## Table Inventory (33 Core Tables + Association)
1. `users` 2. `roles` 3. `permissions` 4. `user_roles` *(+ `role_permissions`)*
5. `clients` 6. `client_requirements` 7. `requirement_documents`
8. `quotations` 9. `quotation_items` 10. `proposals` 11. `proposal_approvals`
12. `projects` 13. `project_members` 14. `milestones` 15. `sprints` 16. `tasks` 17. `task_assignments` 18. `teams` 19. `team_members`
20. `repositories` 21. `pull_requests` 22. `commits` 23. `bugs` 24. `test_cases`
25. `deployments` 26. `release_versions` 27. `support_tickets` 28. `ticket_comments`
29. `invoices` 30. `invoice_items` 31. `payments` 32. `notifications` 33. `audit_logs`
