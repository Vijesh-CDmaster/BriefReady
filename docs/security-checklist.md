# Security Checklist

- Passwords hashed with Argon2id.
- Session tokens stored as SHA-256 digests.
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

## Production requirements

- Set `SECURITY_SECRET_KEY`.
- Set exact CORS origins.
- Use HTTPS in production.
- Keep `.env` out of version control.
- Review database permissions and backups.