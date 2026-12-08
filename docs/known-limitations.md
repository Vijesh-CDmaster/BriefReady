# Known Limitations

- No background scheduler is included; monitoring evaluation and reports are on-demand or event-triggered.
- PDF and XLSX exports are functional but basic in styling.
- Semantic embedding features require a locally cached model; they degrade safely when unavailable.
- AI extraction requires an externally configured OpenAI-compatible provider; otherwise rule-based extraction is used.
- Browser E2E coverage is limited to the existing Playwright audit test and was not executed in this pass.
- No production deployment automation is included.