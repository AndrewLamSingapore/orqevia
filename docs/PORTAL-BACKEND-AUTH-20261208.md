# Portal integration defense in depth

This independent candidate is based on main, not the Vercel-blocked cumulative qualification. Previously the POST and individual GET handlers relied on Caddy's bearer boundary; collection GET already required backend authentication. Apply the existing integration-token contract to all Portal router endpoints, reject duplicate/malformed/non-ASCII supplied bearer headers, and fail closed if configured token is missing or non-ASCII. No token values in responses. Existing synthetic API and container smoke callers now send their fixture bearer. No database schema, owner runtime, external project, or live deployment changes.

This is not multi-tenant authorization: shared-token scope remains unchanged. Before release, verify actual Portal callers send the existing bearer, test the composed container/outer gateway, review other integration routes and qualify the separate quota mechanism using authenticated identity. Do not enable open access, invent credentials, bypass Vercel status, or deploy without acceptance. SilverCare SG remains independent.

## Cross-project extension

The existing shared bearer contract now has a single validator, applied at router scope for both Portal and VELYQUA evidence APIs, including evaluation reads and outbound-result flush. Synthetic tests assert missing, invalid, duplicate and non-ASCII credentials fail before storage or delivery, and missing/invalid server configuration fails closed. Authenticated flush retains the existing no-destination behavior. This does not establish tenant identity, authorize inference calls or integrate distributed quotas. No production credentials or network delivery are used in these regression cases.
