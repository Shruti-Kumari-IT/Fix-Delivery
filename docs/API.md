# API reference

Generated from the live OpenAPI schema. Interactive docs: `http://localhost:8000/docs` (Swagger) and `/redoc`.

All endpoints except auth, `/api/health`, `/api/system/info` and `/api/demo/scenarios` require `Authorization: Bearer <JWT>`. Users only see their own projects, issues and jobs (other IDs return 404). `/api/admin/*` requires the admin role.

## Auth

| Method | Path | Summary |
|---|---|---|
| POST | `/api/auth/register` | Register |
| POST | `/api/auth/login` | Login |
| POST | `/api/auth/logout` | Logout |
| GET | `/api/auth/me` | Me |
| PATCH | `/api/auth/me` | Update Me |
| POST | `/api/auth/change-password` | Change Password |
| POST | `/api/auth/forgot-password` | Forgot Password |
| POST | `/api/auth/reset-password` | Reset Password |

## Projects

| Method | Path | Summary |
|---|---|---|
| GET | `/api/projects` | List Projects |
| POST | `/api/projects` | Create Project |
| POST | `/api/projects/demo` | Create Demo Project |
| GET | `/api/projects/{project_id}` | Get Project |
| DELETE | `/api/projects/{project_id}` | Delete Project |
| GET | `/api/projects/{project_id}/file` | Get File |
| POST | `/api/projects/{project_id}/upload` | Upload Zip |
| POST | `/api/projects/{project_id}/github` | Import Github |
| PATCH | `/api/projects/{project_id}/nightly` | Set Nightly |

## Issues

| Method | Path | Summary |
|---|---|---|
| GET | `/api/demo/scenarios` | Demo Scenarios |
| GET | `/api/issues` | List Issues |
| POST | `/api/issues` | Create Issue |
| GET | `/api/issues/{issue_id}/attachments/{stored}` | Get Attachment |

## Jobs

| Method | Path | Summary |
|---|---|---|
| GET | `/api/jobs` | List Jobs |
| GET | `/api/jobs/{job_id}` | Get Job |
| GET | `/api/jobs/{job_id}/status` | Get Job Status |
| POST | `/api/jobs/{job_id}/approve` | Approve |
| POST | `/api/jobs/{job_id}/reject` | Reject |
| POST | `/api/jobs/{job_id}/complete` | Complete |
| POST | `/api/jobs/{job_id}/retry` | Retry |
| GET | `/api/jobs/{job_id}/patch` | Download Patch |
| GET | `/api/jobs/{job_id}/report` | Download Report |
| GET | `/api/jobs/{job_id}/patched-project` | Download Patched Project |
| POST | `/api/jobs/{job_id}/pull-request` | Create Pr |
| POST | `/api/jobs/{job_id}/pull-request/refresh` | Refresh Pr |

## Dashboard

| Method | Path | Summary |
|---|---|---|
| GET | `/api/dashboard` | Dashboard |

## Security

| Method | Path | Summary |
|---|---|---|
| POST | `/api/security/projects/{project_id}/scan` | Scan |
| GET | `/api/security/scans` | Scans |
| GET | `/api/security/scans/{scan_id}` | Get Scan |
| POST | `/api/security/projects/{project_id}/patch` | Run Patch Now |
| GET | `/api/security/patch-dashboard` | Patch Dashboard |

## Misc

| Method | Path | Summary |
|---|---|---|
| GET | `/api/health` | Health |
| GET | `/api/system/info` | System Info |
| GET | `/api/notifications` | Notifications |
| POST | `/api/notifications/{nid}/read` | Mark Read |
| POST | `/api/notifications/read-all` | Mark All |
| GET | `/api/github/status` | Github Status |
| POST | `/api/github/connect` | Github Connect |
| DELETE | `/api/github/connect` | Github Disconnect |
| GET | `/api/github/repos` | Github Repos |

## Admin

| Method | Path | Summary |
|---|---|---|
| GET | `/api/admin/overview` | Overview |
| GET | `/api/admin/users` | Users |
| PATCH | `/api/admin/users/{user_id}` | Update User |
| GET | `/api/admin/projects` | Projects |
| GET | `/api/admin/jobs` | Jobs |
| GET | `/api/admin/twins` | Twins |
| GET | `/api/admin/security-scans` | Security Scans |
| GET | `/api/admin/audit-logs` | Audit Logs |
| GET | `/api/admin/ai-usage` | Ai Usage |
