# MLF-DS-GAZ-DESIGN-R0.2-VAADIN — Architecture decision

Date: 2026-12-15. Source revision: 08de06c62012f74aa4c0381aee058660d4b132f1. Owner decision: Vaadin instead of React + TypeScript. Status: DESIGN UPDATE / NOT IMPLEMENTED / DF-03 OPEN. ML Factory scope only.

## Architecture

Java 21, Spring Boot, Vaadin Flow server-side Java views, Spring Security, PostgreSQL, Liquibase, RustFS. Modular monolith, one application artifact. Nginx HTTPS reverse proxy optional as deployment boundary; no separate React application or Node runtime service. Vaadin frontend production build still requires supported Node/toolchain (framework-managed assets); use Maven Vaadin BOM/plugin, reproducible build. Select supported compatible Vaadin/Spring Boot/Java versions at DF-06. Official compatibility: https://vaadin.com/docs/latest/compatibility ; security configuration: https://vaadin.com/docs/latest/flow/security/vaadin-security-configurer . Vaadin 25 requires compatible Spring Boot 4 generation; Vaadin 24 uses Boot 3 generation. Do not copy donor version pins or select unsupported versions. Verify commercial component/add-on licenses before adoption; prefer free core components, no paid components required by MVP.

```mermaid
flowchart TD
  B[Browser] -->|Vaadin Flow HTTPS| V[Java Views]
  D[Annotation Studio] -->|HTTPS REST Bearer| R[REST Controllers]
  V --> A[Application Services]
  R --> A
  A --> S[Authorization and Domain Rules]
  S --> P[(PostgreSQL)]
  S --> O[(RustFS)]
  S --> I[Independent Validator]
```

Views use application services via dependency injection, never repository/entity manager directly, no localhost HTTP loopback, no bypass of permission/scope/state checks. Commands and queries have typed Java DTOs independent of Vaadin UI state. Central authorization accepts trusted server-side actor/context/channel, validates membership and resource predicates, and rechecks critical commits. UI navigation annotations and hidden buttons are defense in depth, not authority. View state scoped to UI/session; avoid holding entity graphs, full video or large image batches in heap. Background jobs use explicit actor identity and safe UI updates (UI.access where needed), not inherited thread-local authorization. Single node initially; restarts may invalidate browser sessions and require re-login, no loss of committed data or durable job. Multi-instance/session replication P1 only if needed.

## Two security channels

- Desktop: existing proposed /v1/auth/login with explicit tenantCode, opaque 256-bit random bearer; hash only in iam_session, memory by default/keychain qualification. The Desktop adapter accepts Desktop Bearer except exact public login; other consumer adapters and credentials require explicit separate design and qualification before exposing additional routes. Ignore/reject ambient browser session credentials; never authenticate REST with HttpSession cookie. Spring Security dedicated ordered REST chain, JSON errors/no redirects, CSRF exemption only for strictly bearer-only REST chain, no global disable.
- Vaadin: native Flow login view + Spring Security authentication (tenantCode, login, password) and stateful HttpSession. Secure, HttpOnly, SameSite cookie, session fixation protection and rotation at login, VaadinSecurityConfigurer or compatible version-specific official integration. CSRF built-in Vaadin protocol and standard protection on login/logout/other unsafe servlet endpoints; no custom SPA CSRF/login endpoints. Separate ordered UI security chain; permit only necessary framework resources, default deny application views. No bearer exposure to browser. Same IAM user/membership/credential version and idle 30m / absolute 12h policy, immediate server-side revoke checks. Link native session to same iam_session WEB registry row using random internal binding secret kept only in server HttpSession, SHA-256 in DB, not a REST bearer and not returned to browser. Cookie is container session identifier, not that secret. Check registry client_type WEB, active user/membership, idle/absolute expiry and revocation before protected actions and final publication. Registry alone not sufficient to authenticate UI without valid HttpSession. Desktop filter only accepts client_type DESKTOP; no automatic conversion of a WEB registry credential into a REST token. Other external consumer identities/auth policies remain OPEN. Logout invalidates HttpSession, revokes linked registry row, clears cookie; admin revocation/password change/block deny subsequent actions even if HttpSession exists. Multi-tab/context isolation, CSRF, session fixation, stolen/expired/revoked session and forced password change qualification required. Proposed exact cookie name and login flow freeze pending. No Keycloak, OAuth2 Resource Server, JWT signer, HTTP Basic or public registration.

## Operation scope and compatibility

All 79 operation IDs and REST candidates are retained; 31 (27 A + 4 B) form the Annotation Studio subset, not the complete platform scope. 48 additional candidates remain subject to consumer mapping and security review, not removed or deferred solely because of Vaadin. Of 70 WEB/BOTH actions, 68 use shared application services and 2 use native Vaadin authentication/CSRF; the corresponding historical REST candidates remain separately reviewable. Existing 20 page groups retained. Full platform candidate: [OpenAPI](../contracts/data-server-v1.0-openapi-r0.2.json); [Desktop subset](../contracts/data-server-v1.0-desktop-openapi-r0.2.json). Existing 27-route fixture unchanged. See [consumer preservation decision](data-server-v1.0-consumer-preservation.md). Consumer-specific contract parity and actual E2E OPEN.

Manager SOURCE_IMPORT (SERVER_IMAGE/VIDEO) operates through Vaadin services; Desktop INTAKE (LOCAL_IMAGE/VIDEO) through REST. Same lease, idempotency and final authority guards. Vaadin upload uses authenticated streaming/bounded staging adapter, no whole-file memory buffering, no client-supplied storage key. Source upload grants/parts actions may be internal storage coordination rather than browser S3 PUT. Reviewer loads authorized previews/metadata through scoped streaming or short-lived GET signed URLs; no session credential forwarded to RustFS; no new grants after quarantine, existing signed URL expiry caveat unchanged. Framework resource/download endpoints qualify authorization and CSRF where applicable. Exact COCO overlay coordinates, holes/components, fixed dimensions and metadata required. No Web polygon editor.

## Web modules

AppLayout/navigation, Grid lazy scoped paging, Binder with server-side validation, Dialog, Notification, Upload streaming adapter, Image/canvas overlay as needed. Standard Java view components; source preview and COCO overlay custom adapter may require minimal browser JS, not a separate React/Hilla product. Page group WEB-01..20 from specification unchanged. Legacy UI donors inspected by file inventory, not full reuse qualification. Use compatible Vaadin views as design reference/adapt candidates, replace legacy repository access, mutable annotation and unsafe security. No public registration or legacy marking editor in MVP. Test actual browser flows, server-side service permissions, Vaadin session expiry and UI stale state, streaming upload/review overlay and resource isolation, resource limits incl per-session memory.

## Repository/deployment

Proposed new repo ml-factory-data-server: backend/pom.xml and src/main/java/kz/mlfactory/{iam,project,taxonomy,profile,source,task,storage,canonical,annotation,submission,validation,review,augmentation,dataset,audit,web}; Vaadin views under web/ui and shell; generated frontend assets in Vaadin build conventions. contracts/, deployment/, docs/, .github/workflows/. No separate frontend/ React module. Compose: app (Vaadin + REST), PostgreSQL, RustFS, bounded validator, optional HTTPS proxy. Worker P1 separately. No DDL table additions for frontend choice; existing 53-table candidate retained, iam_session.client_type already supports WEB/DESKTOP. Exact framework session adapter/security and migration tests pending.

## Acceptance and residual decisions

Owner frontend choice fixed. All 79 REST candidates retained; 31-route Desktop subset, full consumer inventory, exact operation/contract/security mapping, 70 Vaadin actions, 19 in-scope page groups, 44 policies and 28 GAZ qualify independently. No route retirement before consumer review and explicit owner approval. Actual Spring/Vaadin/REST/PostgreSQL/RustFS/validator evidence and dependency/license/metadata/COCO qualification remain OPEN. No runtime change or new repo.
