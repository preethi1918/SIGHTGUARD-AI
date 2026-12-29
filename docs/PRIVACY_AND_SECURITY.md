# SIGHTGUARD AI — Privacy, Responsible AI & Security

## Privacy-by-Design Guarantees
1. **Zero Continuous Video Recording**: `PRIVACY_CONTINUOUS_RECORDING=false` is enforced across all streaming paths; frames exist strictly in transient RAM during decoding and inference.
2. **Local Processing by Default**: Frame processing executes locally on the backend (`PRIVACY_LOCAL_PROCESSING_ONLY=true`, `PRIVACY_EXTERNAL_UPLOAD_ALLOWED=false`).
3. **Consent-Gated Optional Snapshots & Ephemeral Cloud Guard**: Incident snapshots are disabled by default (`snapshot_capture_enabled=false`, `ConsentRecord.granted=false`) and only stored locally inside `EVIDENCE_DIR` with SHA-256 checksums when BOTH explicit consent and policy opt-in are enabled on a persistent local/volume host. When running on ephemeral cloud disks (`EPHEMERAL_FILESYSTEM=true`, e.g., Render Free), local snapshot capture is enforced off while all incident metadata, timelines, and audit logs persist durably in PostgreSQL. External S3/R2/Vercel Blob storage can be integrated cleanly inside `EvidenceService` (`capture_snapshot_if_consented`, `get_safe_evidence_file`, `delete_evidence`) without changing any REST API response contract.
4. **Prohibited Inferences Enforced in Code**: Facial recognition, biometric identity matching, emotion classification, personality profiling, and intent/criminality scoring are disabled by architecture and actively rejected (`422`) in safety profile rule validation (`profile_service.py`).

## Security Controls & RBAC Matrix

| Capability | Viewer | Monitoring Operator | Security Manager | Administrator |
| :--- | :---: | :---: | :---: | :---: |
| View dashboard, incidents, cameras, analytics, profiles | Yes | Yes | Yes | Yes |
| Stream live camera / WebSocket telemetry | No | Yes | Yes | Yes |
| Acknowledge incidents & add investigation notes | No | Yes | Yes | Yes |
| Export PDF / CSV incident & analytics reports | No | Yes | Yes | Yes |
| Configure profiles, behaviour rules, consent, vision thresholds | No | No | Yes | Yes |
| Resolve incidents & purge evidence snapshots | No | No | Yes | Yes |
| Register / enable / disable / delete cameras | No | No | No | Yes |
| Manage user roles, account status, DB retention & maintenance | No | No | No | Yes |

## Hardening Highlights
- **Authentication**: PBKDF2-HMAC-SHA256 password hashing (200,000 iterations + 16B salt) and constant-time HS256 JWT validation with persistent `RevokedToken` checking.
- **Production Fail-Fast**: Booting with `APP_ENV=production` without a >=16-character `JWT_SECRET_KEY` raises `RuntimeError` immediately.
- **Injection & Traversal Protections**: Parameterized SQLAlchemy ORM queries, Pydantic coordinate/range validation, formula-injection escaping (`'=`, `'+`, `'-`, `'@`) in CSV reports, and canonical `is_relative_to(evidence_dir)` checks on snapshot retrieval.
- **Auditability**: Every auth event, camera change, configuration mutation, incident action, and archival run appends to `audit_logs`.
