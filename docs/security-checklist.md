# Security Checklist

- Passwords hashed with Argon2id.
- Session tokens stored as SHA-256 digests.
- Client invitation tokens are high-entropy, stored as SHA-256 digests, project-scoped, expiring and revocable; the public portal exposes selected client-facing brief fields, submitted questions, and reply/decision submission.
- CSRF double-submit protection for cookie-authenticated unsafe requests.
- CORS restricted to configured origins.
- RBAC and tenant isolation enforced at endpoints.
- File upload validation for extension, size, empty files, corrupt files, encrypted PDFs and OCR-required PDFs.
- Filename sanitization with `os.path.basename`.
- SQL access through SQLAlchemy ORM with bound parameters.
- Sensitive values not logged.
- Client reports exclude internal-only monitoring details.
- Export endpoints require project read permission.
- Audit events record important actions.
- Client invitation links are bearer credentials; recipient email is informational only. External brief decisions are tied to an immutable snapshot, do not change internal approval status, and do not verify identity or constitute legal approval. Valid invitations are limited to 120 public requests per hour; invalid-token traffic still requires edge/IP rate limiting in production.

## Production requirements

- Set `SECURITY_SECRET_KEY`.
- Set exact CORS origins.
- Use HTTPS in production.
- Keep `.env` out of version control.
- Review database permissions and backups.