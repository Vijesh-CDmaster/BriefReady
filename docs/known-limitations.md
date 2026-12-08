# Known Limitations

- No background scheduler is included; monitoring evaluation and reports are on-demand or event-triggered.
- PDF and XLSX exports are functional but basic in styling.
- Semantic embedding features require a locally cached model; they degrade safely when unavailable.
- AI extraction requires an externally configured OpenAI-compatible provider; otherwise rule-based extraction is used.
- Browser E2E covers the authenticated core workflow; the new client-portal browser test has not yet been executed in this pass.
- No production deployment automation is included.
- Client invitations are delivered by copying and sharing a bearer link; recipient email is not verified and no email provider is configured.
- Client brief decisions are recorded against a saved snapshot, but the bearer link does not verify the decision-maker's identity and the decision is not a legal agreement. Notifications are not sent automatically.
- Public client-portal requests are limited to 120 per invitation per hour. This does not rate-limit invalid-token traffic by IP; enforce edge/WAF or reverse-proxy limits in production.